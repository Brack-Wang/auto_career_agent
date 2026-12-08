import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from career_agent.install import install
from career_agent.workspace import CODE, read, write
sys.path.insert(0, str(CODE / "tools"))
from privacy_check import check_bytes, scan


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name).resolve() / "existing-project"
        self.project.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.project), *args], stderr=subprocess.PIPE)

    def test_install_is_usable_idempotent_and_preserves_host(self):
        (self.project / "AGENTS.md").write_text("# Existing instructions\nKeep this text.\n")
        (self.project / ".gitignore").write_text("build/\n")
        install(self.project)
        # Redistributed installations must retain the license and policy documents.
        for name in ("LICENSE", "PRIVACY.md", "SECURITY.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "CHANGELOG.md"):
            self.assertEqual((self.project / ".career-agent" / name).read_bytes(), (CODE / name).read_bytes())
        identity = read(self.project / ".career-private/profile/applicant.json")["candidate_id"]
        write(self.project / ".career-private/permissions.json", {"mode": "paused", "history": ["preserve"]})
        install(self.project)
        self.assertEqual(identity, read(self.project / ".career-private/profile/applicant.json")["candidate_id"])
        self.assertEqual(read(self.project / ".career-private/permissions.json")["history"], ["preserve"])
        text = (self.project / "AGENTS.md").read_text()
        self.assertTrue(text.startswith("# Existing instructions\nKeep this text."))
        self.assertEqual(text.count("career-agent:begin"), 1)
        self.assertTrue((self.project / ".gitignore").read_text().startswith("build/"))
        result = subprocess.run([sys.executable, ".career-agent/career.py", "doctor"], cwd=self.project, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        for command in (["inventory"], ["tracker"], ["monitor", "status"]):
            result = subprocess.run([sys.executable, ".career-agent/career.py", *command], cwd=self.project, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.git("init", "-q")
        self.assertEqual(self.git("check-ignore", ".career-private/profile/applicant.json").decode().strip(), ".career-private/profile/applicant.json")
        self.git("add", ".")
        self.assertNotIn(b".career-private/", self.git("ls-files"))
        self.assertTrue(scan(self.project, "staged")["pass"])

    def test_upgrade_refuses_modified_installed_code(self):
        install(self.project)
        p = self.project / ".career-agent/career.py"
        p.write_text("# local changes\n")
        with self.assertRaises(ValueError):
            install(self.project)
        self.assertEqual(p.read_text(), "# local changes\n")

    def test_upgrade_refuses_modified_or_unmanaged_skill(self):
        skill = self.project / ".agents/skills/career-agent"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("Keep me")
        with self.assertRaises(ValueError):
            install(self.project)
        self.assertEqual((skill / "SKILL.md").read_text(), "Keep me")
        self.assertFalse((self.project / ".career-agent").exists())

    def test_force_added_private_files_are_blocked(self):
        install(self.project)
        self.git("init", "-q")
        self.git("add", "-f", ".career-private/profile/applicant.json")
        result = scan(self.project, "staged")
        self.assertFalse(result["pass"])
        self.assertEqual(result["findings"][0]["category"], "private_artifact")

    def test_staged_sensitive_bytes_cannot_be_hidden_by_clean_worktree(self):
        self.git("init", "-q")
        path = self.project / "notes.md"
        private_email = "example-person" + "@" + "mail.test"
        path.write_text(private_email)
        self.git("add", "notes.md")
        path.write_text("clean worktree")
        result = scan(self.project, "staged")
        self.assertFalse(result["pass"])
        self.assertNotIn(private_email, json.dumps(result))

    def test_extra_deny_terms_and_secret_patterns_are_detected(self):
        value = "Synthetic confidential marker"
        self.assertTrue(check_bytes("file.txt", value.encode(), [value]))
        self.assertTrue(check_bytes("file.txt", ("ghp_" + "a" * 36).encode()))
        self.assertFalse(check_bytes("fixture.json", b'{"email": "candidate@example.invalid"}'))


if __name__ == "__main__":
    unittest.main()
