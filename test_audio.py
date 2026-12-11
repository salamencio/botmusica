import ast
import asyncio
from collections import deque
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from media_sources import audio_formats, candidate_score, is_preview, opus_options, resolve, OPUS_BITRATE


def stream(title="Band Song", url="https://audio.example/full", **extra):
    return {"title": title, "url": url, "format_id": "opus", "acodec": "opus",
            "vcodec": "none", "ext": "webm", **extra}


class FakeFactory:
    def __init__(self, results):
        self.results = results
        self.calls = []
        self.options = []

    def __call__(self, options):
        self.options.append(options)
        parent = self
        class Downloader:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def extract_info(self, target, download=False):
                parent.calls.append(target)
                value = parent.results.get(target)
                if isinstance(value, Exception):
                    raise value
                if isinstance(value, dict) and value.get("formats") is not None:
                    formats = list(options["format"]({"formats": value["formats"]}))
                    return {**value, **formats[-1]} if formats else None
                return value
        return Downloader()


class SourceTests(unittest.TestCase):
    def test_preview_formats_are_excluded_before_selection(self):
        full = stream(format_id="hls_opus_128")
        preview = stream(format_id="http_mp3_128_preview")
        self.assertEqual(list(audio_formats({"formats": [full, preview]})), [full])

    def test_reject_preview_url_and_drm(self):
        for info in (stream(is_preview=True), stream(has_drm=True),
                     stream(url="https://cdn.example/preview/123"),
                     stream(url="https://cdn.example/playlist/0/30/clip.mp3"),
                     stream(format_note="Preview"), stream(access="blocked")):
            self.assertEqual(list(audio_formats({"formats": [info]})), [])

    def test_audio_only_preferred_over_video(self):
        audio = stream()
        video = stream(vcodec="avc1", format_id="video")
        self.assertEqual(list(audio_formats({"formats": [audio, video]})), [audio])

    def test_reject_non_http_audio(self):
        self.assertEqual(list(audio_formats({"formats": [stream(url="file:///secret")]})), [])

    def test_unrequested_remix_penalty(self):
        self.assertGreater(candidate_score({"title": "Band Song Official Audio"}, "Band Song"),
                           candidate_score({"title": "Band Song Remix"}, "Band Song"))
        self.assertGreaterEqual(candidate_score({"title": "Band Song Remix"}, "Band Song Remix"), 100)

    def test_youtube_preferred_and_only_best_match_resolved(self):
        factory = FakeFactory({
            "ytsearch10:Band Song official audio": {"entries": [
                {"title": "Band Song Remix", "url": "https://youtube.com/watch?v=remix"},
                {"title": "Band Song Official Audio", "url": "https://youtube.com/watch?v=official"}]},
            "https://youtube.com/watch?v=official": stream("Band Song Official Audio"),
        })
        self.assertEqual(resolve("Band Song", factory), ("https://audio.example/full", "Band Song Official Audio"))
        self.assertNotIn("https://youtube.com/watch?v=remix", factory.calls)
        self.assertFalse(any(call.startswith("scsearch") for call in factory.calls))

    def test_soundcloud_fallback_when_youtube_unavailable(self):
        factory = FakeFactory({
            "ytsearch10:Band Song official audio": RuntimeError("unavailable"),
            "scsearch10:Band Song": {"entries": [{"title": "Band Song", "url": "https://soundcloud.com/band/song"}]},
            "https://soundcloud.com/band/song": stream(),
        })
        self.assertEqual(resolve("Band Song", factory)[1], "Band Song")

    def test_preview_not_selected_even_if_provider_only_offers_previews(self):
        factory = FakeFactory({
            "scsearch10:Band Song": {"entries": [{"title": "Band Song", "url": "https://soundcloud.com/band/song"}]},
            "https://soundcloud.com/band/song": {"title": "Band Song", "formats": [stream(format_id="mp3_preview")]},
        })
        with self.assertRaisesRegex(ValueError, "version completa"):
            resolve("Band Song", factory)

    def test_explicit_remix_link_respected(self):
        target = "https://soundcloud.com/band/remix"
        factory = FakeFactory({target: stream("Band Song Remix")})
        self.assertEqual(resolve(target, factory)[1], "Band Song Remix")
        self.assertEqual(factory.calls, [target])

    def test_untrusted_link_rejected_without_fetching(self):
        factory = FakeFactory({})
        with self.assertRaises(ValueError):
            resolve("https://evil.example/track", factory)
        self.assertEqual(factory.calls, [])

    def test_music_encoder_settings(self):
        self.assertEqual(OPUS_BITRATE, 192)
        options = opus_options(.5)
        self.assertIn("-application audio", options)
        self.assertIn("-vbr on", options)
        self.assertIn("-frame_duration 20", options)
        self.assertIn("volume=0.500", options)
        self.assertNotIn("loudnorm", options)


class ClearQueueTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        source = ast.parse(Path(__file__).with_name("bot.py").read_text(encoding="utf-8"))
        names = {"clear_pending", "discord_control", "advance"}
        functions = [node for node in source.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names]
        class VoiceChannel:
            pass
        self.channel = VoiceChannel()
        self.vc = SimpleNamespace(channel=self.channel, is_connected=lambda: True,
                                  is_playing=lambda: False, is_paused=lambda: False, stop=Mock())
        self.guild = SimpleNamespace(id=1, voice_client=self.vc)
        self.interaction = SimpleNamespace(
            guild_id=1, user=SimpleNamespace(voice=SimpleNamespace(channel=self.channel)),
            response=SimpleNamespace(send_message=AsyncMock(), defer=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()))
        self.queue = deque(["Pending one", "Pending two"])
        self.ns = {
            "queue": self.queue, "queue_revision": 0, "current": "Playing", "error": "old error",
            "configured_guild": lambda: self.guild,
            "discord": SimpleNamespace(VoiceChannel=VoiceChannel),
            "lock": asyncio.Lock(), "asyncio": asyncio, "resolve": Mock(),
            "ensure_voice_ready": AsyncMock(), "make_opus": Mock(), "start_audio": Mock(),
            "shutil": SimpleNamespace(which=lambda name: "/usr/bin/ffmpeg"),
            "logging": SimpleNamespace(exception=Mock(), warning=Mock()),
        }
        exec(compile(ast.Module(body=functions, type_ignores=[]), "bot.py", "exec"), self.ns)

    async def test_clear_preserves_current_song(self):
        await self.ns["discord_control"](self.interaction, "clear")
        self.assertEqual(list(self.queue), [])
        self.assertEqual(self.ns["current"], "Playing")
        self.assertEqual(self.ns["error"], "")
        self.vc.stop.assert_not_called()
        self.assertIn("2 canciones", self.interaction.followup.send.call_args.args[0])

    async def test_clear_does_not_wait_for_resolving_lock(self):
        await self.ns["lock"].acquire()
        try:
            await asyncio.wait_for(self.ns["discord_control"](self.interaction, "clear"), .5)
            self.assertEqual(len(self.queue), 0)
        finally:
            self.ns["lock"].release()

    async def test_other_channel_cannot_clear(self):
        self.vc.channel = object()
        await self.ns["discord_control"](self.interaction, "clear")
        self.assertEqual(len(self.queue), 2)
        self.assertEqual(self.ns["queue_revision"], 0)

    async def test_clear_without_bot_connection(self):
        self.guild.voice_client = None
        await self.ns["discord_control"](self.interaction, "clear")
        self.assertEqual(len(self.queue), 0)

    async def test_cleared_inflight_track_is_not_started(self):
        self.ns["current"] = None
        resolving, release = asyncio.Event(), asyncio.Event()
        async def to_thread(*args):
            resolving.set()
            await release.wait()
            return "https://audio.example/song", "Prepared track"
        self.ns["asyncio"] = SimpleNamespace(to_thread=to_thread, wait_for=asyncio.wait_for)
        task = asyncio.create_task(self.ns["advance"]())
        await asyncio.wait_for(resolving.wait(), 1)
        self.ns["clear_pending"]()
        release.set()
        await asyncio.wait_for(task, 1)
        self.ns["start_audio"].assert_not_called()
        self.assertEqual(self.ns["error"], "")
        self.assertEqual(len(self.queue), 0)


    async def test_failed_track_stays_first_and_no_automatic_skip(self):
        original = list(self.queue)
        def fail(*args):
            raise ValueError("No matching complete recording")
        self.ns["resolve"] = fail
        await self.ns["advance"]()
        self.assertEqual(list(self.queue), original)
        self.ns["start_audio"].assert_not_called()
        self.assertIn("conservar el orden", self.ns["error"])

    async def test_skip_removes_only_failed_head(self):
        self.ns["asyncio"] = SimpleNamespace(create_task=lambda task: task.close())
        await self.ns["discord_control"](self.interaction, "skip")
        self.assertEqual(list(self.queue), ["Pending two"])
        self.vc.stop.assert_not_called()


if __name__ == "__main__":
    unittest.main()
