from dataclasses import asdict, dataclass, field
import hashlib
import re
import unicodedata


def normaliser(texte):
    texte = unicodedata.normalize("NFKD", str(texte or "").lower())
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", texte))


def chaine(valeur):
    return " ".join(valeur.split()).replace("\x1b", "") if isinstance(valeur, str) else ""


def nom_cle(nom):
    return " ".join(x for x in normaliser(nom).split()
                    if x not in {"sarl", "sas", "sasu", "eurl", "ei", "societe"})


def adresse_cle(adresse):
    mots = normaliser(adresse).split()
    abrev = {"r": "rue", "av": "avenue", "bd": "boulevard", "pl": "place",
             "ste": "sainte", "st": "saint"}
    return " ".join(abrev.get(m, m) for m in mots
                    if not (len(m) == 5 and m.isdigit()) and m != "france")


def telephone_cle(telephone):
    txt = re.sub(r"\D", "", telephone or "")
    if txt.startswith("0033"):
        txt = "0" + txt[4:]
    elif txt.startswith("33") and len(txt) == 11:
        txt = "0" + txt[2:]
    return txt if len(txt) >= 9 else ""


@dataclass
class Commerce:
    nom: str
    metier: str
    adresse: str = ""
    telephone: str = ""
    sites: list = field(default_factory=list)
    sociaux: list = field(default_factory=list)
    sources: list = field(default_factory=list)
    siret: str = ""
    horaires: str = ""
    identifiants: list = field(default_factory=list)

    def vers_dict(self):
        return asdict(self)

    @property
    def identifiant(self):
        base = self.siret or "|".join(sorted(self.identifiants)) or "|".join(
            (nom_cle(self.nom), adresse_cle(self.adresse), telephone_cle(self.telephone)))
        return hashlib.sha256(base.encode()).hexdigest()[:24]

    @property
    def statut_registre(self):
        return "Établissement actif confirmé" if self.siret else "Activité à confirmer"


def _compatibles(a, b):
    # Ne pas fusionner deux établissements juridiquement distincts,
    # ni deux agences d'une même chaîne à des adresses différentes.
    if a.siret and b.siret and a.siret != b.siret:
        return False
    if a.siret and a.siret == b.siret:
        return True
    if set(a.identifiants) & set(b.identifiants):
        return True
    na, nb = nom_cle(a.nom), nom_cle(b.nom)
    if not na or na != nb:
        return False
    aa, ab = adresse_cle(a.adresse), adresse_cle(b.adresse)
    ta, tb = telephone_cle(a.telephone), telephone_cle(b.telephone)
    if aa and ab and aa != ab:
        return False
    if ta and tb and ta != tb:
        return bool(aa and aa == ab)  # numéros différents mais même nom et adresse
    return bool((aa and aa == ab) or (ta and ta == tb))


def fusionner(commerces):
    resultat = []
    for c in commerces:
        candidats = [a for a in resultat if _compatibles(a, c)]
        # En présence de plusieurs correspondances ambiguës, ne rien fusionner.
        if len(candidats) != 1:
            resultat.append(c)
            continue
        a = candidats[0]
        a.adresse = a.adresse or c.adresse
        a.telephone = a.telephone or c.telephone
        a.siret = a.siret or c.siret
        a.horaires = a.horaires or c.horaires
        for attribut in ("sites", "sociaux", "sources", "identifiants"):
            setattr(a, attribut, list(dict.fromkeys(getattr(a, attribut) + getattr(c, attribut))))
    return resultat


# Valeurs communes entre OSM et la nomenclature NAF actuelle du registre.
METIERS = {
    "coiffeur": ("Coiffeur", "shop", "hairdresser", "96.02A"),
    "coiffure": ("Coiffeur", "shop", "hairdresser", "96.02A"),
    "boulanger": ("Boulangerie", "shop", "bakery", "10.71C"),
    "boulangerie": ("Boulangerie", "shop", "bakery", "10.71C"),
    "restaurant": ("Restaurant traditionnel", "amenity", "restaurant", "56.10A"),
    "restaurant traditionnel": ("Restaurant traditionnel", "amenity", "restaurant", "56.10A"),
    "fleuriste": ("Fleuriste", "shop", "florist", "47.76Z"),
    "institut de beaute": ("Institut de beauté", "shop", "beauty", "96.02B"),
    "garage": ("Garage automobile", "shop", "car_repair", "45.20A"),
    "garage automobile": ("Garage automobile", "shop", "car_repair", "45.20A"),
    "opticien": ("Opticien", "shop", "optician", "47.78A"),
}


def metier_info(metier):
    try:
        return METIERS[normaliser(metier)]
    except KeyError:
        raise ValueError("Métier non pris en charge. Choisissez coiffeur, boulangerie, restaurant, "
                         "fleuriste, institut de beauté, garage ou opticien.") from None
