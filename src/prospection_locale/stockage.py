"""Cache SQLite et file de travail transactionnelle, export CSV atomique."""
import csv
import json
import os
from pathlib import Path
import sqlite3
import time
import uuid

from .audit import cle_potentiel
from .modeles import Commerce


CHAMPS = ["nom", "metier", "adresse", "telephone", "categorie", "score", "defauts", "source",
          "site", "statut_registre", "siret", "fiabilite", "notes", "temps_html", "pagespeed",
          "copyright", "argumentaire", "fourchette_prix", "etat", "ville"]


def _json(objet):
    return json.dumps(objet, ensure_ascii=False, sort_keys=True)


class Stockage:
    def __init__(self, chemin, *, actualiser=False):
        self.chemin = Path(chemin)
        self.chemin.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.actualiser = actualiser
        self.db = sqlite3.connect(self.chemin, timeout=15)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS cache (
                cle TEXT PRIMARY KEY, valeur TEXT NOT NULL, expire REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS executions (
                id TEXT PRIMARY KEY, scope TEXT NOT NULL, ville TEXT NOT NULL,
                cree REAL NOT NULL, terminee INTEGER NOT NULL DEFAULT 0,
                avertissements TEXT NOT NULL, sources_reussies INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS executions_scope ON executions(scope, cree);
            CREATE TABLE IF NOT EXISTS prospects (
                execution TEXT NOT NULL REFERENCES executions(id), id TEXT NOT NULL,
                ordinal INTEGER NOT NULL, commerce TEXT NOT NULL,
                nom TEXT NOT NULL, metier TEXT NOT NULL, adresse TEXT, telephone TEXT,
                categorie TEXT, score INTEGER, defauts TEXT, source TEXT,
                site TEXT, statut_registre TEXT, siret TEXT, fiabilite TEXT, notes TEXT,
                temps_html REAL, pagespeed INTEGER, copyright INTEGER,
                argumentaire TEXT, fourchette_prix TEXT, etat TEXT NOT NULL,
                ville TEXT NOT NULL, resultat TEXT,
                PRIMARY KEY(execution, id)
            );
        """)
        with self.db:
            self.db.execute("DELETE FROM cache WHERE expire <= ?", (time.time(),))

    def close(self):
        self.db.close()

    def lire_cache(self, cle):
        if self.actualiser:
            return None
        r = self.db.execute("SELECT valeur FROM cache WHERE cle=? AND expire>?",
                            (cle, time.time())).fetchone()
        return json.loads(r["valeur"]) if r else None

    def ecrire_cache(self, cle, valeur, ttl=86400):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)",
                            (cle, _json(valeur), time.time() + ttl))

    def execution_a_reprendre(self, scope):
        if self.actualiser:
            return None
        r = self.db.execute("SELECT * FROM executions WHERE scope=? "
                            "ORDER BY cree DESC LIMIT 1", (scope,)).fetchone()
        return dict(r) if r and not r["terminee"] else None

    def creer_execution(self, scope, ville, commerces, avertissements, reussies):
        identifiant = uuid.uuid4().hex
        with self.db:
            self.db.execute("INSERT INTO executions VALUES (?, ?, ?, ?, 0, ?, ?)",
                            (identifiant, scope, ville, time.time(), _json(avertissements), reussies))
            for i, c in enumerate(commerces):
                self.db.execute("""INSERT OR IGNORE INTO prospects
                    (execution,id,ordinal,commerce,nom,metier,adresse,telephone,source,
                    statut_registre,siret,etat,ville) VALUES (?,?,?,?,?,?,?,?,?,?,?,'attente',?)""",
                    (identifiant, c.identifiant, i, _json(c.vers_dict()), c.nom, c.metier,
                     c.adresse, c.telephone, " ; ".join(c.sources), c.statut_registre, c.siret, ville))
        return identifiant

    def elements(self, execution):
        for r in self.db.execute("SELECT id,commerce,etat,resultat FROM prospects "
                                 "WHERE execution=? ORDER BY ordinal", (execution,)):
            yield (r["id"], Commerce(**json.loads(r["commerce"])), r["etat"],
                   json.loads(r["resultat"]) if r["resultat"] else None)

    def enregistrer(self, execution, identifiant, ligne):
        with self.db:
            self.db.execute("""UPDATE prospects SET categorie=?,score=?,defauts=?,site=?,
                fiabilite=?,notes=?,temps_html=?,pagespeed=?,copyright=?,argumentaire=?,
                fourchette_prix=?,etat=?,resultat=? WHERE execution=? AND id=?""",
                (ligne["categorie"], ligne["score"], " ; ".join(ligne["defauts"]),
                 ligne["site"], ligne["fiabilite"], " ; ".join(ligne["notes"]),
                 ligne["temps_html"], ligne["pagespeed"], ligne["copyright"],
                 ligne["argumentaire"], ligne["fourchette_prix"], ligne["etat"],
                 _json(ligne), execution, identifiant))

    def bilan(self, execution):
        r = self.db.execute("SELECT etat,COUNT(*) n FROM prospects WHERE execution=? GROUP BY etat",
                            (execution,)).fetchall()
        d = {x["etat"]: x["n"] for x in r}
        return d.get("termine", 0), d.get("echec", 0), d.get("attente", 0)

    def terminer(self, execution):
        with self.db:
            self.db.execute("UPDATE executions SET terminee=1 WHERE id=?", (execution,))

    def lignes(self, execution):
        rows = self.db.execute("SELECT resultat FROM prospects WHERE execution=? AND resultat IS NOT NULL",
                               (execution,)).fetchall()
        return sorted((json.loads(r["resultat"]) for r in rows), key=cle_potentiel)


def _cellule(v):
    if isinstance(v, list):
        v = " ; ".join(v)
    if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + v  # neutralise les formules CSV, y compris les numéros +33
    return v


def exporter_csv(chemin, lignes):
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporaire = chemin.with_name(chemin.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temporaire.open("w", newline="", encoding="utf-8-sig") as fichier:
            redac = csv.DictWriter(fichier, fieldnames=CHAMPS, delimiter=";")
            redac.writeheader()
            for l in lignes:
                redac.writerow({k: _cellule(l.get(k, "")) for k in CHAMPS})
            fichier.flush()
            os.fsync(fichier.fileno())
        os.replace(temporaire, chemin)
    finally:
        if temporaire.exists():
            temporaire.unlink()
