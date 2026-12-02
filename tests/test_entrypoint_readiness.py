"""The boot script must wait on an agent server endpoint it can actually pass."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AgentServerReadinessProbeTests(unittest.TestCase):
    def test_probe_uses_unauthenticated_livez(self):
        text = (ROOT / "scripts/entrypoint.sh").read_text()
        match = re.search(r"^_wait_for_agent_server\(\) \{\n(.*?)^\}", text, re.S | re.M)
        self.assertIsNotNone(match)
        body = "\n".join(line for line in match.group(1).splitlines() if not line.lstrip().startswith("#"))
        self.assertIn("/livez", body)
        # gen_jwt.py mints outbound tokens, which /health rejects as self-issued,
        # so a /health probe failed every attempt and delayed boot by ~30s.
        self.assertNotIn("/health", body)
        self.assertNotIn("gen_jwt.py", body)

    def test_livez_route_needs_no_auth(self):
        text = (ROOT / "scripts/agent_server/main.py").read_text()
        match = re.search(r'@app\.get\("/livez"\)\nasync def livez\(([^)]*)\)', text)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "")


if __name__ == "__main__":
    unittest.main()
