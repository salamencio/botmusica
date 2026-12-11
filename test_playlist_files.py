import ast
import asyncio
from collections import deque
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from playlist_files import parse_playlist, MAX_BYTES


class FileTests(unittest.TestCase):
    def test_txt_preserves_order_and_duplicates(self):
        self.assertEqual(parse_playlist(b"# Lista\nEvanescence - Going Under\n\nMCR - Helena\nEvanescence - Going Under", "lista.txt"),
                         ["Evanescence - Going Under", "MCR - Helena", "Evanescence - Going Under"])

    def test_utf8_bom_and_windows_text(self):
        self.assertEqual(parse_playlist("Título Artista".encode("utf-8-sig"), "lista.TXT"), ["Título Artista"])
        self.assertEqual(parse_playlist("Corazón Artista".encode("cp1252"), "lista.txt"), ["Corazón Artista"])

    def test_utf16(self):
        self.assertEqual(parse_playlist("Canción Artista".encode("utf-16"), "lista.txt"), ["Canción Artista"])

    def test_exportify_csv(self):
        data = 'Track URI,Track Name,Album Name,Artist Name(s)\nspotify:track:123,"Song, Part I",Album,"Band; Guest"\n'
        self.assertEqual(parse_playlist(data.encode(), "lista.csv"), ["Song, Part I Band; Guest"])

    def test_semicolon_headers_and_quotes(self):
        data = 'Título;Artista\n"Nombre; subtítulo";"Grupo ""Uno"""\n'
        self.assertEqual(parse_playlist(data.encode(), "lista.csv"), ['Nombre; subtítulo Grupo "Uno"'])

    def test_csv_without_headers(self):
        self.assertEqual(parse_playlist(b"Going Under,Evanescence\nHelena,My Chemical Romance\n", "lista.csv"),
                         ["Going Under Evanescence", "Helena My Chemical Romance"])

    def test_tsv(self):
        self.assertEqual(parse_playlist(b"Title\tArtist\nSong\tBand\n", "lista.tsv"), ["Song Band"])

    def test_empty_files(self):
        for raw in (b"", b"\n\n", b"# comentario"):
            with self.assertRaises(ValueError):
                parse_playlist(raw, "lista.txt")

    def test_limits(self):
        self.assertEqual(len(parse_playlist(b"Song\n" * 500, "lista.txt")), 500)
        with self.assertRaises(ValueError):
            parse_playlist(b"Song\n" * 501, "lista.txt")
        with self.assertRaises(ValueError):
            parse_playlist(b"a" * (MAX_BYTES + 1), "lista.txt")
        with self.assertRaises(ValueError):
            parse_playlist(b"a" * 201, "lista.txt")

    def test_reject_binary_and_unknown_extension(self):
        for raw, name in ((b"abc\x00def", "lista.txt"), (b"Song", "lista.exe")):
            with self.assertRaises(ValueError):
                parse_playlist(raw, name)

    def test_spotify_link_requires_names(self):
        for link in ("spotify:track:abc", "https://open.spotify.com/playlist/abc"):
            with self.assertRaisesRegex(ValueError, "nombres"):
                parse_playlist(link.encode(), "lista.txt")

    def test_missing_title_column_and_empty_rows(self):
        with self.assertRaisesRegex(ValueError, "columna"):
            parse_playlist(b"Track URI,Artist\nspotify:track:123,Band\n", "lista.csv")
        with self.assertRaisesRegex(ValueError, "sin titulo"):
            parse_playlist(b"Title,Artist\n,Band\n", "lista.csv")

    def test_malformed_csv(self):
        with self.assertRaisesRegex(ValueError, "mal formado"):
            parse_playlist(b'Title,Artist\n"Song,Band\n', "lista.csv")


class ImportCommandTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Exercise the actual command controller without importing Discord or making network calls.
        source = ast.parse(Path(__file__).with_name("bot.py").read_text(encoding="utf-8"))
        function = next(node for node in source.body if isinstance(node, ast.AsyncFunctionDef) and node.name == "discord_control")
        clear = next(node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == "clear_pending")
        module = ast.Module(body=[clear, function], type_ignores=[])
        self.queue = deque()
        class VoiceChannel:
            pass
        self.channel = VoiceChannel()
        self.vc = SimpleNamespace(is_connected=lambda: True, is_playing=lambda: False, is_paused=lambda: False, channel=self.channel)
        self.guild = SimpleNamespace(id=1, voice_client=self.vc)
        self.interaction = SimpleNamespace(
            guild_id=1,
            user=SimpleNamespace(voice=SimpleNamespace(channel=self.channel)),
            response=SimpleNamespace(send_message=AsyncMock(), defer=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
        )
        self.connect = AsyncMock(return_value=self.vc)
        self.tasks = []
        async def advance():
            pass
        def create_task(coroutine):
            self.tasks.append(True)
            coroutine.close()
        self.namespace = {
            "configured_guild": lambda: self.guild,
            "discord": SimpleNamespace(VoiceChannel=VoiceChannel),
            "queue": self.queue, "lock": asyncio.Lock(), "connect_voice": self.connect,
            "generation": 0, "queue_revision": 0, "current": "Old song", "error": "", "stop_audio": Mock(),
            "parse_playlist": parse_playlist, "asyncio": SimpleNamespace(create_task=create_task),
            "advance": advance, "logging": SimpleNamespace(exception=lambda *args: None),
        }
        exec(compile(module, "bot.py", "exec"), self.namespace)
        self.control = self.namespace["discord_control"]
        self.attachment = SimpleNamespace(filename="lista.txt", read=AsyncMock(return_value=b"Song Band\nOther Artist"))

    async def test_adds_file_in_order_and_starts_queue(self):
        self.queue.append("Existing")
        await self.control(self.interaction, "import_file", attachment=self.attachment, replace=False)
        self.assertEqual(list(self.queue), ["Existing", "Song Band", "Other Artist"])
        self.interaction.response.defer.assert_awaited_once()
        self.assertEqual(self.tasks, [True])
        self.assertIn("2 canciones", self.interaction.followup.send.call_args.args[0])

    async def test_full_queue_is_preserved(self):
        self.queue.extend(["Existing"] * 499)
        await self.control(self.interaction, "import_file", attachment=self.attachment, replace=False)
        self.assertEqual(len(self.queue), 499)
        self.assertEqual(self.tasks, [])
        self.connect.assert_not_awaited()
        self.assertIn("Cola llena", self.interaction.followup.send.call_args.args[0])

    async def test_bad_file_does_not_mutate_queue(self):
        self.queue.append("Existing")
        self.attachment.read.return_value = b""
        await self.control(self.interaction, "import_file", attachment=self.attachment, replace=False)
        self.assertEqual(list(self.queue), ["Existing"])
        self.assertEqual(self.tasks, [])

    async def test_voice_membership_required(self):
        self.interaction.user.voice = None
        await self.control(self.interaction, "import_file", attachment=self.attachment, replace=False)
        self.attachment.read.assert_not_awaited()
        self.interaction.response.send_message.assert_awaited_once()

    async def test_different_voice_channel_rejected(self):
        self.vc.channel = object()
        await self.control(self.interaction, "import_file", attachment=self.attachment, replace=False)
        self.assertEqual(list(self.queue), [])
        self.assertEqual(self.tasks, [])

    async def test_download_failure_has_clear_generic_error(self):
        self.attachment.read.side_effect = OSError("network")
        await self.control(self.interaction, "import_file", attachment=self.attachment, replace=False)
        self.assertEqual(list(self.queue), [])
        self.interaction.followup.send.assert_awaited_once()


    async def test_reimport_replaces_and_restarts_in_file_order(self):
        self.queue.extend(["Old pending", "Another old pending"])
        self.vc.is_playing = lambda: True
        await self.control(self.interaction, "import_file", attachment=self.attachment)
        self.assertEqual(list(self.queue), ["Song Band", "Other Artist"])
        self.assertEqual(self.namespace["generation"], 1)
        self.assertEqual(self.namespace["queue_revision"], 1)
        self.assertIsNone(self.namespace["current"])
        self.namespace["stop_audio"].assert_called_once_with(self.vc)

    async def test_invalid_replacement_does_not_stop_old_playback(self):
        self.queue.append("Old pending")
        self.attachment.read.return_value = b""
        await self.control(self.interaction, "import_file", attachment=self.attachment)
        self.assertEqual(list(self.queue), ["Old pending"])
        self.namespace["stop_audio"].assert_not_called()


if __name__ == "__main__":
    unittest.main()
