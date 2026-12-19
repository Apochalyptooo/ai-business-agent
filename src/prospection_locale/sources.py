"""Adaptateurs d'API et données normalisées. Aucune collecte de Google Maps."""
from dataclasses import dataclass
import logging
import re
from urllib.parse import urlencode

from .modeles import Commerce, chaine, fusionner, normaliser
from .transport import ErreurReseau, cle_cache

LOG = logging.getLogger("prospection")
GEO = "https://geo.api.gouv.fr/communes"
OVERPASS = "https://overpass.private.coffee/api/interpreter"
REGISTRE = "https://recherche-entreprises.api.gouv.fr/search"
GOOGLE = "https://places.googleapis.com/v1/places:searchText"
JOUR = 86400


@dataclass
class Ville:
    nom: str
    code: str
    codes_postaux: list
    departement: str = ""


def _liste(valeur):
    return [v for v in valeur if isinstance(v, dict)] if isinstance(valeur, list) else []


def _chaine_liste(valeur):
    return [s.strip() for s in chaine(valeur).split(";") if s.strip()]


def _cache(cache, cle, ttl, charger):
    valeur = cache.lire_cache(cle)
    if valeur is not None:
        return valeur
    valeur = charger()
    cache.ecrire_cache(cle, valeur, ttl)
    return valeur


def chercher_ville(client, cache, nom, departement=None):
    cle = cle_cache("ville:v1", normaliser(nom), departement)

    def charger():
        params = dict(nom=nom, fields="nom,code,codesPostaux,codeDepartement")
        if departement:
            params["codeDepartement"] = departement
        reponse = client.json(GEO + "?" + urlencode(params), intervalle=0.5)
        if not isinstance(reponse, list):
            raise ErreurReseau("Format de réponse des communes inattendu.")
        matches = [v for v in _liste(reponse) if normaliser(v.get("nom")) == normaliser(nom)
                   and (not departement or v.get("codeDepartement") == departement)
                   and re.fullmatch(r"[0-9A-Z]{5}", chaine(v.get("code")))]
        if len(matches) != 1:
            if not matches:
                raise ValueError(f"Commune française introuvable : {nom}.")
            deps = ", ".join(sorted({chaine(v.get("codeDepartement")) for v in matches}))
            raise ValueError(f"Commune ambiguë : {nom}. Précisez --departement ({deps}).")
        v = matches[0]
        codes = [c for c in v.get("codesPostaux", []) if isinstance(c, str) and c.isdigit() and len(c) == 5]
        if not codes:
            raise ErreurReseau("Aucun code postal fourni pour cette commune.")
        return dict(nom=v["nom"], code=v["code"], codes_postaux=codes,
                    departement=chaine(v.get("codeDepartement")))

    return Ville(**_cache(cache, cle, 7 * JOUR, charger))


def parser_osm(donnees, ville, metier):
    if not isinstance(donnees, dict) or not isinstance(donnees.get("elements"), list):
        raise ErreurReseau("Réponse Overpass inattendue.")
    if donnees.get("remark"):
        raise ErreurReseau("Overpass signale une réponse incomplète.", transitoire=True)
    commerces = []
    for element in _liste(donnees["elements"]):
        tags = element.get("tags")
        if not isinstance(tags, dict):
            continue
        nom = chaine(tags.get("name")) or chaine(tags.get("brand"))
        if not nom:
            continue
        chemin = " ".join(filter(None, (chaine(tags.get("addr:housenumber")),
                                       chaine(tags.get("addr:street")) or chaine(tags.get("addr:place")))))
        adresse = " ".join(filter(None, (chemin, chaine(tags.get("addr:postcode")),
                                        chaine(tags.get("addr:city")) or ville.nom))) if chemin else ""
        sites = list(dict.fromkeys(_chaine_liste(tags.get("website")) +
                                  _chaine_liste(tags.get("contact:website")) +
                                  _chaine_liste(tags.get("url"))))
        sociaux = list(dict.fromkeys(s for k in ("contact:facebook", "facebook", "contact:instagram",
                    "instagram", "contact:tiktok", "contact:linkedin", "contact:twitter",
                    "contact:youtube") for s in _chaine_liste(tags.get(k))))
        siret = chaine(tags.get("ref:FR:SIRET"))
        # Le SIRET cartographique est un identifiant de correspondance, pas une
        # preuve d'activité. Seul le registre confirme l'établissement actif.
        ids = ["osm:" + str(element.get("type")) + ":" + str(element.get("id"))]
        if re.fullmatch(r"[0-9]{14}", siret):
            ids.append("siret:" + siret)
        commerces.append(Commerce(nom, metier, adresse,
                         chaine(tags.get("contact:phone")) or chaine(tags.get("phone")),
                         sites, sociaux, ["OpenStreetMap"], horaires=chaine(tags.get("opening_hours")),
                         identifiants=ids))
    return commerces


def osm(client, cache, ville, info):
    libelle, cle_tag, valeur, _ = info
    cle = cle_cache("osm:v2", ville.code, cle_tag, valeur)
    # Une commune française est identifiée par son code INSEE (pas par un nom
    # ambigu, ni un rayon qui risquerait de déborder sur les communes voisines).
    requete = ('[out:json][timeout:25];'
               f'rel["boundary"="administrative"]["ref:INSEE"="{ville.code}"];'
               'map_to_area->.ville;'
               f'nwr["{cle_tag}"="{valeur}"](area.ville);out tags 1000;')

    def charger():
        d = client.json(OVERPASS + "?" + urlencode({"data": requete}),
                        groupe="Overpass", intervalle=3, timeout=35)
        c = parser_osm(d, ville, libelle)
        return {"commerces": [x.vers_dict() for x in c],
                "plafond": len(d["elements"]) >= 1000}

    r = _cache(cache, cle, JOUR, charger)
    return [Commerce(**x) for x in r["commerces"]], r["plafond"]


def _enseigne(local):
    nom = chaine(local.get("nom_commercial"))
    if nom:
        return nom
    enseignes = local.get("liste_enseignes")
    if isinstance(enseignes, list):
        return next((chaine(e) for e in enseignes if chaine(e)), "")
    return ""


def parser_registre(donnees, ville, info):
    libelle, _, _, naf = info
    if not isinstance(donnees, dict) or not isinstance(donnees.get("results"), list):
        raise ErreurReseau("Réponse du registre inattendue.")
    commerces = []
    vus = set()
    for entreprise in _liste(donnees["results"]):
        if entreprise.get("statut_diffusion") != "O" or entreprise.get("etat_administratif") != "A":
            continue
        for local in _liste(entreprise.get("matching_etablissements")) + _liste([entreprise.get("siege")]):
            if (local.get("commune") != ville.code or local.get("etat_administratif") != "A"
                    or local.get("statut_diffusion_etablissement") != "O"
                    or local.get("activite_principale") != naf):
                continue
            siret = chaine(local.get("siret"))
            if not re.fullmatch(r"[0-9]{14}", siret) or siret in vus:
                continue
            enseigne = _enseigne(local)
            complements = entreprise.get("complements") or {}
            individuel = entreprise.get("nature_juridique") == "1000" or (
                isinstance(complements, dict) and complements.get("est_entrepreneur_individuel"))
            # Ne pas transformer une adresse privée d'entrepreneur individuel
            # sans enseigne en prospect. Les POI OSM restent examinables.
            if individuel and not enseigne:
                continue
            nom = enseigne or chaine(entreprise.get("nom_complet"))
            if not nom:
                continue
            adresse = chaine(local.get("adresse"))
            if not adresse:
                adresse = " ".join(filter(None, (chaine(local.get("numero_voie")),
                                    chaine(local.get("type_voie")), chaine(local.get("libelle_voie")),
                                    chaine(local.get("code_postal")), ville.nom)))
            commerces.append(Commerce(nom, libelle, adresse,
                sources=["Recherche d’entreprises (data.gouv.fr)"], siret=siret,
                identifiants=["siret:" + siret]))
            vus.add(siret)
    return commerces


def registre(client, cache, ville, info, *, max_pages=12):
    commerces = []
    partiel = False
    for page in range(1, max_pages + 1):
        cle = cle_cache("registre:page:v3", ville.code, info[3], page)

        def charger():
            params = dict(code_commune=ville.code, activite_principale=info[3],
                          etat_administratif="A", page=page, per_page=25)
            d = client.json(REGISTRE + "?" + urlencode(params),
                            groupe="Recherche d'entreprises", intervalle=0.5)
            lignes = parser_registre(d, ville, info)
            pages = d.get("total_pages")
            if not isinstance(pages, int) or isinstance(pages, bool) or pages < 0:
                raise ErreurReseau("Pagination du registre non vérifiable.")
            return {"commerces": [x.vers_dict() for x in lignes], "pages": pages}

        try:
            r = _cache(cache, cle, JOUR, charger)
        except Exception as e:
            if page == 1:
                raise
            LOG.warning("Registre : page %d non disponible (%s), pages précédentes conservées.",
                        page, str(e) if isinstance(e, ErreurReseau) else type(e).__name__)
            partiel = True
            break
        commerces.extend(Commerce(**x) for x in r["commerces"])
        if page >= r["pages"]:
            break
    else:
        partiel = True
    return fusionner(commerces), partiel


def decouvrir(client, cache, ville, info):
    tout, avertissements = [], []
    reussies = 0
    for nom, source in (("OpenStreetMap", osm), ("Recherche d'entreprises", registre)):
        try:
            commerces, plafond = source(client, cache, ville, info)
            tout.extend(commerces)
            reussies += 1
            if plafond:
                avertissements.append(f"{nom} : recherche tronquée ou interrompue, couverture partielle.")
        except Exception as e:
            # Aucun détail de requête, clé ou donnée personnelle dans le log.
            message = str(e) if isinstance(e, ErreurReseau) else type(e).__name__
            avertissements.append(f"{nom} indisponible : {message}")
            LOG.error("%s indisponible : %s", nom, message)
    commerces = fusionner(tout)
    # OSM est la source de sites, de téléphones et de commerces physiques. Le
    # registre en complément ne prouve pas l'accueil du public ni l'absence de site.
    commerces.sort(key=lambda c: ("OpenStreetMap" not in c.sources,
                                 not bool(c.siret), normaliser(c.nom), normaliser(c.adresse)))
    return commerces, avertissements, reussies


def google_transitoire(client, ville, info, limite, cle):
    """Consultation distincte : aucun retour n'entre dans le cache ou les exports."""
    if not cle:
        return []
    d = client.json(GOOGLE, methode="POST", corps={"textQuery": f"{info[0]} à {ville.nom}, France",
        "regionCode": "FR", "languageCode": "fr", "pageSize": min(20, limite)},
        entetes={"X-Goog-Api-Key": cle,
                 "X-Goog-FieldMask": "places.displayName,places.formattedAddress,places.websiteUri,places.nationalPhoneNumber"},
        groupe="Google Places", intervalle=1, tentatives=1)
    if not isinstance(d, dict) or not isinstance(d.get("places", []), list):
        raise ErreurReseau("Réponse Google Places inattendue.")
    return [(chaine((x.get("displayName") or {}).get("text")), chaine(x.get("formattedAddress")),
             chaine(x.get("nationalPhoneNumber")), chaine(x.get("websiteUri")))
            for x in _liste(d.get("places")) if isinstance(x.get("displayName"), dict)]
