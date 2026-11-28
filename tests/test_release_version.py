import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from scripts.agent_server.main import app
from scripts.agent_server.version import VERSION


ROOT = Path(__file__).resolve().parents[1]


class ReleaseVersionTests(unittest.TestCase):
    def test_runtime_liveness_and_discovery_report_canonical_version(self):
        with TestClient(app) as client:
            response = client.get("/livez")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"status": "ok", "version": VERSION})
            card = client.get("/.well-known/agent-card.json")
            self.assertEqual(card.status_code, 200)
            self.assertEqual(card.json()["version"], VERSION)
            self.assertEqual(client.get("/health").status_code, 401)

    def test_release_validation_rejects_mismatched_tag(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/validate_release.py"), "--tag", "v999.0.0"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f"release tag must be v{VERSION}", result.stderr)

    def test_release_validation_checks_chart_versions(self):
        validate = [sys.executable, str(ROOT / "scripts/validate_release.py")]
        self.assertEqual(subprocess.run(validate, capture_output=True, text=True).returncode, 0)
        chart = (ROOT / "deploy/helm/hermes-agent/Chart.yaml").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            for key in ("version", "appVersion"):
                with self.subTest(key=key):
                    bad = Path(tmp) / "Chart.yaml"
                    bad.write_text(re.sub(rf"^{key}:.*$", f'{key}: "999.0.0"', chart, flags=re.MULTILINE))
                    result = subprocess.run([*validate, "--chart", str(bad)], capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(f"Chart.yaml {key} must be {VERSION}", result.stderr)


if __name__ == "__main__":
    unittest.main()
