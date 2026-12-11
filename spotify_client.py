"""Spotify: autorizacion de usuario y lectura de playlists, sin registrar secretos."""
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


class SpotifyError(ValueError):
    pass


def playlist_id(link):
    link = link.strip()
    match = re.fullmatch(r"spotify:playlist:([A-Za-z0-9]{22})", link)
    if match:
        return match.group(1)
    parsed = urlparse(link)
    match = re.fullmatch(r"/(?:intl-[a-zA-Z-]+/)?playlist/([A-Za-z0-9]{22})/?", parsed.path)
    if parsed.scheme != "https" or parsed.netloc != "open.spotify.com" or not match:
        raise SpotifyError("Enlace invalido. Copia Compartir > Copiar enlace de la playlist en Spotify.")
    return match.group(1)


def http_json(method, url, data=None, headers=None):
    body = urlencode(data).encode() if data is not None else None
    headers = dict(headers or {})
    if body is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    try:
        with urlopen(Request(url, data=body, headers=headers, method=method), timeout=25) as response:
            return json.load(response)
    except HTTPError as exc:
        # Never include response bodies, authorization codes or credentials in logs.
        if exc.code == 401:
            raise SpotifyError("Spotify 401: autorizacion caducada. Usa /spotify para volver a conectar.") from None
        if exc.code == 403:
            raise SpotifyError("Spotify 403: acceso denegado. Conecta tu cuenta con /spotify; revisa Premium, usuarios autorizados de la app y acceso a la lista.") from None
        if exc.code == 404:
            raise SpotifyError("Spotify 404: lista inexistente o no accesible para esta cuenta o aplicacion.") from None
        if exc.code == 429:
            raise SpotifyError("Spotify limita temporalmente las peticiones. Espera y vuelve a intentar.") from None
        if exc.code == 400:
            raise SpotifyError("Spotify rechazo la autorizacion. Genera un enlace nuevo con /spotify y comprueba la Redirect URI.") from None
        raise SpotifyError(f"Spotify no pudo completar la peticion (HTTP {exc.code}).") from None
    except (URLError, TimeoutError, OSError):
        raise SpotifyError("No se pudo conectar con Spotify. Vuelve a intentarlo en unos instantes.") from None


class SpotifyClient:
    def __init__(self, env=None, request=http_json, token_file=None):
        self.env = os.environ if env is None else env
        default_path = Path("/data/spotify-tokens.json") if Path("/data").is_dir() else Path(__file__).with_name(".spotify_tokens.json")
        self.token_file = Path(token_file or self.env.get("SPOTIFY_TOKEN_FILE") or default_path)
        self.request = request
        self.pending = {}
        self.access_token = ""
        self.expires = 0
        self.refresh_token = self.env.get("SPOTIFY_REFRESH_TOKEN", "")
        self.refresh_lock = asyncio.Lock()
        try:
            saved = json.loads(self.token_file.read_text(encoding="utf-8"))
            if saved.get("client_id") == self.env.get("SPOTIFY_CLIENT_ID"):
                self.refresh_token = saved.get("refresh_token") or self.refresh_token
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def credentials(self):
        client_id = self.env.get("SPOTIFY_CLIENT_ID", "").strip()
        secret = self.env.get("SPOTIFY_CLIENT_SECRET", "").strip()
        if not client_id or not secret:
            raise SpotifyError("Configura SPOTIFY_CLIENT_ID y SPOTIFY_CLIENT_SECRET en FadeHost.")
        return client_id, secret

    def authorization_url(self):
        client_id, _ = self.credentials()
        redirect = self.env.get("SPOTIFY_REDIRECT_URI", "").strip()
        if not redirect:
            base = self.env.get("APP_URL", "").rstrip("/")
            redirect = base + "/spotify/callback" if base else ""
        parsed = urlparse(redirect)
        if parsed.scheme != "https" or not parsed.netloc or parsed.query or parsed.fragment:
            raise SpotifyError("Activa temporalmente la direccion HTTPS en FadeHost y registra su URL /spotify/callback en las Redirect URIs de tu app de Spotify.")
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        # One outstanding connection, valid for ten minutes.
        self.pending = {state: (time.monotonic() + 600, verifier, redirect)}
        return "https://accounts.spotify.com/authorize?" + urlencode({
            "client_id": client_id, "response_type": "code", "redirect_uri": redirect,
            "state": state, "scope": "playlist-read-private playlist-read-collaborative",
            "code_challenge_method": "S256", "code_challenge": challenge,
            "show_dialog": "true",
        })

    async def token_request(self, data):
        client_id, secret = self.credentials()
        basic = base64.b64encode((client_id + ":" + secret).encode()).decode()
        return await asyncio.to_thread(
            self.request, "POST", "https://accounts.spotify.com/api/token", data,
            {"Authorization": "Basic " + basic},
        )

    def save_tokens(self, data):
        access = data.get("access_token")
        refresh = data.get("refresh_token") or self.refresh_token
        if not access or not refresh:
            raise SpotifyError("Spotify no devolvio la autorizacion completa. Usa /spotify de nuevo.")
        self.token_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.token_file.with_name(self.token_file.name + "." + secrets.token_hex(8))
        try:
            fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump({"client_id": self.env.get("SPOTIFY_CLIENT_ID"), "refresh_token": refresh}, file)
            os.replace(temporary, self.token_file)
        finally:
            temporary.unlink(missing_ok=True)
        self.refresh_token = refresh
        self.access_token = access
        self.expires = time.monotonic() + max(0, int(data.get("expires_in", 3600)) - 60)

    async def complete_authorization(self, query):
        pending = self.pending.pop(query.get("state", ""), None)
        if not pending or pending[0] < time.monotonic():
            raise SpotifyError("Enlace de conexion caducado o invalido. Genera otro con /spotify.")
        if query.get("error") or not query.get("code"):
            raise SpotifyError("No has autorizado Spotify. Puedes intentarlo otra vez con /spotify.")
        async with self.refresh_lock:
            data = await self.token_request({
                "grant_type": "authorization_code", "code": query["code"],
                "redirect_uri": pending[2], "code_verifier": pending[1],
            })
            self.save_tokens(data)

    async def token(self):
        async with self.refresh_lock:
            if self.access_token and self.expires > time.monotonic():
                return self.access_token
            if not self.refresh_token:
                raise SpotifyError("Falta autorizar tu cuenta de Spotify. Un administrador debe ejecutar /spotify una vez.")
            data = await self.token_request({"grant_type": "refresh_token", "refresh_token": self.refresh_token})
            self.save_tokens(data)
            return self.access_token

    async def tracks(self, link):
        identifier = playlist_id(link)
        token = await self.token()
        path = "/v1/playlists/" + identifier + "/items"
        url = "https://api.spotify.com" + path + "?limit=50"
        result = []
        visited = set()
        while url and len(result) < 500:
            parsed = urlparse(url)
            if parsed.scheme != "https" or parsed.netloc != "api.spotify.com" or parsed.path != path or url in visited:
                raise SpotifyError("Spotify devolvio una paginacion invalida.")
            visited.add(url)
            data = await asyncio.to_thread(self.request, "GET", url, None, {"Authorization": "Bearer " + token})
            for row in data.get("items", []):
                item = (row.get("item") or row.get("track")) if isinstance(row, dict) else None
                if not item or item.get("is_local") or item.get("type", "track") != "track":
                    continue
                artists = " ".join(a["name"] for a in item.get("artists", []) if a.get("name"))
                if item.get("name") and artists:
                    result.append(item["name"] + " " + artists)
            url = data.get("next")
        if not result:
            raise SpotifyError("La lista no contiene canciones importables para esta cuenta.")
        return result[:500]
