"""Shared sandbox session for tests that drive session.py."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "lumos" / "scripts"
FIXTURES = ROOT / "fixtures" / "retry-policy"


def run(script, *args, cwd=ROOT):
    return subprocess.run([sys.executable, str(script), *args], cwd=cwd, capture_output=True, text=True)


class SandboxSession(unittest.TestCase):
    """Start each test with a new sandbox session in an isolated library."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        home = Path(self.tmp.name).resolve()
        env = patch.dict(os.environ, HOME=str(home), LUMOS_HOME=str(home / ".lumos"), LUMOS_USAGE="")
        env.start()
        self.addCleanup(env.stop)
        self.repo = home / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        out = run(SCRIPTS / "session.py", "init", "--question", "Does sample-service retry?",
                  "--env", "sandbox", "--fixtures", str(FIXTURES), "--root", str(self.repo))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.session = Path(out.stdout.strip())

    def write(self, name, data):
        path = self.session / "work" / name
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path
