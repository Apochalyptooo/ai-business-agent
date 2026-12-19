"""Audit explicable d'une page d'accueil, sans prétendre à un audit complet."""
from dataclasses import asdict, dataclass, field
from datetime import date
from html.parser import HTMLParser
import logging
import re
from urllib.parse import urlencode, urlsplit

from .modeles import normaliser
from .transport import ErreurReseau, charger_page, cle_cache, url_publique

LOG = logging.getLogger("prospection")
PSI = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
SOCIAUX = {
    "facebook.com", "fb.com", "fb.me", "instagram.com", "instagr.am", "tiktok.com",
    "linkedin.com", "youtube.com", "youtu.be", "x.com", "twitter.com", "snapchat.com",
    "threads.net", "whatsapp.com", "wa.me", "pinterest.com",
}
PLATEFORMES = {
    "planity.com", "treatwell.fr", "treatwell.com", "booksy.com", "fresha.com", "pagesjaunes.fr",
    "google.com", "google.fr", "maps.app.goo.gl", "g.page", "linktr.ee", "tripadvisor.fr",
    "tripadvisor.com", "thefork.fr", "ubereats.com", "deliveroo.fr", "doctolib.fr",
}


def type_plateforme(url):
    try:
        h = (urlsplit(url_publique(url)).hostname or "").lower()
    except ErreurReseau:
        return ""
    if any(h == x or h.endswith("." + x) for x in SOCIAUX):
        return "réseau social"
    if any(h == x or h.endswith("." + x) for x in PLATEFORMES):
        return "plateforme tierce"
    return ""


class PageHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.viewport = False
        self.telephone = False
        self.blocs = []
        self.masques = []
        self.donnees_horaires = False

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag in ("script", "style", "template", "noscript"):
            self.masques.append(tag)
            return
        if self.masques:
            return
        if tag == "meta" and (d.get("name") or "").lower() == "viewport":
            self.viewport |= bool(re.search(r"width\s*=\s*device-width", d.get("content") or "", re.I))
        href = (d.get("href") or "").lower().strip()
        if tag == "a" and href.startswith("tel:") and len(re.sub(r"\D", "", href[4:])) >= 6:
            self.telephone = True

    def handle_endtag(self, tag):
        if self.masques and self.masques[-1] == tag:
            self.masques.pop()

    def handle_data(self, contenu):
        if not self.masques:
            self.blocs.append(contenu)
        elif self.masques[-1] == "script" and "openingHours" in contenu:
            self.donnees_horaires = True

    @property
    def texte(self):
        return " ".join(self.blocs)


def horaires_visibles(texte):
    t = normaliser(texte)
    jours = bool(re.search(r"\b(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", t))
    heures = bool(re.search(r"\b\d{1,2}\s*(?:h\s*\d{0,2}|:\s*\d{2})\b", texte, re.I))
    return bool((jours or "horaires" in t or "ouverture" in t) and heures)


def copyright_annee(texte, annee):
    annees = []
    for m in re.finditer(r"(?:©|copyright|\(c\))[^\n]{0,80}", texte, re.I):
        annees.extend(int(a) for a in re.findall(r"\b(?:19|20)\d{2}\b", m.group())
                      if int(a) <= annee + 1)
    return max(annees, default=None)


@dataclass
class Audit:
    categorie: str
    score: int
    defauts: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    site: str = ""
    fiabilite: str = "À vérifier"
    echec: bool = False
    temps_html: float = 0.0
    pagespeed: int = -1
    copyright: int = 0

    def vers_dict(self):
        return asdict(self)


class PageSpeed:
    def __init__(self, client, cache, *, actif=True, cle=""):
        self.client, self.cache, self.actif, self.cle = client, cache, actif, cle
        self.indisponible = False

    def mesurer(self, url):
        if not self.actif or self.indisponible:
            return None
        # Public URL only, no query strings, and no credentials. PageSpeed
        # receives a public web address, not the prospect's details.
        p = urlsplit(url_publique(url))
        url = p._replace(query="", fragment="").geturl()
        cache_cle = cle_cache("pagespeed:v1", url)
        ancien = self.cache.lire_cache(cache_cle)
        if ancien is not None:
            return ancien
        params = dict(url=url, strategy="mobile", category="performance", locale="fr")
        if self.cle:
            params["key"] = self.cle
        try:
            d = self.client.json(PSI + "?" + urlencode(params), groupe="PageSpeed",
                                 intervalle=3, timeout=30, tentatives=1 if self.cle else 2)
            v = d["lighthouseResult"]["categories"]["performance"]["score"]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1:
                raise ValueError("score invalide")
            audit = {"score": round(v * 100)}
            self.cache.ecrire_cache(cache_cle, audit, 86400)
            return audit
        except Exception as e:
            # La défaillance du service optionnel ne fait pas échouer les sites.
            self.indisponible = True
            LOG.warning("PageSpeed désactivé pour ce lancement : %s",
                        str(e) if isinstance(e, ErreurReseau) else type(e).__name__)
            return None


def noter_page(page, *, nom="", mesure=None, annee=None):
    if type_plateforme(page.url):
        return Audit("Réseaux sociaux uniquement", 10, ["Le lien redirige vers une plateforme tierce."],
                     [f"Destination : {type_plateforme(page.url)}"], page.url,
                     "Lien vérifié", temps_html=round(page.secondes, 3))
    if page.statut in (404, 410):
        return Audit("Site à refaire", 0, [f"Page d'accueil introuvable (HTTP {page.statut})."],
                     [], page.url, "Contrôle HTTP", temps_html=round(page.secondes, 3))
    if page.statut != 200 or not page.html.strip():
        return Audit("Site à refaire", 0, [f"Site non vérifiable (HTTP {page.statut} ou réponse non HTML)."],
                     ["Score provisoire : accès possiblement bloqué ; vérifier manuellement."],
                     page.url, "À vérifier", True, round(page.secondes, 3))
    parseur = PageHTML()
    parseur.feed(page.html)
    parseur.close()
    texte = parseur.texte
    annee = annee or date.today().year
    copyright = copyright_annee(texte, annee)
    defauts, notes = [], []
    score = 100
    if urlsplit(page.url).scheme != "https":
        score -= 20
        defauts.append("Pas de HTTPS sur la page finale.")
    if not parseur.viewport:
        score -= 25
        defauts.append("Viewport mobile absent : adaptation mobile non confirmée.")
    else:
        notes.append("Viewport détecté ; mise en page mobile réelle non testée.")
    if mesure is not None:
        ps = mesure["score"]
        if ps < 50:
            score -= 20
            defauts.append(f"Performance mobile PageSpeed faible ({ps}/100).")
        elif ps < 80:
            score -= 10
            defauts.append(f"Performance mobile PageSpeed moyenne ({ps}/100).")
        notes.append(f"PageSpeed mobile : {ps}/100.")
    else:
        ps = -1
        if page.secondes > 3:
            score -= 15
            defauts.append(f"Réponse et HTML lents ({page.secondes:.1f} s).")
        elif page.secondes > 1.5:
            score -= 5
            defauts.append(f"Réponse et HTML à améliorer ({page.secondes:.1f} s).")
        notes.append("PageSpeed non disponible ; durée HTML seule (hors images, JS et rendu).")
    if not parseur.telephone:
        score -= 15
        defauts.append("Lien téléphonique cliquable non détecté sur l’accueil.")
    if not horaires_visibles(texte):
        score -= 15
        defauts.append("Horaires visibles non détectés sur l’accueil.")
        if parseur.donnees_horaires:
            notes.append("Horaires structurés trouvés, visibilité non confirmée.")
    if copyright and copyright < annee - 2:
        score -= 5
        defauts.append(f"Copyright ancien ({copyright}) : simple indice, pas preuve d’abandon.")
    elif not copyright:
        notes.append("Année de copyright non détectée (aucune pénalité).")
    if page.tronquee:
        notes.append("Page volumineuse : analyse limitée au premier Mo.")
    if re.search(r"\b(domain (?:name )?for sale|ce nom de domaine est a vendre|site en construction|coming soon)\b",
                 normaliser(texte)):
        defauts.append("Page de parking ou de construction probable.")
        score = min(score, 15)
    mots_nom = [m for m in normaliser(nom).split() if len(m) > 3]
    if mots_nom and not any(m in normaliser(texte) for m in mots_nom):
        notes.append("Identité du commerce non détectée dans le texte ; confirmer le lien.")
    score = max(0, score)
    correct = (score >= 70 and not page.tronquee and urlsplit(page.url).scheme == "https"
               and parseur.viewport and (ps == -1 or ps >= 50))
    return Audit("Site correct" if correct else "Site à refaire",
                 score, defauts, notes, page.url,
                 "Audit indicatif" if not page.tronquee else "À vérifier",
                 temps_html=round(page.secondes, 3), pagespeed=ps, copyright=copyright or 0)


def verifier_commerce(commerce, client, cache, pagespeed):
    liens = list(dict.fromkeys(commerce.sites))
    directs, tiers = [], list(commerce.sociaux)
    erreurs = []
    for lien in liens:
        try:
            url = url_publique(lien)
        except ErreurReseau:
            erreurs.append("URL renseignée invalide ou non publique.")
            continue
        if type_plateforme(url):
            tiers.append(url)
        else:
            directs.append((lien, url))
    if not directs:
        if erreurs:
            return Audit("Site à refaire", 0, erreurs, ["URL à confirmer manuellement."],
                         fiabilite="À vérifier", echec=True)
        if tiers:
            return Audit("Réseaux sociaux uniquement", 10, ["Aucun site propre renseigné ; lien social ou plateforme."],
                         ["La présence éventuelle d’un site indépendant reste à vérifier."],
                         site=tiers[0], fiabilite="Présomption")
        return Audit("Aucun site", 0, ["Aucun site web renseigné dans les sources ouvertes."],
                     ["Absence non démontrée : rechercher manuellement avant contact."],
                     fiabilite="Présomption")
    audits = []
    for lien, url in directs[:3]:
        cle = cle_cache("audit:v4", url, normaliser(commerce.nom), pagespeed.actif)
        ancien = cache.lire_cache(cle)
        if ancien is not None:
            audits.append(Audit(**ancien))
            continue
        try:
            try:
                page = charger_page(client, url, stop_social=type_plateforme)
            except ErreurReseau:
                if "://" in lien:
                    raise
                page = charger_page(client, url.replace("https://", "http://", 1),
                                     stop_social=type_plateforme)
            mesure = pagespeed.mesurer(page.url) if page.statut == 200 and page.html else None
            audit = noter_page(page, nom=commerce.nom, mesure=mesure)
        except Exception as e:
            erreur = str(e) if isinstance(e, ErreurReseau) else type(e).__name__
            audit = Audit("Site à refaire", 0, [f"Accès au site non vérifié : {erreur}"],
                          ["Score provisoire ; vérifier manuellement."], url, "À vérifier", True)
        if not audit.echec:
            cache.ecrire_cache(cle, audit.vers_dict(), 86400)
        audits.append(audit)
    # S'il existe un site propre vérifiable, ne pas qualifier le commerce de
    # « sans site » parce que d'autres liens sont cassés ou sociaux.
    meilleurs = [a for a in audits if not a.echec and a.categorie in ("Site correct", "Site à refaire")]
    if not meilleurs:
        meilleurs = [a for a in audits if a.echec] or audits
    a = max(meilleurs, key=lambda a: a.score)
    if len(directs) > 3:
        a.notes.append("Seuls les trois premiers sites renseignés ont été vérifiés.")
    if erreurs:
        a.notes.extend(erreurs)
    for autre in audits:
        if autre.echec and autre is not a:
            a.notes.append("Un autre lien renseigné n’a pas pu être vérifié.")
    return a


def cle_potentiel(ligne):
    ordre = {"Aucun site": 0, "Réseaux sociaux uniquement": 1, "Site à refaire": 2, "Site correct": 3}
    return (ordre.get(ligne["categorie"], 4), ligne["score"],
            ligne.get("statut_registre") != "Établissement actif confirmé",
            normaliser(ligne["nom"]), normaliser(ligne["adresse"]))
