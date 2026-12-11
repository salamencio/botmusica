import base64
import hashlib
import json
from pathlib import Path
import tempfile
import time
import unittest
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch
from urllib.error import HTTPError

from spotify_client import SpotifyClient, SpotifyError, http_json, playlist_id

PLAYLIST = "6gY4qtbvG26TKKhw7NnpIS"
LINK = "https://open.spotify.com/playlist/" + PLAYLIST


class SpotifyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "tokens.json"
        self.env = {
            "SPOTIFY_CLIENT_ID": "test-client",
            "SPOTIFY_CLIENT_SECRET": "test-secret",
            "APP_URL": "https://test.fadehost.app",
        }
        self.calls = []
        self.responses = []

    def tearDown(self):
        self.temp.cleanup()

    def request(self, method, url, data, headers):
        self.calls.append((method, url, data, headers))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def client(self):
        return SpotifyClient(self.env, self.request, self.path)

    def test_links(self):
        for link in (LINK, LINK + "?si=example", LINK + "/", "spotify:playlist:" + PLAYLIST,
                     "https://open.spotify.com/intl-es/playlist/" + PLAYLIST):
            self.assertEqual(playlist_id(link), PLAYLIST)
        for link in ("https://evil.example/playlist/" + PLAYLIST, "http://open.spotify.com/playlist/" + PLAYLIST,
                     "https://open.spotify.com/album/" + PLAYLIST, LINK + "/extra"):
            with self.assertRaises(SpotifyError):
                playlist_id(link)

    async def test_authorization_and_replay_protection(self):
        client = self.client()
        params = parse_qs(urlparse(client.authorization_url()).query)
        state = params["state"][0]
        verifier = client.pending[state][1]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        self.assertEqual(params["code_challenge"], [challenge])
        self.assertEqual(set(params["scope"][0].split()), {"playlist-read-private", "playlist-read-collaborative"})
        self.responses = [{"access_token": "access", "refresh_token": "refresh", "expires_in": 3600}]
        await client.complete_authorization({"state": state, "code": "one-use-code"})
        self.assertEqual(json.loads(self.path.read_text())["refresh_token"], "refresh")
        self.assertEqual(self.calls[0][2]["code_verifier"], verifier)
        self.assertEqual(self.calls[0][2]["redirect_uri"], params["redirect_uri"][0])
        with self.assertRaises(SpotifyError):
            await client.complete_authorization({"state": state, "code": "one-use-code"})
        self.assertEqual(len(self.calls), 1)

    async def test_forged_and_expired_states(self):
        client = self.client()
        with self.assertRaises(SpotifyError):
            await client.complete_authorization({"state": "forged", "code": "code"})
        client.pending["expired"] = (time.monotonic() - 1, "verifier", "https://test/callback")
        with self.assertRaises(SpotifyError):
            await client.complete_authorization({"state": "expired", "code": "code"})
        self.assertEqual(self.calls, [])

    async def test_denied_authorization(self):
        client = self.client()
        state = parse_qs(urlparse(client.authorization_url()).query)["state"][0]
        with self.assertRaisesRegex(SpotifyError, "No has autorizado"):
            await client.complete_authorization({"state": state, "error": "access_denied"})
        self.assertFalse(self.path.exists())

    async def test_requires_user_authorization(self):
        with self.assertRaisesRegex(SpotifyError, "/spotify"):
            await self.client().tracks(LINK)
        self.assertEqual(self.calls, [])

    async def test_refresh_rotation_cache_and_restart(self):
        self.env["SPOTIFY_REFRESH_TOKEN"] = "old-refresh"
        client = self.client()
        self.responses = [{"access_token": "first", "refresh_token": "rotated", "expires_in": 3600}]
        self.assertEqual(await client.token(), "first")
        self.assertEqual(await client.token(), "first")
        self.assertEqual(len(self.calls), 1)
        restarted = self.client()
        self.assertEqual(restarted.refresh_token, "rotated")
        self.responses = [{"access_token": "second", "expires_in": 3600}]
        self.assertEqual(await restarted.token(), "second")
        self.assertEqual(self.calls[-1][2]["refresh_token"], "rotated")
        self.assertEqual(json.loads(self.path.read_text())["refresh_token"], "rotated")

    async def test_pagination_items_and_legacy_tracks(self):
        self.env["SPOTIFY_REFRESH_TOKEN"] = "refresh"
        next_page = "https://api.spotify.com/v1/playlists/" + PLAYLIST + "/items?offset=50"
        self.responses = [
            {"access_token": "access", "expires_in": 3600},
            {"items": [{"item": {"name": "Song", "artists": [{"name": "Artist"}]}},
                       {"item": None}, {"item": {"is_local": True}}],
             "next": next_page},
            {"items": [{"track": {"name": "Other", "artists": [{"name": "Band"}]}},
                       {"item": {"type": "episode", "name": "Podcast"}}], "next": None},
        ]
        self.assertEqual(await self.client().tracks(LINK), ["Song Artist", "Other Band"])
        self.assertEqual(self.calls[2][1], next_page)

    async def test_no_bearer_token_to_untrusted_pagination(self):
        self.env["SPOTIFY_REFRESH_TOKEN"] = "refresh"
        self.responses = [{"access_token": "access"}, {"items": [], "next": "https://evil.example/items"}]
        with self.assertRaisesRegex(SpotifyError, "paginacion"):
            await self.client().tracks(LINK)
        self.assertEqual(len(self.calls), 2)

    async def test_limit_to_500_songs(self):
        self.env["SPOTIFY_REFRESH_TOKEN"] = "refresh"
        row = {"item": {"name": "Song", "artists": [{"name": "Band"}]}}
        self.responses = [{"access_token": "access"}, {"items": [row] * 501, "next": None}]
        self.assertEqual(len(await self.client().tracks(LINK)), 500)

    def test_credentials_not_reused_for_another_app(self):
        self.path.write_text(json.dumps({"client_id": "different", "refresh_token": "private"}))
        self.assertEqual(self.client().refresh_token, "")

    def test_https_callback_required(self):
        self.env["APP_URL"] = "http://test.example"
        with self.assertRaises(SpotifyError):
            self.client().authorization_url()

    def test_http_errors_do_not_expose_secrets(self):
        for code in (400, 401, 403, 404, 429, 500):
            error = HTTPError("https://example.test?code=private-code", code, "private-secret", {}, None)
            with self.subTest(code=code), patch("spotify_client.urlopen", side_effect=error):
                with self.assertRaises(SpotifyError) as caught:
                    http_json("GET", "https://api.spotify.com/v1/test")
                self.assertNotIn("private-secret", str(caught.exception))
                self.assertNotIn("private-code", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
