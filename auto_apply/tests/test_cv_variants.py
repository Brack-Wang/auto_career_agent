import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apply_core.cv_variants import CHECKS, digest, prepare_variant, read, validate_review, professional_sources, required_cv_pages


def pdf_fixture(pages):
    """Valid blank PDF for page-tree tests only, not a layout-quality fixture."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               ("<< /Type /Pages /Count %d /Kids [%s] >>" %
                (pages, " ".join(f"{index+3} 0 R" for index in range(pages)))).encode()]
    objects.extend([b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << >> >>"] * pages)
    content = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(content))
        content.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    startxref = len(content)
    content.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
    content.extend(b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets))
    content.extend(f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{startxref}\n%%EOF\n".encode())
    return bytes(content)


class CVVariantsTests(unittest.TestCase):
    def test_null_page_policy_preserves_receiving_users_master_length(self):
        folder = self.workspace / "auto_apply/config"
        folder.mkdir(parents=True)
        (folder / "cv_modes.json").write_text(json.dumps({"required_pdf_pages": None}))
        for pages in (1, 3):
            (self.workspace / "resume/CV.pdf").write_bytes(pdf_fixture(pages))
            self.assertEqual(required_cv_pages(self.workspace), pages)

    def test_professional_sources_resolve_references_without_private_text(self):
        self.write("profile/research.json", {"source_registry": "sources.json", "source_ids": ["professional"]})
        self.write("profile/sources.json", {"sources": [
            {"id": "professional", "kind": "conversation", "date": "2026-10-02",
             "verbatim": "mixed private material", "facts": {"citizenship": "private"}},
            {"id": "unrelated", "kind": "private", "verbatim": "omit"}]})
        packet = professional_sources(self.workspace)
        self.assertEqual(packet["sources"], [{"id": "professional", "kind": "conversation", "date": "2026-10-02"}])
        variant = prepare_variant(self.workspace, self.job_id, self.workspace / "job_list/evidence/job.txt")
        frozen = read(variant / "evidence/facts_manifest.json")
        self.assertEqual(frozen["source_registry"], "evidence/sources.json")
        self.assertIn("evidence/sources.json", [x["path"] for x in frozen["files"]])

    def test_missing_professional_source_is_not_silently_accepted(self):
        self.write("profile/research.json", {"source_ids": ["missing"]})
        self.write("profile/sources.json", {"sources": []})
        with self.assertRaises(ValueError):
            professional_sources(self.workspace)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        for folder in ("resume", "profile", "job_list/evidence"):
            (self.workspace / folder).mkdir(parents=True)
        self.job_id = "RI-123456789abc"
        self.write("profile/applicant.json", {"identity": {"full_name": "Candidate"},
                    "experience": [{"claim": "Built a vision model"}], "private_self_identification": {"secret": "omit"},
                    "work_authorization": {"secret": "omit"}})
        self.write("profile/research.json", {"publications": [{"title": "Study", "status": "under_review"}]})
        self.write("job_list/confirmed_jobs.json", [{"id": self.job_id, "company": "Example",
                    "title": "Research Intern", "url": "https://example.invalid/job/1",
                    "evidence_files": ["job_list/evidence/job.txt"]}])
        (self.workspace / "resume/CV.tex").write_text("Original active CV")
        (self.workspace / "resume/CV.pdf").write_bytes(pdf_fixture(2))
        self.jd = self.workspace / "job_list/evidence/job.txt"
        self.jd.write_text("Specific official research internship evidence. " * 10)
        self.variant = prepare_variant(self.workspace, self.job_id, self.jd)

    def write(self, path, value):
        (self.workspace / path).write_text(json.dumps(value))

    def packet(self, pages=2):
        manifest = read(self.variant / "manifest.json")
        (self.variant / "tailored/CV.pdf").write_bytes(pdf_fixture(pages))
        hashes = {key: digest(self.variant / item["path"]) for key, item in manifest["inputs"].items()}
        hashes.update({key: digest(self.variant / path) for key, path in manifest["output_paths"].items()})
        plan = {"schema_version": 1, "job_id": self.job_id, "writer_agent_id": "writer",
                "inputs": {key + "_sha256": hashes[key] for key in ("original_tex", "original_pdf", "job", "facts_manifest")},
                "requirements": [{"id": "R1", "coverage": "direct", "evidence_refs": ["original CV"]}],
                "changes": []}
        review = {"schema_version": 1, "job_id": self.job_id,
                  "reviewer": {"agent_id": "independent-reader", "context": "fresh", "independent": True},
                  "input_hashes": hashes, "checks": {key: True for key in CHECKS},
                  "verdict": "pass", "findings": [], "requirement_coverage": {"R1": {"coverage": "direct", "assessment": "Direct CV evidence"}},
                  "reviewed_at": "2026-10-01T19:00:00+00:00"}
        self.save_packet(plan, review)
        review["input_hashes"]["tailoring"] = digest(self.variant / "tailoring.json")
        self.save_packet(plan, review)
        return plan, review

    def save_packet(self, plan, review):
        (self.variant / "tailoring.json").write_text(json.dumps(plan))
        (self.variant / "review.json").write_text(json.dumps(review))

    def test_snapshot_exact_copy_and_private_professional_scope(self):
        for suffix in ("tex", "pdf"):
            self.assertEqual(digest(self.workspace / ("resume/CV." + suffix)),
                             digest(self.variant / ("original/CV." + suffix)))
        facts = read(self.variant / "evidence/professional_facts.json")
        self.assertNotIn("work_authorization", facts["applicant"])
        self.assertNotIn("private_self_identification", facts["applicant"])
        self.assertEqual(self.variant.stat().st_mode & 0o077, 0)

    def test_distinct_preparations_never_overwrite(self):
        other = prepare_variant(self.workspace, self.job_id, self.jd)
        self.assertNotEqual(other, self.variant)

    def test_complete_no_change_review_is_valid_but_not_permission(self):
        self.packet()
        result = validate_review(self.variant)
        self.assertTrue(result["review_binding_valid"], result)
        self.assertFalse(result["submission_ready"])
        self.assertEqual(result["pdf_validation"]["actual_pages"], 2)

    def test_one_and_three_pages_rejected_despite_matching_pass_review(self):
        for pages in (1, 3):
            with self.subTest(pages=pages):
                self.packet(pages=pages)
                result = validate_review(self.variant)
                self.assertFalse(result["review_binding_valid"])
                self.assertEqual(result["pdf_validation"]["actual_pages"], pages)
                self.assertIn(f"Final CV must contain exactly 2 pages; found {pages}", result["errors"])

    def test_unreadable_pdf_rejected_even_if_review_hash_matches(self):
        plan, review = self.packet()
        pdf = self.variant / "tailored/CV.pdf"
        pdf.write_bytes(b"%PDF-invalid; declared Pages: 2")
        review["input_hashes"]["tailored_pdf"] = digest(pdf)
        self.save_packet(plan, review)
        result = validate_review(self.variant)
        self.assertFalse(result["review_binding_valid"])
        self.assertIsNone(result["pdf_validation"]["actual_pages"])

    def test_missing_page_counter_cannot_pass(self):
        self.packet()
        with patch("apply_core.cv_variants.shutil.which", return_value=None):
            result = validate_review(self.variant)
        self.assertFalse(result["review_binding_valid"])
        self.assertIn("PDF page count unavailable", result["errors"][0])

    def test_missing_review_rejected(self):
        self.assertFalse(validate_review(self.variant)["review_binding_valid"])

    def test_changed_pdf_invalidates_pass(self):
        self.packet()
        (self.variant / "tailored/CV.pdf").write_bytes(b"new version")
        self.assertFalse(validate_review(self.variant)["review_binding_valid"])

    def test_changed_master_requires_new_snapshot(self):
        self.packet()
        (self.workspace / "resume/CV.tex").write_text("new master")
        self.assertFalse(validate_review(self.variant)["review_binding_valid"])

    def test_frozen_jd_tampering_invalidates(self):
        self.packet()
        path = self.variant / "evidence/job-description.txt"
        path.chmod(0o600)
        path.write_text("different JD")
        self.assertFalse(validate_review(self.variant)["review_binding_valid"])

    def test_changed_plan_invalidates_review(self):
        plan, review = self.packet()
        plan["changes"] = [{"after": "A different claim"}]
        self.save_packet(plan, review)
        self.assertFalse(validate_review(self.variant)["review_binding_valid"])

    def test_review_must_cover_all_requirements(self):
        plan, review = self.packet()
        plan["requirements"].append({"id": "R2", "coverage": "unsupported"})
        self.save_packet(plan, review)
        review["input_hashes"]["tailoring"] = digest(self.variant / "tailoring.json")
        self.save_packet(plan, review)
        result = validate_review(self.variant)
        self.assertFalse(result["review_binding_valid"])
        self.assertIn("Review must assess every requirement ID exactly once", result["errors"])

    def test_unlinked_different_job_text_rejected(self):
        wrong_jd = self.workspace / "job_list/evidence/other-job.txt"
        wrong_jd.write_text("Different job role " * 20)
        with self.assertRaises(ValueError):
            prepare_variant(self.workspace, self.job_id, wrong_jd)

    def test_current_job_change_invalidates(self):
        self.packet()
        jobs = read(self.workspace / "job_list/confirmed_jobs.json")
        jobs[0]["title"] = "Different role"
        self.write("job_list/confirmed_jobs.json", jobs)
        self.assertFalse(validate_review(self.variant)["review_binding_valid"])

    def test_self_review_rejected(self):
        plan, review = self.packet()
        review["reviewer"]["agent_id"] = "writer"
        self.save_packet(plan, review)
        self.assertFalse(validate_review(self.variant)["review_binding_valid"])

    def test_other_job_review_rejected(self):
        plan, review = self.packet()
        review["job_id"] = "RI-deadbeef0123"
        self.save_packet(plan, review)
        self.assertFalse(validate_review(self.variant)["review_binding_valid"])

    def test_layout_or_fact_failure_cannot_pass(self):
        plan, review = self.packet()
        review["checks"]["layout"] = False
        self.save_packet(plan, review)
        self.assertFalse(validate_review(self.variant)["review_binding_valid"])

    def test_unresolved_correction_blocks_pass(self):
        plan, review = self.packet()
        review["findings"] = [{"severity": "correction", "issue": "Incorrect metric"}]
        self.save_packet(plan, review)
        self.assertFalse(validate_review(self.variant)["review_binding_valid"])

    def test_empty_requirement_assessment_blocks_pass(self):
        plan, review = self.packet()
        review["requirement_coverage"] = {"R1": {}}
        self.save_packet(plan, review)
        self.assertFalse(validate_review(self.variant)["review_binding_valid"])

    def test_profile_facts_changed_requires_new_review(self):
        self.packet()
        self.write("profile/research.json", {"publications": [{"title": "Study", "status": "published"}]})
        self.assertFalse(validate_review(self.variant)["review_binding_valid"])

    def test_external_jd_and_invalid_job_rejected(self):
        with self.assertRaises(ValueError):
            prepare_variant(self.workspace, self.job_id, self.workspace / "resume/CV.tex")
        with self.assertRaises(ValueError):
            prepare_variant(self.workspace, "../escape", self.jd)


if __name__ == "__main__":
    unittest.main()
