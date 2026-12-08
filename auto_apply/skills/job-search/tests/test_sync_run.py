"""Self-contained coordination tests. No candidate files or network access."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "sync_run.py"
spec = importlib.util.spec_from_file_location("sync_run", SCRIPT)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class CoordinationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "state"
        self.token = self.cli("init-run", "--owner", "coordinator")["token"]

    def cli(self, command, *extras, ok=True):
        cmd = [sys.executable, str(SCRIPT), command, "--state-dir", str(self.root)]
        if command != "inspect":
            cmd += ["--run-id", "run1"]
        if command in {"merge", "complete", "release"}:
            cmd += ["--token", self.token]
        result = subprocess.run(cmd + list(extras), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0 if ok else 2, result.stdout + result.stderr)
        return json.loads(result.stdout if ok else result.stderr)

    def observation(self, req="R1", **overrides):
        official = "https://careers.example.test/jobs/" + req
        value = {"observation_id": "obs1", "employer": "Example", "title": "Research Intern",
                 "official_req_id": req, "official_url": official, "evidence": "Observed research duties and date wording.",
                 "sources": [{"url": official, "kind": "official_job"}]}
        value.update(overrides)
        return value

    def shard(self, observations=None, agent="jobs", shard_id="s1"):
        return {"schema_version": 1, "run_id": "run1", "agent_id": agent, "shard_id": shard_id,
                "observations": observations if observations is not None else [self.observation()]}

    def merge(self, shard, ok=True):
        path = Path(self.temp.name) / "incoming.json"
        path.write_text(json.dumps(shard), encoding="utf-8")
        return self.cli("merge", "--shard", str(path), "--agent-id", shard["agent_id"], ok=ok)

    def output(self):
        return self.root / "runs" / "run1" / "merged.json"

    def test_atomic_concurrent_init(self):
        other = Path(self.temp.name) / "concurrent"
        commands = [[sys.executable, str(SCRIPT), "init-run", "--state-dir", str(other),
                     "--run-id", "parallel" + str(i), "--owner", "coordinator"] for i in range(6)]
        processes = [subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for cmd in commands]
        results = [(p.communicate(), p.returncode) for p in processes]
        self.assertEqual(sum(code == 0 for _, code in results), 1)
        self.assertEqual(sum(code == 2 for _, code in results), 5)

    def test_repeat_merge_is_byte_identical(self):
        self.merge(self.shard())
        before = self.output().read_bytes()
        result = self.merge(self.shard())
        self.assertTrue(result["idempotent"])
        self.assertEqual(before, self.output().read_bytes())

    def test_same_title_different_req_remain_separate(self):
        self.merge(self.shard([self.observation("R1"), self.observation("R2", observation_id="obs2")]))
        self.assertEqual(len(json.loads(self.output().read_text())["records"]), 2)

    def test_many_posts_same_req_one_role_and_provenance(self):
        for index in range(3):
            item = self.observation()
            item["post_url"] = f"https://www.linkedin.com/posts/post{index}"
            item["sources"].append({"url": item["post_url"], "kind": "linkedin_post"})
            self.merge(self.shard([item], agent="agent" + str(index)))
        merged = json.loads(self.output().read_text())
        self.assertEqual(len(merged["records"]), 1)
        self.assertEqual(len(merged["records"][0]["observations"]), 3)
        self.assertEqual(len(merged["records"][0]["sources"]), 6)

    def test_forbidden_upgrade_and_missing_identity_change_nothing(self):
        for field in ("status", "verified", "active", "application_status"):
            before = sync.snapshot(self.root)
            self.merge(self.shard([self.observation(**{field: "submitted"})]), ok=False)
            self.assertEqual(sync.snapshot(self.root), before)
        item = self.observation()
        del item["official_url"]
        self.merge(self.shard([item]), ok=False)
        del item["official_req_id"]
        self.merge(self.shard([item]), ok=False)

    def test_missing_req_uses_url_and_posts_stay_leads(self):
        item = self.observation()
        del item["official_req_id"]
        self.merge(self.shard([item]))
        post = {"observation_id": "post1", "employer": "Example", "post_url": "https://www.linkedin.com/posts/one",
                "evidence": "Recruiting post; season not checked.", "sources": [{"url": "https://www.linkedin.com/posts/one", "kind": "linkedin_post"}]}
        self.merge(self.shard([post], agent="feed"))
        merged = json.loads(self.output().read_text())
        self.assertEqual({r["identity"]["kind"] for r in merged["records"]}, {"official_url", "linkedin_lead"})
        self.assertTrue(all(r["discovery_only"] for r in merged["records"]))

    def test_immutable_shard_and_wrong_agent_are_rejected(self):
        self.merge(self.shard())
        before = sync.snapshot(self.root)
        self.merge(self.shard([self.observation(title="Unknown")]), ok=False)
        self.assertEqual(sync.snapshot(self.root), before)
        incoming = Path(self.temp.name) / "incoming.json"
        incoming.write_text(json.dumps(self.shard(agent="different")))
        self.cli("merge", "--shard", str(incoming), "--agent-id", "jobs", ok=False)
        self.assertEqual(sync.snapshot(self.root), before)

    def test_conflict_retains_both_facts(self):
        self.merge(self.shard())
        self.merge(self.shard([self.observation(title="Unknown")], agent="feed"))
        merged = json.loads(self.output().read_text())
        self.assertEqual(len(merged["records"]), 1)
        self.assertEqual({i["title"] for i in merged["records"][0]["observations"]}, {"Research Intern", "Unknown"})
        self.assertEqual(merged["conflicts"][0]["kind"], "field_disagreement")

    def test_crash_pending_archive_requires_explicit_resume(self):
        self.merge(self.shard())
        pending = self.shard([self.observation("R2")], agent="feed")
        archive = self.root / "runs" / "run1" / "shards" / (sync.digest(["feed", "s1"]) + ".json")
        archive.write_bytes(sync.canonical(pending))  # Crash between archive and merged-state writes.
        self.merge(self.shard(agent="third"), ok=False)
        inspected = self.cli("inspect")
        self.assertEqual(len(inspected["runs"][0]["pending_shards"]), 1)
        before = sync.snapshot(self.root)
        self.cli("resume", "--owner", "new", "--inspected-digest", inspected["inspected_digest"], ok=False)
        self.assertEqual(sync.snapshot(self.root), before)
        result = self.cli("resume", "--owner", "new", "--inspected-digest", inspected["inspected_digest"], "--acknowledge-stopped")
        self.assertEqual(result["recovered_shards"], 1)
        self.token = result["token"]
        self.assertEqual(len(json.loads(self.output().read_text())["records"]), 2)
        self.cli("complete")
        self.assertFalse((self.root / ".run-lock").exists())
        self.assertTrue(archive.exists())

    def test_stale_inspection_does_not_take_lock(self):
        inspected = self.cli("inspect")
        self.merge(self.shard())
        before = sync.snapshot(self.root)
        self.cli("resume", "--owner", "new", "--inspected-digest", inspected["inspected_digest"], "--acknowledge-stopped", ok=False)
        self.assertEqual(sync.snapshot(self.root), before)

    def test_corrupt_input_does_not_modify_state(self):
        path = Path(self.temp.name) / "broken.json"
        path.write_text("{bad")
        before = sync.snapshot(self.root)
        self.cli("merge", "--shard", str(path), "--agent-id", "jobs", ok=False)
        self.assertEqual(sync.snapshot(self.root), before)

    def test_release_preserves_evidence_and_is_not_completion(self):
        self.merge(self.shard())
        result = self.cli("release")
        self.assertEqual(result["status"], "released")
        self.assertTrue(self.output().exists())
        self.assertFalse((self.root / ".run-lock").exists())

    def test_registered_agents_are_enforced(self):
        self.cli("release")
        self.root = Path(self.temp.name) / "registered"
        self.token = self.cli("init-run", "--owner", "coordinator", "--allowed-agent", "jobs")["token"]
        before = sync.snapshot(self.root)
        self.merge(self.shard(agent="unassigned"), ok=False)
        self.assertEqual(sync.snapshot(self.root), before)
        self.merge(self.shard())

    def test_path_traversal_and_symlinks_cannot_write_outside(self):
        before = sync.snapshot(self.root)
        self.merge(self.shard(agent="../outside"), ok=False)
        self.assertEqual(sync.snapshot(self.root), before)
        outside = Path(self.temp.name) / "outside.txt"
        outside.write_text("preserve")
        guard = self.root / ".guard.lock"
        guard.unlink()
        guard.symlink_to(outside)
        self.merge(self.shard(), ok=False)
        self.assertEqual(outside.read_text(), "preserve")
        guard.unlink()
        shards = self.root / "runs" / "run1" / "shards"
        shards.rmdir()
        outside_dir = Path(self.temp.name) / "outside-dir"
        outside_dir.mkdir()
        shards.symlink_to(outside_dir, target_is_directory=True)
        self.merge(self.shard(), ok=False)
        self.assertEqual(list(outside_dir.iterdir()), [])

    def test_existing_run_is_never_overwritten(self):
        self.merge(self.shard())
        self.cli("complete")
        before = sync.snapshot(self.root)
        self.cli("init-run", "--owner", "new", ok=False)
        self.assertEqual(sync.snapshot(self.root), before)

    def test_inspect_is_read_only(self):
        before = sync.snapshot(self.root)
        self.cli("inspect")
        self.assertEqual(sync.snapshot(self.root), before)


if __name__ == "__main__":
    unittest.main()
