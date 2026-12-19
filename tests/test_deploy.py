"""Read-only deployment file checks. Docker is never invoked."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DeployTests(unittest.TestCase):
    def test_runtime(self):
        text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^FROM python:3\.14-slim$")
        users = re.findall(r"(?m)^USER\s+(\S+)", text)
        self.assertTrue(users)
        self.assertNotIn(users[-1], ("root", "0", "root:root", "0:0"))
        self.assertIn("EXPOSE 8501", text)
        self.assertIn("--server.address=0.0.0.0", text)

    def test_environment(self):
        text = (ROOT / "Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ")
        env = "\n".join(line for line in text.splitlines() if line.startswith("ENV "))
        self.assertNotIn("API_BASE_URL", env)
        self.assertNotIn("KAKAO_MAP_JS_KEY", env)
        self.assertNotRegex(text, r"(?i)enable(?:XsrfProtection|CORS)\s*=\s*false")

    def test_context_exclusions(self):
        rules = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
        for required in (".env", ".venv", ".git", ".streamlit/secrets.toml", "tests"):
            self.assertIn(required, [line.rstrip("/") for line in rules])
        from fnmatch import fnmatch
        config = ".streamlit/config.toml"
        for rule in rules:
            if not rule or rule.startswith(("#", "!")):
                continue
            pattern = rule.rstrip("/")
            self.assertFalse(fnmatch(config, pattern) or config.startswith(pattern + "/"))

    def test_document_addresses(self):
        text = (ROOT / "docs" / "DEPLOY.md").read_text(encoding="utf-8")
        self.assertNotIn("1.201.107.224", text)
        urls = re.findall(r"http://[^\s;\x60]+", text)
        self.assertTrue(all(url in ("http://localhost:8501", "http://127.0.0.1:8501") for url in urls))
        self.assertIn("API_BASE_URL=https://<백엔드 도메인>", text)
