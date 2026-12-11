import unittest

from playlist_files import parse_playlist, duration_seconds, TrackQuery
from media_sources import candidate_score, clean_title, search_text, stream_input_options, StreamURL


CSV = """Track Name,Album Name,Artist Name(s),Duration (ms)
One Last Breath,Weathered,Creed,238240
Run to the Hills - 2015 Remaster,The Number of the Beast (2015 Remaster),Iron Maiden,233506
Going Under,Fallen,Evanescence,214946
"""


class RecordingTests(unittest.TestCase):
    def setUp(self):
        self.tracks = parse_playlist(CSV.encode(), "Renault_Magnum.csv")

    def test_import_keeps_metadata_and_csv_order(self):
        self.assertEqual(list(self.tracks), [
            "One Last Breath Creed",
            "Run to the Hills - 2015 Remaster Iron Maiden",
            "Going Under Evanescence"])
        self.assertEqual(self.tracks[0].expected_duration, 238.24)
        self.assertEqual(self.tracks[1].album, "The Number of the Beast (2015 Remaster)")

    def test_reject_actual_75_second_wrong_upload(self):
        item = {"title": "One last breath - creed", "duration": 75.588}
        self.assertLess(candidate_score(item, self.tracks[0]), 0)

    def test_accept_full_recording(self):
        item = {"title": "Creed - One Last Breath (Official Audio)", "duration": 238.3}
        self.assertGreater(candidate_score(item, self.tracks[0]), 70)

    def test_live_versions_are_rejected_even_with_right_duration(self):
        for suffix in ("Live", "En Directo", "En Vivo", "Concert", "Cover", "Acoustic"):
            with self.subTest(suffix=suffix):
                item = {"title": "Creed - One Last Breath " + suffix, "duration": 238.24}
                self.assertLess(candidate_score(item, self.tracks[0]), 0)

    def test_artist_and_song_must_both_match(self):
        for title in ("Other Band - One Last Breath", "Creed - Higher"):
            self.assertLess(candidate_score({"title": title, "duration": 238.24}, self.tracks[0]), 0)

    def test_run_to_the_hills_remaster_suffix_is_not_required_in_search(self):
        self.assertEqual(search_text(self.tracks[1]), "Run to the Hills Iron Maiden")
        self.assertGreater(candidate_score(
            {"title": "Iron Maiden - Run To The Hills (Official Audio)", "duration": 233.5},
            self.tracks[1]), 70)
        self.assertLess(candidate_score(
            {"title": "Iron Maiden Run To The Hills", "duration": 217.667},
            self.tracks[1]), 0)

    def test_remaster_suffix_spellings(self):
        self.assertEqual(clean_title("Nothing Else Matters - Remastered 2021"), "Nothing Else Matters")
        self.assertEqual(clean_title("Don't Stop Believin' (2022 Remaster)"), "Don't Stop Believin'")

    def test_duration_validation(self):
        self.assertEqual(duration_seconds("3:58"), 238)
        self.assertEqual(duration_seconds("238240", True), 238.24)
        for value in ("nan", "inf", "-1", "3:65", "oops"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                duration_seconds(value)

    def test_hls_starts_at_first_segment_only_for_hls(self):
        self.assertIn("-live_start_index 0", stream_input_options(StreamURL("https://cdn.example/playlist", "m3u8_native")))
        self.assertNotIn("-live_start_index", stream_input_options(StreamURL("https://cdn.example/song.mp3", "http")))


if __name__ == "__main__":
    unittest.main()
