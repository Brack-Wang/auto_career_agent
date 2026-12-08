import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apply_core.inventory import build_inventory


class DomainInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for folder in ["profile", "resume", "job_list"]:
            (self.root / folder).mkdir()
        self.write("profile/applicant.json", {"candidate_id": "fixture"})
        self.write("profile/answers.json", {"answers": []})
        for name in ["review", "sources"]:
            self.write("profile/" + name + ".json", {})
        for ext in ["pdf", "tex"]:
            (self.root / ("resume/CV." + ext)).write_text("fixture")
        self.jobs = [{"id": "molecular", "company": "Lab", "req_id": "1",
                      "title": "Molecular ML", "url": "https://example.invalid/1",
                      "season_type": "summer", "local_html": "postings/1.html"},
                     {"id": "mixed", "company": "Lab", "req_id": "2",
                      "title": "Digital Science or Chemistry", "url": "https://example.invalid/2",
                      "season_type": "summer", "local_html": "postings/2.html"},
                     {"id": "generic", "company": "Lab", "req_id": "3",
                      "title": "Software Intern: CS, Mathematics or Chemistry degree",
                      "url": "https://example.invalid/3", "season_type": "summer",
                      "local_html": "postings/3.html"}]
        self.write("job_list/confirmed_jobs.json", self.jobs)
        self.write("job_list/decisions.json", {"decisions": {}})

    def write(self, path, data):
        (self.root / path).write_text(json.dumps(data))

    def reviews(self, records):
        self.write("job_list/domain_exclusions.json", {"records": records})

    def inventory(self):
        return build_inventory(self.root)

    def rows(self):
        return {row["id"]: row for row in self.inventory()["jobs"]}

    def test_explicit_domain_veto_overrides_keep_without_deleting_history(self):
        self.write("job_list/decisions.json", {"decisions": {"molecular": {"state": "keep"}}})
        self.reviews([{"job_id": "molecular", "status": "excluded"}])
        source_before = (self.root / "job_list/confirmed_jobs.json").read_bytes()
        rows = self.rows()
        self.assertEqual(rows["molecular"]["planning_status"], "excluded")
        self.assertEqual(rows["molecular"]["choice"], "keep")
        self.assertEqual(len(rows), 3)
        self.assertEqual(source_before, (self.root / "job_list/confirmed_jobs.json").read_bytes())

    def test_mixed_role_is_held_without_excluding_company_or_generic_major(self):
        self.reviews([{"job_id": "mixed", "status": "needs_team_review"}])
        rows = self.rows()
        self.assertEqual(rows["mixed"]["planning_status"], "domain_team_review_required")
        self.assertIn("candidate_domain_team_review", rows["mixed"]["conditions"])
        self.assertEqual(rows["generic"]["planning_status"], "inspect_form")
        self.assertFalse(rows["mixed"]["submission_ready"])

    def test_existing_skip_stays_a_veto_even_when_domain_not_excluded(self):
        self.write("job_list/decisions.json", {"decisions": {"generic": {"state": "skip"}}})
        self.reviews([{"job_id": "generic", "status": "not_excluded"}])
        self.assertEqual(self.rows()["generic"]["planning_status"], "excluded")

    def test_missing_review_file_does_not_infer_chemistry_from_words(self):
        self.assertEqual(self.rows()["generic"]["planning_status"], "inspect_form")

    def test_invalid_or_duplicate_review_fails_closed(self):
        for records in [[{"job_id": "mixed", "status": "typo"}],
                        [{"job_id": "mixed", "status": "excluded"},
                         {"job_id": "mixed", "status": "not_excluded"}]]:
            with self.subTest(records=records):
                self.reviews(records)
                with self.assertRaises(ValueError):
                    self.inventory()

    def test_current_domain_rules_are_in_source_hashes(self):
        self.reviews([{"job_id": "mixed", "status": "needs_team_review"}])
        before = self.inventory()["source_sha256"]["job_list/domain_exclusions.json"]
        self.reviews([{"job_id": "mixed", "status": "not_excluded"}])
        after = self.inventory()["source_sha256"]["job_list/domain_exclusions.json"]
        self.assertNotEqual(before, after)


if __name__ == "__main__":
    unittest.main()
