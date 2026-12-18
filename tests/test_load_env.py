"""Host-side unit tests for tools/load_env.py (stdlib unittest, zero deps)."""
import importlib.util
import os
import tempfile
import unittest

SCRIPT_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "tools", "load_env.py")
)


class FakePioEnv:
    def __init__(self, project_dir, pioenv="esp32s2mini", options=None):
        self.project_dir = project_dir
        self.pioenv = pioenv
        self.options = options or {}
        self.replaced = {}

    def subst(self, expr):
        return {
            "$PROJECT_DIR": self.project_dir,
            "$PIOENV": self.pioenv,
        }.get(expr, expr)

    def GetProjectOption(self, key, default=""):
        return self.options.get(key, default)

    def Replace(self, **kwargs):
        self.replaced.update(kwargs)


def run_load_env(project_dir, pioenv="esp32s2mini", options=None):
    fake_env = FakePioEnv(project_dir, pioenv=pioenv, options=options)
    spec = importlib.util.spec_from_file_location("load_env_under_test", SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    mod.Import = lambda name: setattr(mod, name, fake_env)
    # Prevent module-level helpers from failing if executed cleanly
    spec.loader.exec_module(mod)
    header_path = os.path.join(project_dir, "src", "config_env.h")
    header = ""
    if os.path.isfile(header_path):
        with open(header_path) as f:
            header = f.read()
    return mod, fake_env, header


class LoadEnvTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.project_dir = self.td.name
        os.makedirs(os.path.join(self.project_dir, "src"), exist_ok=True)

    def tearDown(self):
        self.td.cleanup()

    def write_env(self, content):
        with open(os.path.join(self.project_dir, ".env"), "w") as f:
            f.write(content)

    def test_missing_env_writes_error_header(self):
        _, _, header = run_load_env(self.project_dir)
        self.assertIn('#error ".env not found', header)

    def test_parses_quoted_and_numeric_values(self):
        self.write_env(
            "\n".join([
                "# comment",
                "",
                'AP_SSID="My=Net"',
                "LED_PIN=2",
                "HEX_VAL=0x1A",
                "NEG_VAL=-5",
                "QUOTED_NUM=\"42\"",
                "BARE_STR=usbip-server",
            ])
        )
        _, _, header = run_load_env(self.project_dir)
        self.assertIn('#define AP_SSID                      "My=Net"', header)
        self.assertIn("#define LED_PIN                      2", header)
        self.assertIn("#define HEX_VAL                      0x1A", header)
        self.assertIn("#define NEG_VAL                      -5", header)
        self.assertIn('#define QUOTED_NUM                   "42"', header)
        self.assertIn('#define BARE_STR                     "usbip-server"', header)

    def test_custom_led_pin_overrides_env(self):
        self.write_env("LED_PIN=2\n")
        _, _, header = run_load_env(self.project_dir, options={"custom_led_pin": "15"})
        self.assertIn("#define LED_PIN                      15", header)
        self.assertNotIn("LED_PIN                      2", header)

    def test_ota_prefers_ip_over_hostname_and_injects_auth(self):
        self.write_env(
            'OTA_HOSTNAME="my-host"\nOTA_IP="10.1.2.173"\nOTA_PASSWORD="secret"\n'
        )
        _, fake_env, _ = run_load_env(self.project_dir, pioenv="esp32s2mini_ota")
        self.assertEqual(fake_env.replaced.get("UPLOAD_PORT"), "10.1.2.173")
        self.assertEqual(fake_env.replaced.get("UPLOAD_FLAGS"), "--auth=secret")

    def test_ota_falls_back_to_hostname_when_ip_empty(self):
        self.write_env('OTA_HOSTNAME="my-host"\nOTA_IP=""\nOTA_PASSWORD="pw"\n')
        _, fake_env, _ = run_load_env(self.project_dir, pioenv="esp32s3_ota")
        self.assertEqual(fake_env.replaced.get("UPLOAD_PORT"), "my-host")
        self.assertEqual(fake_env.replaced.get("UPLOAD_FLAGS"), "--auth=pw")

    def test_non_ota_env_does_not_inject_upload_flags(self):
        self.write_env('OTA_IP="10.1.2.173"\nOTA_PASSWORD="secret"\n')
        _, fake_env, _ = run_load_env(self.project_dir, pioenv="esp32s2mini")
        self.assertEqual(fake_env.replaced, {})


if __name__ == "__main__":
    unittest.main()
