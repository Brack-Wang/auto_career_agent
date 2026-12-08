"""Receiving-user isolation and configurable CV policy regression checks."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apply_core.auth import choose_next_action, gmail_action_allowed
from apply_core.cv_variants import required_cv_pages
from apply_core.cv_routing import resolve_cv_route


class PortabilityTests(unittest.TestCase):
    def test_mail_access_has_no_inherited_default_account(self):
        self.assertFalse(gmail_action_allowed('search_messages', 'candidate@example.invalid'))
        result = choose_next_action({'account_email': 'candidate@example.invalid'})
        self.assertNotEqual(result['action'], 'reuse_session')
        self.assertFalse(result['executes_browser_or_mail'])

    def test_exclusions_are_owned_by_receiving_user(self):
        config = {'schema_version': 1, 'default_mode': 'original',
                  'excluded_companies': [], 'tailored_companies': []}
        self.assertFalse(resolve_cv_route('Example Manufacturing', config)['blocked_company'])
        config['excluded_companies'] = ['Example Employer']
        self.assertTrue(resolve_cv_route('Example Employer', config)['blocked_company'])

    def test_page_policy_is_configurable_and_rejects_invalid_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'auto_apply/config/cv_modes.json'
            path.parent.mkdir(parents=True)
            for count in [1, 2, 3]:
                path.write_text(json.dumps({'required_pdf_pages': count}))
                self.assertEqual(required_cv_pages(root), count)
            for count in [0, -1, True, '2', None]:
                path.write_text(json.dumps({'required_pdf_pages': count}))
                with self.assertRaises(ValueError):
                    required_cv_pages(root)


if __name__ == '__main__':
    unittest.main()
