import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from shared.workflow import run


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.fixture = tempfile.TemporaryDirectory(prefix="fixture-", dir=ROOT / "tests")
        self.addCleanup(self.fixture.cleanup)
        self.project = Path(self.fixture.name)
        self.identity = dict(run_id="run-1", target="counter", revision="tree-1", source_owner="builder")
        run(self.project, "init", self.identity)

    def snapshot(self):
        return run(self.project, "status")

    def event(self, kind, **fields):
        data = dict(kind=kind, expected_sequence=self.snapshot()["sequence"], **fields)
        return run(self.project, "apply", data)["result"]

    def grant(self, **fields):
        data = dict(target="counter", revision="tree-1", source="owner",
                    decision="Read the counter and check the fixture.", tasks=["check"],
                    roots=["src"], actions=["read", "test"], instruction="rules-v1")
        return self.event("grant", **{**data, **fields})

    def assign(self, name="check", **fields):
        owner = fields.get("owner", "tester")
        snap = self.snapshot()
        digest = snap["privacy"]["policy_digest"]
        if snap["privacy"]["workers"].get(owner, {}).get("policy_digest") != digest:
            self.event("privacy-init", owner=owner, policy_digest=digest)
        data = dict(generation=self.snapshot()["approval"]["generation"], id=name, owner="tester",
                    roots=["src"], actions=["read", "test"])
        return self.event("task", **{**data, **fields})

    def admission(self, **fields):
        request = dict(run_id="run-1", target="counter", revision="tree-1", instruction="rules-v1",
                       generation=1, task="check", owner="tester", action="test",
                       path="src/counter.py", controls=True, contained=True)
        return run(self.project, "admit", {**request, **fields})["decision"]

    def criterion(self, key="count", paths=None):
        self.event("criterion", revision=self.snapshot()["revision"], id=key, method="executed",
                   owner="tester", expectation="The result includes empty input.", paths=paths or ["src"])

    def check(self, key, **fields):
        data = dict(revision=self.snapshot()["revision"], id=key, criterion="count",
                    source="executed", outcome="passed", observer="reviewer",
                    procedure="Call count with an empty input.", observation="Returned zero.", limits=[])
        return self.event("check", **{**data, **fields})

    def signoff(self, **fields):
        data = dict(revision=self.snapshot()["revision"], reviewer="reviewer",
                    reviewed=list(self.snapshot()["requirements"]), statement="Checked the listed criteria.")
        return self.event("signoff", **{**data, **fields})

    def test_covered_actions_repeat_without_changing_owner_consent(self):
        self.grant()
        self.assign()
        before = self.snapshot()
        self.assertEqual(["allowed", "allowed"], [self.admission(), self.admission()])
        self.assertEqual(before, self.snapshot())

    def test_uncovered_actions_and_stale_or_incomplete_receipts_hold(self):
        self.assertEqual("held", self.admission())
        self.grant(exclude=["src/private"], conditions=["fixture isolated"])
        self.assign()
        self.assertEqual("allowed", self.admission(satisfied=["fixture isolated"]))
        for change in ({"generation": 0}, {"instruction": "old"}, {"owner": "other"},
                       {"path": "src"}, {"path": "src/private/file"}, {"path": "src/../outside"},
                       {"path": "src2/file"}, {"action": "publish"}, {"controls": False},
                       {"contained": False}, {"satisfied": []}, {"run_id": "run-2"},
                       {"target": "other"}, {"revision": "tree-2"}, {"unattended": True}):
            with self.subTest(change=change):
                self.assertEqual("held", self.admission(**{"satisfied": ["fixture isolated"], **change}))

    def test_paused_task_blocks_only_its_dependency(self):
        self.grant(tasks=["design", "edit", "check"], actions=["read","write","test"])
        self.assign("design", actions=["read"])
        self.assign("edit", actions=["write"], depends=["design"])
        self.assign(roots=["src/tests"], owner="tester")
        self.event("pause", generation=1, task="design", source="owner", decision="Pause design.")
        self.assertEqual("held", self.admission(task="design", action="read", generation=2))
        self.assertEqual("held", self.admission(task="edit", action="write", generation=2))
        self.assertEqual("allowed", self.admission(path="src/tests/test_count.py", generation=2))
        self.event("resume", generation=2, task="design", source="owner", decision="Resume design.")
        self.assertEqual("held", self.admission(generation=2))
        self.event("finish", generation=3, revision="tree-1", task="design", owner="tester")
        self.assertEqual("allowed", self.admission(task="edit", action="write", generation=3))
        self.assertIn("design", run(self.project, "morning")["completed_tasks"])

    def test_single_owner_and_transactional_rollback(self):
        self.grant(tasks=["first", "second"], actions=["write"])
        self.assign("first", actions=["write"])
        digest = self.snapshot()["privacy"]["policy_digest"]
        self.event("privacy-init", owner="another", policy_digest=digest)
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.event("task", generation=1, id="second", roots=["src/sub"], actions=["write"], owner="another")
        self.assertEqual(before, self.snapshot())

    def test_unattended_and_sensitive_work(self):
        self.grant(actions=["read", "delete"], sensitive=["delete"], unattended=True,
                   until="2099-01-01T00:00:00Z")
        self.assign(actions=["read", "delete"])
        self.assertEqual("allowed", self.admission(action="read", unattended=True))
        self.assertEqual("held", self.admission(action="delete", unattended=True, supervised=True))
        self.assertEqual("held", self.admission(action="delete"))
        self.assertEqual("allowed", self.admission(action="delete", supervised=True))
        self.event("revoke", generation=1, source="owner", decision="Stop work.")
        self.assertEqual("held", self.admission(action="read", generation=2))
        with self.assertRaises(ValueError):
            self.event("resume", generation=2, source="owner", decision="Resume.")

    def test_grant_requires_direct_decision_and_valid_duration(self):
        for fields in ({"source":"reviewer"}, {"decision":""}, {"unattended":True},
                       {"until":"2000-01-01T00:00:00Z"}, {"actions":["delete"]}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.grant(**fields)
        self.assertIsNone(self.snapshot()["approval"])

    def test_only_one_concurrent_event_commits_with_the_same_receipt(self):
        def record(index):
            try:
                run(self.project, "apply", dict(kind="criterion", expected_sequence=0, revision="tree-1",
                    id=str(index), method="static", expectation="Readable input.", owner="reviewer", paths=["src"]))
                return "recorded"
            except ValueError:
                return "stale"
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(["recorded","stale"], list(pool.map(record, range(2))))
        self.assertEqual(1, self.snapshot()["sequence"])
        self.assertEqual(1, len(self.snapshot()["requirements"]))

    def test_runtime_proof_cannot_be_replaced_with_static_or_reported_results(self):
        self.criterion()
        self.check("read", source="static")
        self.check("report", source="reported")
        with self.assertRaises(ValueError):
            self.signoff()
        with self.assertRaises(ValueError):
            self.check("bad", exit_code=9)
        self.check("run", exit_code=0)
        with self.assertRaises(ValueError):
            self.signoff(reviewer="builder")
        self.signoff()
        self.assertEqual("run", self.snapshot()["signoff"]["support"]["count"]["check"])

    def test_new_conflict_clears_verdict_and_needs_documented_resolution(self):
        self.criterion()
        self.check("run")
        self.signoff()
        self.check("other", source="reported", outcome="failed", observation="Reported a missing result.")
        self.assertIsNone(self.snapshot()["signoff"])
        with self.assertRaises(ValueError):
            self.signoff()
        self.check("repeat", resolves=["other"])
        self.signoff()

    def test_review_dedup_and_closure_bind_to_current_success_after_fix(self):
        self.criterion()
        item = dict(revision="tree-1", cause="empty-result", owner="builder",
                    expected="Zero items.", observed="Raised an error.", impact="Empty lists fail.",
                    severity="moderate", confidence="high", paths=["src/counter.py"],
                    criterion="count", source="executed", observer="reviewer")
        for label in ("first", "second"):
            self.event("finding", report=label, **item)
        self.assertEqual(1, len(self.snapshot()["findings"]))
        self.assertEqual(2, len(self.snapshot()["findings"]["empty-result"]["reports"]))
        self.check("before")
        change = dict(revision="tree-1", cause="empty-result", reviewer="reviewer", reason="Checked the example.")
        self.event("disposition", status="fixed-pending-verification", **{**change, "reviewer":"builder"})
        with self.assertRaises(ValueError):
            self.event("disposition", check="before", status="verified", **change)
        self.check("after")
        self.event("disposition", check="after", status="verified", **change)
        self.signoff()

    def test_revision_change_preserves_original_evidence_and_requires_final_check(self):
        self.criterion("count", ["src/counter.py"])
        self.criterion("report", ["docs"])
        self.check("baseline")
        self.check("guide", criterion="report")
        self.signoff()
        self.event("revision", revision="tree-1", next_revision="tree-2", source_owner="builder",
                   changed_paths=["src/counter.py"], complete_changes=True)
        self.assertIsNone(self.snapshot()["signoff"])
        with self.assertRaises(ValueError):
            self.signoff()
        with self.assertRaises(ValueError):
            self.check("stale", revision="tree-1")
        self.check("rerun")
        self.signoff()
        support = self.snapshot()["signoff"]["support"]
        self.assertEqual("tree-1", support["report"]["observed_revision"])
        self.assertEqual("tree-2", support["count"]["observed_revision"])

    def test_handoff_preserves_exact_source_and_approval(self):
        self.grant()
        self.assign()
        handoff = run(self.project, "handoff", {"skill":"code-design", "next_owner":"implementer"})
        self.assertEqual("tree-1", handoff["revision"])
        self.assertEqual(self.snapshot()["approval"], handoff["approval"])
        self.assertEqual(["code-privacy", "code-bounds", "plain-english"], handoff["foundations"])
        self.assertIn("check", handoff["tasks"])
        with self.assertRaises(ValueError):
            run(self.project, "handoff", {"skill":"invented", "next_owner":"implementer"})

    def test_cli_reads_a_fresh_fixture_and_returns_explicit_hold(self):
        script = str(ROOT / "shared" / "workflow.py")
        args = [sys.executable, "-IB", script]
        status = subprocess.run(args + ["status"], cwd=self.project, capture_output=True, text=True)
        self.assertEqual(0, status.returncode, status.stderr)
        self.assertEqual("run-1", json.loads(status.stdout)["run_id"])
        held = subprocess.run(args + ["admit"], cwd=self.project, input="{}", capture_output=True, text=True)
        self.assertEqual(3, held.returncode, held.stderr)
        self.assertEqual("held", json.loads(held.stdout)["decision"])

    def test_uninitialized_status_has_no_side_effects_and_foreign_files_survive(self):
        another = self.project / "nested"
        another.mkdir()
        with self.assertRaises(ValueError):
            run(another, "status")
        self.assertEqual([], list(another.iterdir()))
        folder = another / ".star-code"
        folder.mkdir()
        occupied = folder / "workflow.sqlite3"
        occupied.write_bytes(b"Some existing data")
        with self.assertRaises(ValueError):
            run(another, "init", self.identity)
        self.assertEqual(b"Some existing data", occupied.read_bytes())

    def test_store_rejects_linked_records_and_auxiliary_files(self):
        folder = self.project / ".star-code"
        target = self.project / "existing.txt"
        target.write_bytes(b"Keep")
        (folder / "workflow.sqlite3-journal").symlink_to(target)
        with self.assertRaises(ValueError):
            self.snapshot()
        self.assertEqual(b"Keep", target.read_bytes())

    def test_bad_init_does_not_leave_a_directory(self):
        another = self.project / "empty"
        another.mkdir()
        with self.assertRaises(ValueError):
            run(another, "init", {})
        self.assertEqual([], list(another.iterdir()))

    def test_nonuniform_grant_and_finite_unattended_scope(self):
        self.grant(roots=["src", "docs"], actions=["read", "write"], unattended=True,
                   until="tasks-complete", rules=[
                       {"tasks":["check"], "actions":["read"], "roots":["src"]},
                       {"tasks":["check"], "actions":["write"], "roots":["docs"]}])
        self.assign(roots=["src", "docs"], actions=["read", "write"])
        self.assertEqual("allowed", self.admission(action="read", unattended=True))
        self.assertEqual("held", self.admission(action="write", unattended=True))
        self.assertEqual("allowed", self.admission(action="write", path="docs/guide.md", unattended=True))
        self.event("finish", generation=1, revision="tree-1", task="check", owner="tester")
        self.assertEqual("held", self.admission(action="read", unattended=True))

    def test_unrelated_sidecars_protected_on_init_and_update(self):
        clean = self.project / "clean"
        (clean / ".star-code").mkdir(parents=True)
        for suffix in ("-journal", "-wal", "-shm"):
            for root, command in ((clean, "init"), (self.project, "apply")):
                sidecar = root / ".star-code" / ("workflow.sqlite3" + suffix)
                sidecar.write_bytes(b"Keep these contents")
                with self.assertRaises(ValueError):
                    run(root, command, self.identity)
                self.assertEqual(b"Keep these contents", sidecar.read_bytes())
                sidecar.unlink()

    def test_linked_project_or_ancestor_cannot_redirect_initialization(self):
        actual = self.project / "actual"
        (actual / "nested").mkdir(parents=True)
        link = self.project / "alias"
        link.symlink_to(actual, target_is_directory=True)
        for root in (link, link / "nested", link / ".." / "actual"):
            with self.assertRaises(ValueError):
                run(root, "init", self.identity)
        self.assertFalse((actual / ".star-code").exists())
        self.assertFalse((actual / "nested" / ".star-code").exists())

    def test_failed_publication_retains_existing_items_and_can_retry(self):
        clean = self.project / "clean"
        clean.mkdir()
        with patch("shared.workflow.os.link", side_effect=OSError("storage unavailable")):
            with self.assertRaisesRegex(OSError, "storage unavailable"):
                run(clean, "init", self.identity)
        self.assertEqual([], list(clean.iterdir()))
        result = run(clean, "init", self.identity)
        self.assertEqual("run-1", result["run_id"])

    def test_foreign_database_is_never_updated(self):
        clean = self.project / "clean"
        directory = clean / ".star-code"
        directory.mkdir(parents=True)
        store = directory / "workflow.sqlite3"
        connection = sqlite3.connect(str(store))
        with connection:
            connection.execute("CREATE TABLE different(data TEXT)")
        connection.close()
        before = store.read_bytes()
        with self.assertRaisesRegex(ValueError, "not a Star Code"):
            run(clean, "apply", {"expected_sequence":0, "kind":"check"})
        self.assertEqual(before, store.read_bytes())

    def test_blocked_checks_do_not_report_execution(self):
        self.criterion()
        self.check("unavailable", outcome="blocked", observation="The fixture is missing.")
        row = run(self.project, "morning")["checks"][0]
        self.assertEqual("blocked", row["outcome"])
        self.assertFalse(row["execution_observed"])
        with self.assertRaises(ValueError):
            self.signoff()

    def test_documented_inputs_form_a_working_sequence(self):
        guide = (ROOT / "shared" / "protocol.md").read_text(encoding="utf-8")
        inputs = [json.loads(raw) for raw in re.findall(r"```json\n([^\n]+)\n```", guide)]
        commands = ("init", "apply", "apply", "apply", "admit", "apply", "apply")
        self.assertEqual(len(commands), len(inputs))
        project = self.project / "guide"
        project.mkdir()
        results = [run(project, command, data) for command, data in zip(commands, inputs)]
        self.assertEqual("allowed", results[4]["decision"])
        self.assertTrue(run(project, "status")["coverage"][0]["execution_observed"])

    def test_morning_summary_includes_unassigned_scope_and_a_real_stop(self):
        self.grant(tasks=["check","inspect"])
        self.assign()
        summary = run(self.project, "morning")
        self.assertIn("inspect", [item["task"] for item in summary["remaining_tasks"]])
        self.assign("inspect", actions=["read"])
        for task in ("check", "inspect"):
            self.event("finish", generation=1, revision="tree-1", task=task, owner="tester")
        summary = run(self.project, "morning")
        self.assertEqual([], summary["remaining_tasks"])
        self.assertEqual("All tasks in the grant are finished.", summary["next"])

    def test_workflow_fails_closed_on_hardlinked_symlinked_or_malformed_privacy_json(self):
        from shared import privacy

        privacy.init_local_config(self.project)
        cfg_path = self.project / ".star-code/privacy.json"
        codename = "TopSecretCodename99"
        cfg_path.write_text(json.dumps({
            "format": 1, "private_terms": [codename],
            "allowed_identities": [], "allowed_emails": [], "allowed_domains": [],
        }), encoding="utf-8")

        # 1. Hardlinked .star-code/privacy.json fails closed instead of dropping private_terms
        hardlink_copy = self.project / "shared_link.json"
        import os
        os.link(cfg_path, hardlink_copy)
        before_seq = self.snapshot()["sequence"]
        with self.assertRaisesRegex(ValueError, "ordinary unshared regular file"):
            self.event("privacy-incident", category="private_term", scope="src/a.py",
                       exposure="current", summary=f"Saw {codename}")
        self.assertEqual(self.snapshot()["sequence"], before_seq)
        hardlink_copy.unlink()

        # 2. Malformed JSON fails closed
        cfg_path.write_text("{malformed-json", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.event("privacy-incident", category="private_term", scope="src/a.py",
                       exposure="current", summary="Redacted summary")
        self.assertEqual(self.snapshot()["sequence"], before_seq)

        # 3. Symlinked .star-code/privacy.json fails closed
        cfg_path.unlink()
        outside = self.project / "other.json"
        outside.write_text('{"format": 1}\n', encoding="utf-8")
        cfg_path.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "linked path"):
            self.event("privacy-incident", category="private_term", scope="src/a.py",
                       exposure="current", summary="Redacted summary")
        self.assertEqual(self.snapshot()["sequence"], before_seq)

    def test_grant_rejects_raw_sensitive_instruction_and_incident_assessment_enforces_grant(self):
        from shared import privacy

        privacy.init_local_config(self.project)
        priv_term = "ConfidentialClientTerm"
        (self.project / ".star-code/privacy.json").write_text(json.dumps({
            "format": 1, "private_terms": [priv_term],
            "allowed_identities": [], "allowed_emails": [], "allowed_domains": [],
        }), encoding="utf-8")

        raw_token = "ghp_" + ("T" * 26)
        raw_secret_assign = "pass" + "word" + " = " + "'MyProdSecret987654!'"
        raw_phone = "+1-555" + "-234" + "-5678"
        raw_addr = "742 Evergreen " + "Terrace " + "Street"
        for bad_instr in (raw_token, raw_secret_assign, raw_phone, raw_addr, priv_term):
            with self.subTest(bad_instr=bad_instr[:12]):
                with self.assertRaisesRegex(ValueError, "redacted summaries"):
                    self.grant(instruction=f"Run with {bad_instr}")
        with self.assertRaisesRegex(ValueError, "redacted summaries"):
            self.grant(conditions=[f"Verify {raw_token}"])

        # Zero-grant incident_assessment MUST stay held even during an active privacy incident!
        digest = self.snapshot()["privacy"]["policy_digest"]
        self.event("privacy-init", owner="tester", policy_digest=digest)
        inc = self.event("privacy-incident", category="credential", scope="src/counter.py",
                         exposure="current", summary="Confirmed [REDACTED:credential:11223344].")
        self.assertEqual(
            "held",
            self.admission(action="read", generation=0, incident_assessment=True, supervised=True),
        )
        self.event("privacy-resolve", source="owner", decision="Resolved zero-grant incident.",
                   remediation="Cleaned.", incident_id=inc["incident_id"], resume=False)

        # Write/test-only grant (lacking 'read') must NOT allow incident_assessment read
        self.grant(actions=["test"], conditions=["isolated"])
        inc2 = self.event("privacy-incident", category="credential", scope="src/counter.py",
                          exposure="current", summary="Confirmed [REDACTED:credential:22334455].")
        gen2 = self.snapshot()["approval"]["generation"]
        self.assertEqual(
            "held",
            self.admission(action="read", generation=gen2, incident_assessment=True,
                           supervised=True, satisfied=["isolated"]),
        )
        self.event("privacy-resolve", source="owner", decision="Resolved second.",
                   remediation="Cleaned.", incident_id=inc2["incident_id"], resume=True)

        # Grant with 'read', conditions, and future expiry: check instruction, conditions, expiry, and revoke
        self.event("grant", target="counter", revision="tree-1", generation=self.snapshot()["approval"]["generation"],
                   source="owner", decision="Allow read with condition.", tasks=["check"],
                   roots=["src"], actions=["read", "test"], instruction="rules-v2",
                   conditions=["sandboxed"], until="2099-01-01T00:00:00Z")
        self.event("privacy-incident", category="credential", scope="src/counter.py",
                   exposure="current", summary="Confirmed [REDACTED:credential:33445566].")
        gen3 = self.snapshot()["approval"]["generation"]
        # Wrong instruction -> held
        self.assertEqual(
            "held",
            self.admission(action="read", instruction="stale-rules", generation=gen3,
                           incident_assessment=True, supervised=True, satisfied=["sandboxed"]),
        )
        # Unmet condition -> held
        self.assertEqual(
            "held",
            self.admission(action="read", instruction="rules-v2", generation=gen3,
                           incident_assessment=True, supervised=True, satisfied=[]),
        )
        # Valid supervised read-only assessment -> allowed
        self.assertEqual(
            "allowed",
            self.admission(action="read", instruction="rules-v2", generation=gen3,
                           incident_assessment=True, supervised=True, satisfied=["sandboxed"]),
        )
        # Expired grant during incident -> held
        from datetime import datetime, timezone
        with patch("shared.authority.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2100, 1, 1, tzinfo=timezone.utc)
            mock_dt.fromisoformat.side_effect = datetime.fromisoformat
            self.assertEqual(
                "held",
                self.admission(action="read", instruction="rules-v2", generation=gen3,
                               incident_assessment=True, supervised=True, satisfied=["sandboxed"]),
            )
        # Revoked grant during incident -> held
        self.event("revoke", generation=gen3, source="owner", decision="Revoke all access.")
        gen4 = self.snapshot()["approval"]["generation"]
        self.assertEqual(
            "held",
            self.admission(action="read", instruction="rules-v2", generation=gen4,
                           incident_assessment=True, supervised=True, satisfied=["sandboxed"]),
        )

load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
