"""Hopscotch Labs as an inference provider: the entrypoint's provider wiring.
Egress injection for HOPSCOTCH_API_KEY is covered in test_egress_proxy.py."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINT = (ROOT / "scripts/entrypoint.sh").read_text()
BRIDGE = (ENTRYPOINT.split("Re-applied on every boot so HOPSCOTCH_BASE_URL", 1)[1]
          .split("<<'PYEOF'", 1)[1].split("\n", 1)[1].split("\nPYEOF", 1)[0])
SELECTION = re.search(r"^# === Hopscotch Labs:.*?^fi\n", ENTRYPOINT, re.S | re.M).group(0)
PROVIDER_CHECK = re.search(r"^has_valid_provider_config\(\) \{\n.*?^\}\n", ENTRYPOINT, re.S | re.M).group(0)
PROVIDER_VARS = ("HOPSCOTCH_API_KEY", "HOPSCOTCH_BASE_URL", "HERMES_INFERENCE_PROVIDER", "LLM_MODEL",
                 "OPENROUTER_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "ANTHROPIC_API_KEY")


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in PROVIDER_VARS}
    env.update(extra)
    return env


class ConfigBridgeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        self.config = self.home / "config.yaml"

    def tearDown(self):
        self._tmp.cleanup()

    def boot(self, **env_vars):
        env = clean_env(HERMES_HOME=str(self.home), HOPSCOTCH_API_KEY="ub_live_secret-sentinel", **env_vars)
        result = subprocess.run([sys.executable, "-c", BRIDGE], env=env, text=True, capture_output=True)
        return result

    def test_registers_provider_by_env_name_without_the_key(self):
        self.config.write_text("model: openai/gpt-5.5\nproviders:\n  other:\n    api: https://x.example/v1\n")
        result = self.boot()
        self.assertEqual(result.returncode, 0, result.stderr)
        cfg = yaml.safe_load(self.config.read_text())
        self.assertEqual(cfg["model"], "openai/gpt-5.5")
        self.assertEqual(cfg["providers"]["other"], {"api": "https://x.example/v1"})
        self.assertEqual(cfg["providers"]["hopscotch"], {
            "name": "Hopscotch Labs", "api": "https://api.hopscotchlabs.ai/v1",
            "key_env": "HOPSCOTCH_API_KEY", "transport": "openai_chat",
        })
        self.assertNotIn("secret-sentinel", self.config.read_text())
        self.assertNotIn("secret-sentinel", result.stdout + result.stderr)

    def test_base_url_override_and_stale_inline_key_removed(self):
        self.config.write_text("providers:\n  hopscotch:\n    api: https://old.example/v1\n    api_key: ub_live_old\n"
                               "    discover_models: false\n")
        self.assertEqual(self.boot(HOPSCOTCH_BASE_URL="https://staging.hopscotchlabs.ai/v1/").returncode, 0)
        entry = yaml.safe_load(self.config.read_text())["providers"]["hopscotch"]
        self.assertEqual(entry["api"], "https://staging.hopscotchlabs.ai/v1")
        self.assertNotIn("api_key", entry)
        self.assertFalse(entry["discover_models"])  # operator settings on the entry are kept

    def caching(self):
        return yaml.safe_load(self.config.read_text())["providers"]["hopscotch"].get("models")

    def test_claude_on_anthropic_route_gets_prompt_caching(self):
        self.config.write_text("model: openai/gpt-5.5\n")
        result = self.boot(LLM_MODEL="anthropic/claude-sonnet-5-5")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.caching(), {"anthropic/claude-sonnet-5-5": {"prompt_caching": True}})
        self.assertIn("prompt caching on for anthropic/claude-sonnet-5-5", result.stdout)

    def test_model_falls_back_to_config(self):
        self.config.write_text("model:\n  default: anthropic/claude-opus-5-5\n")
        self.assertEqual(self.boot().returncode, 0)
        self.assertEqual(self.caching(), {"anthropic/claude-opus-5-5": {"prompt_caching": True}})

    def test_other_models_and_resold_claude_are_left_alone(self):
        for model in ("openai-main/gpt-5.5", "eachlabs/claude-sonnet-5.5"):
            self.config.write_text("model: x\n")
            self.assertEqual(self.boot(LLM_MODEL=model).returncode, 0)
            self.assertIsNone(self.caching(), model)

    def test_operator_opt_out_and_other_model_settings_are_kept(self):
        self.config.write_text(
            "providers:\n  hopscotch:\n    models:\n"
            "      anthropic/claude-sonnet-5-5:\n        prompt_caching: false\n        context_length: 500000\n"
            "      anthropic/claude-haiku-5-5:\n        prompt_caching: true\n")
        result = self.boot(LLM_MODEL="anthropic/claude-sonnet-5-5")
        self.assertEqual(self.caching(), {
            "anthropic/claude-sonnet-5-5": {"prompt_caching": False, "context_length": 500000},
            "anthropic/claude-haiku-5-5": {"prompt_caching": True},
        })
        self.assertIn("prompt caching off", result.stdout)

    def test_unparseable_config_is_never_rewritten(self):
        self.config.write_text("model: [unclosed\n")
        self.assertNotEqual(self.boot().returncode, 0)
        self.assertEqual(self.config.read_text(), "model: [unclosed\n")


class ProviderSelectionTests(unittest.TestCase):
    def run_bash(self, script, **env_vars):
        return subprocess.run(["bash", "-c", script], env=clean_env(**env_vars), text=True, capture_output=True)

    def selected(self, **env_vars):
        result = self.run_bash(SELECTION + 'printf "%s" "${HERMES_INFERENCE_PROVIDER:-}"', **env_vars)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout, result.stderr

    def test_key_selects_hopscotch_unless_another_provider_is_pinned(self):
        self.assertEqual(self.selected(HOPSCOTCH_API_KEY="ub_live_x", LLM_MODEL="openai/gpt-5.5"),
                         ("hopscotch", ""))
        self.assertEqual(self.selected(HOPSCOTCH_API_KEY="ub_live_x", HERMES_INFERENCE_PROVIDER="openrouter")[0],
                         "openrouter")
        self.assertEqual(self.selected(OPENROUTER_API_KEY="sk-or-v1-x")[0], "")

    def test_warns_when_model_is_left_at_the_default(self):
        _, stderr = self.selected(HOPSCOTCH_API_KEY="ub_live_x")
        self.assertIn("LLM_MODEL", stderr)

    def test_key_alone_is_a_valid_provider_config(self):
        script = PROVIDER_CHECK + "has_valid_provider_config"
        self.assertEqual(self.run_bash(script, HOPSCOTCH_API_KEY="ub_live_x").returncode, 0)
        self.assertNotEqual(self.run_bash(script).returncode, 0)

    def test_key_and_base_url_reach_the_runtime_env_file(self):
        env_list = ENTRYPOINT.split("for key in \\\n", 1)[1].split("\ndo\n", 1)[0].split()
        self.assertIn("HOPSCOTCH_API_KEY", env_list)
        self.assertIn("HOPSCOTCH_BASE_URL", env_list)


if __name__ == "__main__":
    unittest.main()
