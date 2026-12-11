import unittest
from check_config import configuration_errors


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            "DISCORD_TOKEN": "example-token",
            "DISCORD_GUILD_ID": "123456789012345678",
            "PANEL_PASSWORD": "example-password-for-test",
        }

    def test_valid_config_without_spotify(self):
        self.assertEqual(configuration_errors(self.env, True), [])

    def test_missing_required_variables(self):
        self.assertEqual(len(configuration_errors({}, True)), 3)

    def test_invalid_guild(self):
        for guild in ("0", "-1", "abc", "１２３"):
            with self.subTest(guild=guild):
                self.env["DISCORD_GUILD_ID"] = guild
                self.assertTrue(configuration_errors(self.env, True))

    def test_port_range(self):
        for port in ("0", "65536", "abc", ""):
            with self.subTest(port=port):
                self.env["PORT"] = port
                self.assertTrue(configuration_errors(self.env, True))

    def test_server_port_fallback(self):
        self.env["SERVER_PORT"] = "9000"
        self.assertEqual(configuration_errors(self.env, True), [])

    def test_partial_spotify_config(self):
        self.env["SPOTIFY_CLIENT_ID"] = "example"
        self.assertTrue(configuration_errors(self.env, True))
        self.env["SPOTIFY_CLIENT_SECRET"] = "example"
        self.assertEqual(configuration_errors(self.env, True), [])

    def test_ffmpeg_required(self):
        self.assertTrue(configuration_errors(self.env, False))

    def test_no_secret_in_error_messages(self):
        self.env["DISCORD_TOKEN"] = " secret-test-value "
        messages = " ".join(configuration_errors(self.env, True))
        self.assertNotIn("secret-test-value", messages)

    def test_blank_password_rejected(self):
        self.env["PANEL_PASSWORD"] = " " * 20
        self.assertTrue(configuration_errors(self.env, True))


if __name__ == "__main__":
    unittest.main()
