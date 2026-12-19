"""Commande prospection --ville ... --metier ... --limite ..."""
import argparse
from collections import Counter
import json
import logging
import os
from pathlib import Path
import re
import sys
import time

from src.devis import charger_prix, calculer_devis
from src.ia import generer_brouillon, ErreurIA

from .audit import Audit, PageSpeed, verifier_commerce
from .modeles import metier_info, normaliser
from .sources import chercher_ville, decouvrir, google_transitoire
from .stockage import Stockage, exporter_csv
from .transport import ClientHTTP, ErreurReseau, cle_cache

LOG = logging.getLogger("prospection")
DOSSIER = Path("prospection_donnees")


def arguments(argv):
    p = argparse.ArgumentParser(description="Prospection locale : recherche de commerces et audit indicatif de leurs sites.")
    p.add_argument("--ville", required=True, help="Nom exact d'une commune française")
    p.add_argument("--departement", help="Code département si le nom de commune est ambigu")
    p.add_argument("--metier", required=True, help="Ex. coiffeur, boulangerie, restaurant, fleuriste")
    p.add_argument("--limite", type=int, default=20, help="Nombre maximum de commerces audités (1 à 100)")
    p.add_argument("--dossier", type=Path, default=DOSSIER, help="Dossier privé SQLite, CSV et journal")
    p.add_argument("--sans-pagespeed", action="store_true", help="Désactiver l'audit PageSpeed gratuit")
    p.add_argument("--actualiser", action="store_true", help="Créer une nouvelle exécution sans réutiliser le cache")
    p.add_argument("--google-places", action="store_true", help="Consultation Google Places temporaire, hors classement/export")
    p.add_argument("--ia", action="store_true", help="Ajouter un argumentaire IA et une fourchette locale")
    p.add_argument("--accord-api", action="store_true", help="Accord explicite pour les appels susceptibles d'être facturés")
    p.add_argument("--timeout", type=int, default=10, help="Délai réseau standard en secondes (3 à 60)")
    a = p.parse_args(argv)
    if not 1 <= a.limite <= 100:
        p.error("--limite doit être entre 1 et 100")
    if not 3 <= a.timeout <= 60:
        p.error("--timeout doit être entre 3 et 60")
    if a.departement and not re.fullmatch(r"(?:[0-9]{2,3}|2[AB])", a.departement.upper()):
        p.error("--departement doit être un code de département")
    if not a.ville.strip() or len(a.ville) > 100:
        p.error("--ville invalide")
    a.departement = a.departement.upper() if a.departement else None
    try:
        a.info = metier_info(a.metier)
    except ValueError as e:
        p.error(str(e))
    return a


def _journal(dossier):
    dossier.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Les clés, URL complètes et réponses brutes des services ne sont jamais journalisées.
    handler = logging.FileHandler(dossier / "prospection.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    LOG.setLevel(logging.INFO)
    LOG.addHandler(handler)
    return handler


def _fourchette_prix():
    try:
        prix = charger_prix()
        bas = calculer_devis(prix)
        haut = calculer_devis(prix, 2, True, True)
        if bas["paiement_unique"] <= 0:
            return "Tarifs privés non configurés ; à déterminer."
        return (f"{bas['paiement_unique']:.2f} à {haut['paiement_unique']:.2f} € de création ; "
                f"{bas['forfait_mensuel']:.2f} €/mois. Exemple de périmètre : 0 à 2 pages "
                "supplémentaires et options; TVA et offre à valider.")
    except (OSError, ValueError, ArithmeticError, KeyError):
        return "Tarifs privés non configurés ; à déterminer."


def _argumentaire(commerce, audit, ia, cle, modele):
    if not ia:
        return "", "", []
    prix = _fourchette_prix()
    # Transmettre uniquement le métier, la catégorie et des constats génériques,
    # jamais le nom, l'adresse, le téléphone, l'URL ou les tarifs privés.
    contexte = (f"Secteur : {commerce.metier}. Catégorie indicative : {audit.categorie}. "
                f"Constats à valider : {' ; '.join(audit.defauts)}. "
                "Propose un argumentaire bref et respectueux, à relire, sans prix ni promesse.")
    try:
        texte = generer_brouillon("1", contexte[:2000], cle=cle, modele=modele)
        return texte, prix, ["Argumentaire IA à vérifier ; aucun envoi."]
    except (ErreurIA, ValueError) as e:
        LOG.warning("IA indisponible : %s", str(e))
        return "", prix, ["Argumentaire non généré : accès IA indisponible."]


def construire_ligne(commerce, audit, ville, *, argumentaire="", prix="", notes=None):
    return {
        "nom": commerce.nom, "metier": commerce.metier, "adresse": commerce.adresse,
        "telephone": commerce.telephone, "source": " ; ".join(commerce.sources),
        "statut_registre": commerce.statut_registre, "siret": commerce.siret, "ville": ville,
        **audit.vers_dict(), "notes": audit.notes + (notes or []),
        "argumentaire": argumentaire, "fourchette_prix": prix,
        "etat": "echec" if audit.echec else "termine",
    }


def _afficher(ligne, numero=None):
    debut = f"{numero}. " if numero else ""
    print(f"{debut}{ligne['nom']} — {ligne['categorie']} — {ligne['score']}/100 [{ligne['fiabilite']}]")
    print("   Défauts : " + (" ; ".join(ligne["defauts"]) or "Aucun défaut détecté lors du contrôle."))
    for note in ligne["notes"]:
        print("   Note : " + note)


def _message_erreur(e):
    return str(e) if isinstance(e, (ErreurReseau, ValueError)) else type(e).__name__


def executer(a, *, client=None):
    debut = time.monotonic()
    client = client or ClientHTTP(timeout=a.timeout)
    stockage = None
    handler = None
    execution = None
    interruptions = False
    fatal = False
    avertissements = []
    ville = None
    reussies = 0
    chemin_csv = a.dossier / "prospects.csv"
    try:
        handler = _journal(a.dossier)
        stockage = Stockage(a.dossier / "prospection.sqlite3", actualiser=a.actualiser)
        cle_google = os.getenv("GOOGLE_PLACES_API_KEY", "").strip()
        cle_ia = os.getenv("OPENAI_API_KEY", "").strip()
        modele = os.getenv("OPENAI_MODEL", "").strip()
        ia = bool(a.ia and a.accord_api and cle_ia and modele)
        google = bool(a.google_places and a.accord_api and cle_google)
        cle_psi = os.getenv("PAGESPEED_API_KEY", "").strip() if a.accord_api else ""
        if a.ia and not ia:
            print("IA ignorée : clé, modèle et --accord-api nécessaires.")
        if a.google_places and not google:
            print("Google Places ignoré : clé et --accord-api nécessaires.")
        pagespeed = PageSpeed(client, stockage, actif=not a.sans_pagespeed, cle=cle_psi)
        ville = chercher_ville(client, stockage, a.ville, a.departement)
        scope = cle_cache("execution:v1", ville.code, a.info[0], a.limite, not a.sans_pagespeed, ia,
                          modele if ia else "")
        precedent = stockage.execution_a_reprendre(scope)
        if precedent:
            execution = precedent["id"]
            avertissements = json.loads(precedent["avertissements"])
            reussies = precedent["sources_reussies"]
            print(f"Reprise de l'exécution {execution[:8]} — résultats déjà enregistrés conservés.")
        else:
            commerces, avertissements, reussies = decouvrir(client, stockage, ville, a.info)
            execution = stockage.creer_execution(scope, ville.nom, commerces[:a.limite],
                                                 avertissements, reussies)
            print(f"{len(commerces)} candidats dédoublonnés ; {min(len(commerces), a.limite)} à traiter maximum.")
        for avertissement in avertissements:
            print("Attention : " + avertissement)
        if reussies == 0:
            fatal = True
        print(f"Prospection {a.info[0]} — {ville.nom} ({ville.code}).")
        print("Score de présence web : 0 = aucune URL connue, 100 = meilleurs indices détectés.")
        if google:
            try:
                print("\n--- Google Maps : consultation temporaire (hors classement et exports) ---")
                for nom, adresse, tel, site in google_transitoire(client, ville, a.info, a.limite, cle_google):
                    print(f"{nom} | {adresse} | {tel or '—'} | {site or '—'}")
                print("--- Fin Google Maps ---\n")
            except Exception as e:
                print(f"Consultation Google Places indisponible : {_message_erreur(e)}")
                LOG.warning("Google Places indisponible : %s", _message_erreur(e))
        for i, (identifiant, commerce, etat, ancien) in enumerate(list(stockage.elements(execution)), 1):
            if etat == "termine":
                _afficher(ancien, i)
                continue
            try:
                audit = verifier_commerce(commerce, client, stockage, pagespeed)
            except Exception as e:
                audit = Audit("Site à refaire", 0, ["Erreur de traitement isolée : " + type(e).__name__],
                              ["Audit non conclusif. Reprendre ultérieurement."],
                              fiabilite="À vérifier", echec=True)
            notes = []
            if not commerce.siret:
                notes.append("Activité non confirmée par le registre ; à vérifier.")
            elif "OpenStreetMap" not in commerce.sources:
                notes.append("Établissement actif au registre ; accueil du public et identité commerciale à confirmer.")
            if avertissements:
                notes.append("Sources partielles : vérifier la présence web avant tout contact.")
            # Ne pas appeler un modèle pour un audit en échec, et ne pas
            # répéter automatiquement un argumentaire déjà produit.
            texte, prix, ia_notes = "", "", []
            if ia and not audit.echec:
                if ancien and ancien.get("argumentaire"):
                    texte, prix = ancien["argumentaire"], ancien["fourchette_prix"]
                else:
                    try:
                        texte, prix, ia_notes = _argumentaire(commerce, audit, ia, cle_ia, modele)
                    except Exception as e:
                        LOG.error("Argumentaire isolé en échec : %s", type(e).__name__)
                        ia_notes = ["Argumentaire indisponible."]
            ligne = construire_ligne(commerce, audit, ville.nom, argumentaire=texte,
                                     prix=prix, notes=notes + ia_notes)
            stockage.enregistrer(execution, identifiant, ligne)
            LOG.log(logging.WARNING if audit.echec else logging.INFO, "Commerce %s : %s (%s/100)%s",
                    identifiant, audit.categorie, audit.score,
                    " - " + "; ".join(audit.defauts) if audit.echec else "")
            _afficher(ligne, i)
    except KeyboardInterrupt:
        interruptions = True
        print("\nInterruption : les résultats validés sont enregistrés ; relancez la même commande.")
    except Exception as e:
        fatal = True
        print(f"Erreur de prospection : {_message_erreur(e)}")
        LOG.error("Erreur globale : %s", _message_erreur(e))
    finally:
        ok = echecs = attente = 0
        if stockage:
            try:
                if execution:
                    ok, echecs, attente = stockage.bilan(execution)
                    if not interruptions and not fatal and not echecs and not attente:
                        stockage.terminer(execution)
                    elif not interruptions and fatal and not ok and not echecs and not attente:
                        # Un lancement sans sources doit refaire la découverte au prochain essai.
                        stockage.terminer(execution)
                    lignes = stockage.lignes(execution)
                    exporter_csv(chemin_csv, lignes)
                    comptes = Counter(l["categorie"] for l in lignes)
                    for categorie in ("Aucun site", "Réseaux sociaux uniquement", "Site à refaire", "Site correct"):
                        print(f"{categorie} : {comptes[categorie]}")
                    if reussies < 2:
                        print("Classement provisoire : une source ouverte manque ; ne pas conclure à l'absence de site.")
                    print(f"CSV : {chemin_csv} | SQLite : {stockage.chemin}")
                else:
                    if not chemin_csv.exists():
                        exporter_csv(chemin_csv, [])
                        print(f"CSV vide : {chemin_csv} | SQLite : {stockage.chemin}")
                    else:
                        print("CSV précédent conservé (aucun nouveau résultat) ; SQLite : " + str(stockage.chemin))
            except Exception as e:
                fatal = True
                print(f"Erreur d'export ou de sauvegarde : {type(e).__name__}")
                LOG.error("Export/sauvegarde : %s", type(e).__name__)
            finally:
                stockage.close()
        duree = time.monotonic() - debut
        print(f"Résumé : {ok + echecs} traités, {echecs} échecs d'audit, {attente} en attente ; "
              f"{reussies}/2 sources ouvertes disponibles ; temps total {duree:.1f} s.")
        if avertissements:
            print("Couverture incomplète : " + " | ".join(avertissements))
        if handler:
            LOG.info("Résumé : %d traités, %d échecs, %d attente, %d/2 sources, %.1f s",
                     ok + echecs, echecs, attente, reussies, duree)
            LOG.removeHandler(handler)
            handler.close()
    if interruptions:
        return 130
    return 2 if fatal else 1 if echecs or attente or avertissements else 0


def main(argv=None):
    a = arguments(argv)
    # Fichiers locaux privés par défaut sur les systèmes Unix.
    ancien = os.umask(0o077)
    try:
        return executer(a)
    finally:
        os.umask(ancien)


if __name__ == "__main__":
    sys.exit(main())
