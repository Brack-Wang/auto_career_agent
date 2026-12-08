"""Public-CLI acceptance in a fresh project. All applicant/dialogue/site data is fictional.

This exercises real installation, PDF extraction and state transitions. Host browser
and scheduler receipts here are fixtures; live checks are a separate acceptance step.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from career_agent.workspace import CODE
from resume_fixture import resume_pdf


@unittest.skipUnless(shutil.which("pdftotext"), "Install Poppler to run real PDF acceptance")
class FirstUserAcceptance(unittest.TestCase):
    def test_install_resume_dialogue_monitor_and_upgrade(self):
        with tempfile.TemporaryDirectory(prefix="career-new-user-") as temp:
            project = Path(temp).resolve() / "First User Project"
            project.mkdir()
            (project / "AGENTS.md").write_text("# Existing project\nKeep this instruction.\n")
            (project / "project.txt").write_text("Existing content\n")
            private = project / ".career-private"
            env = dict(os.environ)
            env.pop("CAREER_WORKSPACE", None)

            def command(entry, *args):
                result = subprocess.run([sys.executable, str(entry), *args], cwd=project,
                                        env=env, capture_output=True, text=True, timeout=45)
                self.assertEqual(result.returncode, 0, result.stderr)
                return json.loads(result.stdout)

            def cli(*args):
                return command(project / ".career-agent/career.py", *args)

            def put(name, data):
                path = private / "intake" / name
                path.write_text(json.dumps(data))
                return str(path)

            def read(name):
                return json.loads((private / name).read_text())

            self.assertTrue(command(CODE / "career.py", "install", "--project", str(project))["installed"])
            self.assertIn("Keep this instruction", (project / "AGENTS.md").read_text())
            self.assertEqual((project / "project.txt").read_text(), "Existing content\n")
            self.assertFalse(cli("doctor")["browser"]["last_recorded_ready"])
            resume = project / "Fictional Resume.pdf"
            resume.write_bytes(resume_pdf())
            self.assertEqual(cli("import-resume", str(resume))["extraction"], "pdftotext")
            text = (private / "intake/resume-text.txt").read_text()
            self.assertIn("Python and PyTorch", text)
            self.assertIsNone(read("profile/applicant.json")["identity"]["full_name"])
            missing = cli("questions", "--stage", "discover")
            self.assertEqual({q["field"] for q in missing["required_questions"]},
                             {"search.target.role_families", "search.target.countries"})
            transcript = put("fictional-dialogue.json", {"fixture": True,
                "question": "Which roles and regions? Any dates or location preferences?",
                "synthetic_answer": "ML research internships in the US, remote preferred, June-August 2030. Confirm the fictional PDF facts and use that PDF. Test daily LinkedIn/X discovery at 09:00 UTC with a paused fixture schedule."})
            proposal = {"applicant": {"identity": {"full_name": "Example Candidate"},
                "contact": {"email": "candidate@example.invalid"},
                "education": [{"institution": "Example University", "degree": "MS Computer Science", "expected_graduation": "2030"}],
                "skills": {"programming": ["Python"], "frameworks": ["PyTorch"]},
                "availability": {"earliest_start": "2030-06-01", "latest_end": "2030-08-31"}},
                "research": {"projects": [{"name": "Text retrieval evaluation", "description": "Evaluated text retrieval models"}],
                             "research_interests": ["machine learning", "natural language processing"]},
                "search": {"target": {"countries": ["United States"], "role_families": ["ML research intern"],
                                      "locations": ["Remote"], "year": 2030}},
                "source_notes": "Fictional PDF and fictional-dialogue.json; no real applicant."}
            confirmation = put("confirmation.json", {"user_confirmation": "Synthetic user confirms the fictional facts and preferences in fictional-dialogue.json.",
                                                      "conversation_ref": transcript})
            draft = cli("profile", "propose", "--file", put("proposal.json", proposal))
            cli("profile", "confirm", "--draft-sha256", draft["draft_sha256"], "--evidence", confirmation, "--activate-resume")
            self.assertEqual((private / "resume/CV.pdf").read_bytes(), resume.read_bytes())
            self.assertEqual(cli("questions", "--stage", "apply")["required_questions"], [])
            self.assertEqual(cli("questions", "--stage", "discover")["optional_questions"], [])
            self.assertIsNone(read("profile/applicant.json")["work_authorization"]["citizenship"])
            self.assertEqual(read("permissions.json")["mode"], "paused")
            update = cli("profile", "propose", "--file", put("skills-update.json", {"applicant": {"skills": {"methods": ["retrieval"]}}}))
            cli("profile", "confirm", "--draft-sha256", update["draft_sha256"], "--evidence", confirmation)
            self.assertEqual(read("profile/applicant.json")["skills"]["programming"], ["Python"])
            cli("authorize", "--file", put("authorization.json", {"mode": "discover", "scope": "Synthetic acceptance only",
                "user_instruction": "Synthetic discovery request in fictional-dialogue.json", "conversation_ref": transcript}))
            observed = datetime.now(timezone.utc).isoformat()
            browser = {"browser": "chrome", "connection": "connected", "profile_label": "Fictional profile",
                       "sites": {"linkedin": "signed_in", "x": "sign_in_required"}, "observed_at": observed,
                       "tool_receipt_ref": "synthetic-browser-result; no live access"}
            self.assertEqual(cli("browser", "record-check", "--file", put("browser.json", browser))["channels_needing_setup"], ["x"])
            cli("monitor", "configure", "--file", put("monitor.json", {"enabled": True, "timezone": "Etc/UTC", "daily_time": "09:00",
                "user_instruction": "Synthetic daily discovery request in fictional-dialogue.json", "conversation_ref": transcript}))
            prompt = cli("monitor", "scheduler-prompt")
            self.assertFalse(prompt["schedule_created"])
            prompt_text = (private / prompt["prompt_file"]).read_text()
            # Host schedulers trim surrounding whitespace before persistence.
            self.assertEqual(prompt_text, prompt_text.strip())
            self.assertIn("signed-in Chrome profile", prompt_text)
            run_line = next(line for line in prompt_text.splitlines() if line.startswith("Run ") and " monitor start " in line)
            self.assertEqual(shlex.split(run_line[4:].rstrip("."))[0], sys.executable)
            self.assertIn("visible search terms", prompt_text)
            receipt = {"provider": "fixture-only", "id": "fictional-schedule", "status": "PAUSED", "timezone": "Etc/UTC", "daily_time": "09:00",
                       "prompt_sha256": prompt["prompt_sha256"], "tool_receipt_ref": "synthetic-test-receipt; no scheduler API called"}
            self.assertFalse(cli("monitor", "bind-scheduler", "--file", put("receipt.json", receipt))["schedule_created_by_this_command"])
            run = cli("monitor", "start", "--run-id", "acceptance-first")
            brief = read(run["brief_file"])
            self.assertTrue(brief["browser_preflight_required"])
            coverage = [{"channel": channel, "outcome": "blocked" if channel == "x_posts" else "ok", "observed_at": observed,
                         "checkpoint": None, "detail": "Fictional channel inspection; no live browser access"} for channel in brief["search_windows"]]
            role = {"company": "Example Employer", "title": "ML Research Intern", "req_id": "FIXTURE-1",
                    "url": "https://careers.example.invalid/jobs/1", "source_urls": ["https://careers.example.invalid/jobs/1"],
                    "observed_at": observed, "location": "United States, remote", "season_type": "Summer 2030", "status": "open",
                    "responsibilities": ["Evaluate retrieval methods"], "requirements": ["Python"], "fit": "high",
                    "eligibility": "unresolved", "match_reason": "Uses the confirmed Python skill; work eligibility needs clarification.",
                    "profile_refs": ["applicant.json#/skills/programming/0"], "gaps": ["Work eligibility is unprovided"]}
            packet = put("packet.json", {"profile_basis_sha256": brief["profile_basis_sha256"], "roles": [role], "coverage": coverage})
            report = cli("monitor", "finish", "--run-id", run["run_id"], "--token", run["token"], "--file", packet)
            self.assertEqual(report["counts"]["new"], 1)
            self.assertEqual(report["counts"]["incomplete_channels"], 1)
            self.assertIsNone(read("job_list/monitoring/index.json")["channels"]["x_posts"].get("last_success_at"))
            saved = (private / "profile/applicant.json").read_bytes()
            command(CODE / "career.py", "install", "--project", str(project))
            self.assertEqual((private / "profile/applicant.json").read_bytes(), saved)
            self.assertEqual(cli("monitor", "status")["scheduler"]["status"], "PAUSED")
            self.assertFalse(read("permissions.json")["submit"])
            subprocess.run(["git", "init", "-q", str(project)], check=True, capture_output=True)
            ignored = subprocess.run(["git", "check-ignore", ".career-private/profile/applicant.json"], cwd=project, capture_output=True)
            self.assertEqual(ignored.returncode, 0)
