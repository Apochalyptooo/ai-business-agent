"""HTTP borné, réessais, quotas par hôte et protection des audits de sites."""
import hashlib
import http.client
import ipaddress
import json
import logging
import socket
import ssl
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

LOG = logging.getLogger("prospection")
USER_AGENT = "AI-Business-Agent/1.0 (prospection locale; requêtes limitées)"
class _SansRedirectionAPI(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Une redirection ne doit jamais transférer de clé vers un autre hôte.
        return None


urlopen = build_opener(_SansRedirectionAPI()).open


TRANSITOIRES = {408, 425, 429, 500, 502, 503, 504}
MAX_API = 10 * 1024 * 1024
MAX_HTML = 1_000_000


class ErreurReseau(RuntimeError):
    def __init__(self, message, *, statut=None, transitoire=False, delai=None):
        super().__init__(message)
        self.statut = statut
        self.transitoire = transitoire
        self.delai = delai


def cle_cache(prefixe, *valeurs):
    enc = json.dumps(valeurs, sort_keys=True, ensure_ascii=False).encode()
    return prefixe + ":" + hashlib.sha256(enc).hexdigest()


def retry_after(valeur):
    try:
        return max(0, float(valeur))
    except (TypeError, ValueError):
        try:
            date = parsedate_to_datetime(valeur)
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            return max(0, (date - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError):
            return None


class ClientHTTP:
    def __init__(self, *, tentatives=3, timeout=12, sommeil=time.sleep,
                 horloge=time.monotonic):
        self.tentatives = tentatives
        self.timeout = timeout
        self.sommeil = sommeil
        self.horloge = horloge
        self.derniers = {}

    def _limiter(self, groupe, intervalle):
        dernier = self.derniers.get(groupe)
        if dernier is not None:
            self.sommeil(max(0, intervalle - (self.horloge() - dernier)))
        self.derniers[groupe] = self.horloge()

    def executer(self, action, *, groupe, intervalle=1, tentatives=None):
        nombre = self.tentatives if tentatives is None else tentatives
        for i in range(nombre):
            self._limiter(groupe, intervalle)
            try:
                return action()
            except ErreurReseau as erreur:
                if not erreur.transitoire or i + 1 == nombre:
                    raise
                delai = max(2 ** i, erreur.delai or 0)
                if delai > 120:
                    LOG.warning("%s : délai Retry-After trop long ; arrêt des réessais pour cet appel.", groupe)
                    raise
                LOG.warning("%s : nouvel essai %s/%s dans %.1f s (%s)",
                            groupe, i + 2, nombre, delai, erreur)
                self.sommeil(delai)
        raise AssertionError("nombre de tentatives invalide")

    def json(self, url, *, methode="GET", corps=None, entetes=None, groupe=None,
             intervalle=1, timeout=None, tentatives=None):
        hote = urlsplit(url).hostname or "API"
        donnees = None if corps is None else json.dumps(corps).encode()
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if donnees is not None:
            headers["Content-Type"] = "application/json"
        headers.update(entetes or {})

        def action():
            try:
                req = Request(url, data=donnees, headers=headers, method=methode)
                with urlopen(req, timeout=timeout or self.timeout) as reponse:
                    brut = reponse.read(MAX_API + 1)
                if len(brut) > MAX_API:
                    raise ErreurReseau("Réponse API trop volumineuse.")
                return json.loads(brut)
            except HTTPError as erreur:
                code = erreur.code
                delai = retry_after(erreur.headers.get("Retry-After")) if erreur.headers else None
                erreur.close()
                raise ErreurReseau(f"HTTP {code}", statut=code, transitoire=code in TRANSITOIRES,
                                    delai=delai) from None
            except (URLError, OSError, http.client.HTTPException):
                raise ErreurReseau("Connexion API impossible ou délai dépassé.",
                                    transitoire=True) from None
            except ValueError:
                raise ErreurReseau("Réponse API JSON illisible.", transitoire=True) from None
        return self.executer(action, groupe=groupe or hote, intervalle=intervalle,
                             tentatives=tentatives)


def url_publique(url):
    url = str(url).strip()
    if not url or len(url) > 2048 or any(ord(c) < 33 or ord(c) == 127 for c in url):
        raise ErreurReseau("URL non valide.")
    if "://" not in url:
        url = "https://" + url
    try:
        p = urlsplit(url)
        hote = (p.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
        port = p.port
        if p.scheme.lower() not in ("http", "https") or not hote or p.username or p.password:
            raise ValueError
        if port is not None and port != (443 if p.scheme == "https" else 80):
            raise ValueError
        if "\\" in url or hote == "localhost" or hote.endswith((".localhost", ".local", ".internal")):
            raise ValueError
        try:
            ip = ipaddress.ip_address(hote)
            if not ip.is_global or ip.is_multicast:
                raise ValueError
        except ValueError:
            # Un littéral IP invalide ou non public ne doit pas passer pour un nom DNS.
            if ":" in hote or hote.replace(".", "").isdigit():
                raise
            if "." not in hote or not all(part and len(part) <= 63 and
                                          all(c.isalnum() or c == "-" for c in part)
                                          for part in hote.split(".")):
                raise
        netloc = "[" + hote + "]" if ":" in hote else hote
        return urlunsplit((p.scheme.lower(), netloc, p.path or "/", p.query, ""))
    except (ValueError, UnicodeError):
        raise ErreurReseau("URL non publique ou non valide.") from None


def ip_publique(hote, port):
    # Toutes les réponses DNS doivent être publiques; l'adresse choisie est
    # ensuite utilisée directement, sans seconde résolution (DNS rebinding).
    try:
        infos = socket.getaddrinfo(hote, port, type=socket.SOCK_STREAM)
    except OSError:
        raise ErreurReseau("Nom de domaine non résolu.", transitoire=True) from None
    ips = list(dict.fromkeys(info[4][0] for info in infos))
    if not ips or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast
                      for ip in ips):
        raise ErreurReseau("Adresse réseau privée ou réservée interdite.")
    # Préférer IPv4 si les deux familles sont disponibles.
    return sorted(ips, key=lambda ip: ":" in ip)[0]


class _ConnexionHTTP(http.client.HTTPConnection):
    def __init__(self, hote, ip, port, timeout, https):
        super().__init__(hote, port, timeout=timeout)
        self.ip, self.https = ip, https

    def connect(self):
        sock = socket.create_connection((self.ip, self.port), self.timeout)
        try:
            self.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host) if self.https else sock
        except BaseException:
            sock.close()
            raise


@dataclass
class Page:
    url: str
    statut: int
    html: str
    secondes: float
    tronquee: bool = False


def _charger_page(url, timeout):
    p = urlsplit(url_publique(url))
    port = 443 if p.scheme == "https" else 80
    debut = time.monotonic()
    ip = ip_publique(p.hostname, port)
    connexion = _ConnexionHTTP(p.hostname, ip, port, timeout, p.scheme == "https")
    try:
        chemin = p.path + ("?" + p.query if p.query else "")
        connexion.request("GET", chemin, headers={
            "User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml",
            "Accept-Encoding": "identity", "Connection": "close",
        })
        reponse = connexion.getresponse()
        statut = reponse.status
        if statut in TRANSITOIRES:
            raise ErreurReseau(f"HTTP {statut}", statut=statut, transitoire=True,
                                delai=retry_after(reponse.getheader("Retry-After")))
        if statut in (301, 302, 303, 307, 308):
            destination = reponse.getheader("Location")
            if not destination:
                raise ErreurReseau("Redirection sans destination.")
            return statut, urljoin(url, destination), "", time.monotonic() - debut, False
        mime = (reponse.getheader("Content-Type") or "").lower()
        if statut != 200 or (mime and "html" not in mime):
            return statut, "", "", time.monotonic() - debut, False
        if reponse.getheader("Content-Encoding", "identity").lower() != "identity":
            raise ErreurReseau("Encodage de page non pris en charge.")
        # Limites de taille et de durée. read1 réalise au plus une lecture réseau.
        contenu = bytearray()
        while len(contenu) <= MAX_HTML:
            restant = timeout - (time.monotonic() - debut)
            if restant <= 0:
                raise ErreurReseau("Téléchargement trop lent.", transitoire=True)
            if connexion.sock is not None:
                connexion.sock.settimeout(restant)
            bloc = reponse.read1(min(65536, MAX_HTML + 1 - len(contenu)))
            if not bloc:
                break
            contenu.extend(bloc)
        charset = reponse.headers.get_content_charset() or "utf-8"
        try:
            html = bytes(contenu[:MAX_HTML]).decode(charset, errors="replace")
        except LookupError:
            html = bytes(contenu[:MAX_HTML]).decode("utf-8", errors="replace")
        return statut, "", html, time.monotonic() - debut, len(contenu) > MAX_HTML
    except ssl.SSLError:
        raise ErreurReseau("Certificat TLS ou connexion HTTPS invalide.") from None
    except (OSError, http.client.HTTPException, UnicodeError):
        raise ErreurReseau("Site inaccessible ou délai dépassé.", transitoire=True) from None
    finally:
        connexion.close()


def charger_page(client, url, *, limite_redirections=5, stop_social=None):
    visitees = set()
    total = 0.0
    for _ in range(limite_redirections + 1):
        url = url_publique(url)
        if stop_social and stop_social(url):
            return Page(url, 0, "", total)
        if url in visitees:
            raise ErreurReseau("Boucle de redirections.")
        visitees.add(url)
        hote = urlsplit(url).hostname
        statut, destination, html, secondes, tronquee = client.executer(
            lambda: _charger_page(url, client.timeout), groupe="site:" + hote, intervalle=1.5)
        total += secondes
        if not destination:
            return Page(url, statut, html, total, tronquee)
        url = destination
    raise ErreurReseau("Trop de redirections.")
