import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apply_core.cv_routing import resolve_cv_route


class CVRoutingTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "schema_version": 1, "default_mode": "selective",
            "tailored_companies": ["Example Search", "Example Social", "Example Compute"],
            "excluded_companies": ["Example Manufacturing"],
            "company_aliases": {"Legacy Social": "Example Social", "Example Compute Corporation": "Example Compute",
                                "Example Manufacturing Holdings": "Example Manufacturing"},
        }

    def test_selective_routes_both_branches(self):
        self.assertEqual(resolve_cv_route("Example Search", self.config)["effective_cv_mode"], "tailored")
        self.assertEqual(resolve_cv_route("Example Startup", self.config)["cv_agents"], [])

    def test_original_override_skips_agents_for_major_company(self):
        route = resolve_cv_route("Example Search", self.config, "original")
        self.assertEqual(route["effective_cv_mode"], "original")
        self.assertFalse(route["independent_cv_review_required"])
        self.assertEqual(route["cv_agents"], [])

    def test_tailored_override_requires_distinct_roles(self):
        route = resolve_cv_route("Example Startup", self.config, "tailored")
        self.assertEqual(len(set(route["cv_agents"])), 2)
        self.assertTrue(route["independent_cv_review_required"])

    def test_mode_never_overrides_company_exclusion(self):
        self.config["excluded_companies"].append("Example Compute")
        for company in ["Example Compute", " eXaMpLe CoMpUtE Corporation ", "Example Manufacturing"]:
            for mode in ["original", "tailored", "selective"]:
                route = resolve_cv_route(company, self.config, mode)
                self.assertTrue(route["blocked_company"])
                self.assertIsNone(route["effective_cv_mode"])
                self.assertEqual(route["cv_agents"], [])

    def test_restored_example_compute_follows_current_selective_configuration(self):
        for company in ["Example Compute", " eXaMpLe CoMpUtE Corporation "]:
            with self.subTest(company=company):
                route = resolve_cv_route(company, self.config)
                self.assertFalse(route["blocked_company"])
                self.assertEqual(route["effective_cv_mode"], "tailored")
                self.assertEqual(route["cv_agents"], ["tailor-research-cv", "audit-research-cv"])
                self.assertFalse(route["submission_ready"])
        self.config["tailored_companies"].remove("Example Compute")
        self.assertEqual(resolve_cv_route("Example Compute", self.config)["effective_cv_mode"], "original")

    def test_restored_example_compute_respects_explicit_original_override(self):
        route = resolve_cv_route("Example Compute Corporation", self.config, "original")
        self.assertFalse(route["blocked_company"])
        self.assertEqual(route["effective_cv_mode"], "original")
        self.assertEqual(route["cv_agents"], [])
        self.assertFalse(route["independent_cv_review_required"])
        self.assertFalse(route["submission_ready"])

    def test_no_inherited_company_exclusion_when_configuration_is_empty(self):
        self.config["excluded_companies"] = []
        for company in ["Example Manufacturing", " EXAMPLE MANUFACTURING HOLDINGS "]:
            for mode in ["original", "tailored", "selective"]:
                route = resolve_cv_route(company, self.config, mode)
                self.assertFalse(route["blocked_company"])
                self.assertIsNotNone(route["effective_cv_mode"])
                self.assertFalse(route["submission_ready"])

    def test_normalization_and_no_false_substring_match(self):
        self.assertEqual(resolve_cv_route(" LEGACY SOCIAL ", self.config)["effective_cv_mode"], "tailored")
        self.assertEqual(resolve_cv_route("Example Sociality", self.config)["effective_cv_mode"], "original")

    def test_route_is_not_application_approval(self):
        for mode in ["original", "tailored", "selective"]:
            self.assertFalse(resolve_cv_route("Example Search", self.config, mode)["submission_ready"])

    def test_invalid_input_fails(self):
        for company, mode in [("", None), ("Example Search", "auto"), (None, "original")]:
            with self.assertRaises(ValueError):
                resolve_cv_route(company, self.config, mode)
