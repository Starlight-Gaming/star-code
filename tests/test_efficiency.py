"""Synthetic offline tests for Star Code v0.4 Experimental efficiency features and /starcode-pass."""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters import antigravity, chatgpt, claude, manual, opencode
from shared import efficiency, privacy, releases, workflow


def _cli(project: Path, *args: str, stdin_text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", str(ROOT / "starcode.py"), "--project", str(project), *args],
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=30,
    )


class StarCodePassTests(unittest.TestCase):
    def test_starcode_pass_modes_are_strictly_read_only_and_bounded(self):
        with tempfile.TemporaryDirectory(prefix="star-code-pass-") as tmp:
            project = Path(tmp)
            for idx in range(75):
                sub = project / "src" / f"mod_{idx:02d}.py"
                sub.parent.mkdir(parents=True, exist_ok=True)
                sub.write_text(f"def fn_{idx}():\n    return {idx}\n", encoding="utf-8")
            (project / "pyproject.toml").write_text("[project]\nname = 'sample'\n", encoding="utf-8")

            before = sorted(p.relative_to(project).as_posix() for p in project.rglob("*"))

            quick_proc = _cli(project, "starcode-pass", "--mode", "quick", "--json")
            self.assertEqual(quick_proc.returncode, 0, msg=quick_proc.stderr)
            quick = json.loads(quick_proc.stdout)
            self.assertTrue(quick["read_only"])
            self.assertEqual(quick["writes_performed"], 0)
            self.assertEqual(quick["mode"], "quick")
            self.assertEqual(quick["inventory"]["total_files"], 76)
            self.assertEqual(quick["inventory"]["inspected_files"], efficiency.QUICK_FILE_CAP)
            self.assertTrue(any("Quick mode sampled" in lim for lim in quick["coverage_limits"]))

            comp_proc = _cli(project, "starcode-pass", "--mode", "comprehensive", "--json")
            self.assertEqual(comp_proc.returncode, 0, msg=comp_proc.stderr)
            comp = json.loads(comp_proc.stdout)
            self.assertEqual(comp["inventory"]["inspected_files"], 76)
            self.assertEqual(comp["writes_performed"], 0)

            after = sorted(p.relative_to(project).as_posix() for p in project.rglob("*"))
            self.assertEqual(before, after)

    def test_starcode_pass_uses_single_journal_supports_followup_and_respects_privacy_incident(self):
        with tempfile.TemporaryDirectory(prefix="star-code-pass-wf-") as tmp:
            project = Path(tmp)
            (project / "app.py").write_text("print('ok')\n", encoding="utf-8")

            digest = privacy.policy_digest(ROOT)
            workflow.run(project, "init", {
                "run_id": "pass-run-1",
                "target": "sample",
                "revision": "rev-1",
                "source_owner": "lead",
                "policy_digest": digest,
            })
            res = _cli(project, "workflow", "privacy-init", "--owner", "lead", "--policy-digest", digest)
            self.assertEqual(res.returncode, 0, msg=res.stderr)

            # Raw synthetic email inside finding must be rejected by the journal.
            synth_email = "synthetic.person" + "@" + "realmail.org"
            bad = _cli(
                project,
                "workflow",
                "pass-record",
                "--pass-id",
                "pass-bad",
                "--mode",
                "quick",
                "--owner",
                "lead",
                "--coverage",
                "1 of 1 files",
                "--open-finding",
                f"contact {synth_email}",
            )
            self.assertNotEqual(bad.returncode, 0)

            # Sanitized pass record succeeds in the single existing workflow journal (no extra DB).
            rec = _cli(
                project,
                "workflow",
                "pass-record",
                "--pass-id",
                "pass-1",
                "--mode",
                "quick",
                "--owner",
                "lead",
                "--coverage",
                "1 of 1 files inspected",
                "--open-finding",
                "missing-api-map",
                "--open-finding",
                "no-test-suite-detected",
                "--resolved-finding",
                "missing-code-map",
                "--roadmap-offered",
            )
            self.assertEqual(rec.returncode, 0, msg=rec.stderr)
            star_code_files = sorted(p.name for p in (project / ".star-code").iterdir())
            self.assertEqual(star_code_files, ["workflow.sqlite3"])

            # Create API_MAP.md (resolving missing-api-map) while keeping missing-code-map absent (regressed).
            (project / "API_MAP.md").write_text("# API Map\n- `app.py`\n", encoding="utf-8")
            follow_proc = _cli(project, "starcode-pass", "--mode", "followup", "--previous-pass", "pass-1", "--json")
            self.assertEqual(follow_proc.returncode, 0, msg=follow_proc.stderr)
            follow = json.loads(follow_proc.stdout)
            diff = follow["comparison"]
            self.assertEqual(diff["previous_pass_id"], "pass-1")
            self.assertIn("missing-api-map", diff["resolved"])
            self.assertIn("no-test-suite-detected", diff["unchanged"])
            self.assertIn("missing-code-map", diff["regressed"])

            # Triggering an active privacy incident must block subsequent pass-record writes.
            inc = _cli(
                project,
                "workflow",
                "privacy-incident",
                "--category",
                "credential",
                "--scope",
                ".",
                "--exposure",
                "current",
                "--summary",
                "Confirmed leak [REDACTED:credential:12345678] paused project.",
            )
            self.assertEqual(inc.returncode, 0, msg=inc.stderr)
            blocked = _cli(
                project,
                "workflow",
                "pass-record",
                "--pass-id",
                "pass-2",
                "--mode",
                "quick",
                "--owner",
                "lead",
                "--coverage",
                "blocked test",
            )
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn("privacy incident", blocked.stderr.lower())

    def test_starcode_pass_parity_across_all_five_adapters_without_twelfth_skill(self):
        ag = antigravity.render(ROOT)
        cg = chatgpt.render(ROOT)
        cl = claude.render(ROOT)
        oc = opencode.render(ROOT)
        mn = manual.render(ROOT)

        self.assertIn("`starcode-pass`", ag[".agents/plugins/star-code/skills/star-code/SKILL.md"].decode())
        self.assertIn("`Star Code starcode-pass`", cg["AGENTS.md"].decode())
        self.assertIn(".claude/commands/starcode-pass.md", cl)
        self.assertIn(".opencode/commands/starcode-pass.md", oc)
        self.assertIn("starcode-pass", mn["star-code/START.md"].decode())

        # Canonical skill count must remain strictly 11 (no twelfth skill).
        skill_dirs = sorted(p.name for p in (ROOT / "skills").iterdir() if p.is_dir())
        self.assertEqual(len(skill_dirs), 11)
        self.assertNotIn("starcode-pass", skill_dirs)


class EfficiencyCapabilitiesTests(unittest.TestCase):
    def test_context_digest_and_map_index_verify_stale_paths_and_respect_opt_out(self):
        with tempfile.TemporaryDirectory(prefix="star-code-map-idx-") as tmp:
            project = Path(tmp)
            (project / "src").mkdir()
            (project / "src" / "main.py").write_text("x = 1\n", encoding="utf-8")
            (project / "API_MAP.md").write_text(
                "# API Map\n## Core\n- Real module: `src/main.py`\n- Missing module: `src/gone.py`\n",
                encoding="utf-8",
            )

            d1 = json.loads(_cli(project, "context-digest", "--json").stdout)
            self.assertTrue(d1["maps"]["enabled"])
            self.assertTrue(d1["maps"]["api_map"]["exists"])
            self.assertFalse(d1["maps"]["code_map"]["exists"])

            idx = json.loads(_cli(project, "map-index", "--query", "module", "--json").stdout)
            self.assertEqual(idx["status"], "ok")
            self.assertEqual(idx["stale_paths"], ["src/gone.py"])
            self.assertEqual(idx["verified_path_count"], 1)

            # Opt out of maps via profile and confirm both commands honor opt-out cleanly.
            save = _cli(project, "start", "demo", "--maps", "off", "--save")
            self.assertEqual(save.returncode, 0, msg=save.stderr)
            d2 = json.loads(_cli(project, "context-digest", "--json").stdout)
            self.assertFalse(d2["maps"]["enabled"])
            self.assertNotEqual(d1["session_digest"], d2["session_digest"])
            idx_off = json.loads(_cli(project, "map-index", "--json").stdout)
            self.assertEqual(idx_off["status"], "opted-out")
            self.assertFalse(idx_off["maps_enabled"])

    def test_incremental_privacy_scan_cache_safety_invalidation_and_live_gate(self):
        with tempfile.TemporaryDirectory(prefix="star-code-inc-priv-") as tmp:
            project = Path(tmp)
            (project / "a.py").write_text("value = 1\n", encoding="utf-8")
            (project / "b.py").write_text("value = 2\n", encoding="utf-8")
            secret_term = "SYNTH_PRIVATE_TOKEN_DELTA99"

            r1 = privacy.scan_files(project, incremental=True, bundle=ROOT)
            self.assertEqual(r1["scan_mode"], "incremental")
            self.assertEqual(r1["cache"]["hits"], 0)
            self.assertEqual(r1["cache"]["misses"], 2)

            cache_file = project / ".star-code" / "privacy-cache.json"
            self.assertTrue(cache_file.is_file())
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(cache_file.stat().st_mode), 0o600)

            # Second run with no changes hits cache cleanly.
            r2 = privacy.scan_files(project, incremental=True, bundle=ROOT)
            self.assertEqual(r2["cache"]["hits"], 2)
            self.assertEqual(r2["cache"]["misses"], 0)
            self.assertFalse(r2["cache"]["invalidated"])

            # Editing a file invalidates its cache entry and catches a newly introduced synthetic token.
            synth_key = "ghp_" + "A" * 36
            (project / "b.py").write_text(f"token = '{synth_key}'\n", encoding="utf-8")
            r3 = privacy.scan_files(project, incremental=True, bundle=ROOT)
            self.assertEqual(r3["cache"]["hits"], 1)
            self.assertEqual(r3["cache"]["misses"], 1)
            self.assertTrue(r3["confirmed"])
            # Dirty file must NOT be cached, and cache must contain zero raw secret strings.
            cache_text = cache_file.read_text(encoding="utf-8")
            self.assertNotIn(synth_key, cache_text)
            self.assertNotIn("b.py", json.loads(cache_text)["entries"])

            # Changing private_terms config invalidates the entire cache and never writes the term to cache.
            (project / "b.py").write_text(f"note = '{secret_term}'\n", encoding="utf-8")
            cfg = {"private_terms": [secret_term], "allowed_emails": set(), "allowed_domains": set()}
            r4 = privacy.scan_files(project, config=cfg, incremental=True, bundle=ROOT)
            self.assertTrue(r4["cache"]["invalidated"])
            self.assertTrue(r4["confirmed"])
            self.assertNotIn(secret_term, cache_file.read_text(encoding="utf-8"))

            # Publication gate ALWAYS runs a full live scan (never trusting incremental cache).
            gate = privacy.gate_publication(project, check_git=False, extra_terms=(secret_term,))
            self.assertEqual(gate["decision"], "blocked-incident")
            self.assertTrue(gate["confirmed"])

    def test_condense_preserves_errors_exit_codes_negations_and_redacts(self):
        synth_leak = "synthetic.leak" + "@" + "realmail.org"
        lines = [f"test_case_{i} (suite.T) ... ok" for i in range(40)]
        lines.insert(15, "ERROR: do not skip verification; exit code 3")
        lines.insert(16, f"Contact {synth_leak} failed")
        lines.append("Ran 40 tests in 0.4s — FAILED (errors=1)")
        raw = "\n".join(lines) + "\n"

        out = efficiency.condense_output(raw, max_lines=20, redact=True)
        self.assertLess(out["condensed_lines"], out["original_lines"])
        self.assertIn("ERROR: do not skip verification; exit code 3", out["condensed"])
        self.assertIn("Ran 40 tests in 0.4s — FAILED (errors=1)", out["condensed"])
        self.assertNotIn(synth_leak, out["condensed"])
        self.assertIn("[REDACTED:email:", out["condensed"])

    def test_workflow_handoff_summary_and_experimental_catalog_exclusion(self):
        with tempfile.TemporaryDirectory(prefix="star-code-handoff-exp-") as tmp:
            project = Path(tmp)
            digest = privacy.policy_digest(ROOT)
            workflow.run(project, "init", {
                "run_id": "run-h1",
                "target": "demo",
                "revision": "rev-1",
                "source_owner": "lead",
                "policy_digest": digest,
            })
            _cli(project, "workflow", "privacy-init", "--owner", "lead", "--policy-digest", digest)
            _cli(project, "workflow", "privacy-init", "--owner", "worker-1", "--policy-digest", digest)
            _cli(
                project,
                "workflow",
                "grant",
                "--decision",
                "owner approved slice",
                "--instruction",
                "read-receipt-1",
                "--task",
                "t1",
                "--root",
                "src",
                "--action",
                "read",
                "--action",
                "write",
            )
            _cli(
                project,
                "workflow",
                "task",
                "--id",
                "t1",
                "--owner",
                "worker-1",
                "--root",
                "src",
                "--action",
                "read",
                "--action",
                "write",
            )
            hsum = json.loads(_cli(project, "workflow", "handoff-summary", "--task", "t1").stdout)
            self.assertEqual(hsum["owner"], "worker-1")
            self.assertTrue(hsum["worker_privacy_initialized"])
            self.assertFalse(hsum["active_privacy_incident"])

            # Verify default update/upgrade skips channel == "experimental" entries.
            catalog_path = project / "catalog.json"
            catalog_data = {
                "format": 1,
                "latest": "0.3.0",
                "releases": [
                    {
                        "version": "0.4.0-experimental.1",
                        "display_version": "v0.4-experimental",
                        "tag": "v0.4.0-experimental.1",
                        "date": "2026-12-05",
                        "channel": "experimental",
                        "url": "https://starlight-gaming.github.io/star-code/experimental/star-code-beta.zip",
                        "sha256": "a" * 64,
                        "bytes": 1000,
                        "min_python": "3.9",
                        "adapters": ["antigravity"],
                    },
                    {
                        "version": "0.3.0",
                        "display_version": "v0.3",
                        "tag": "v0.3",
                        "date": "2026-12-05",
                        "channel": "release",
                        "url": "https://starlight-gaming.github.io/star-code/star-code-beta.zip",
                        "sha256": "b" * 64,
                        "bytes": 1000,
                        "min_python": "3.9",
                        "adapters": ["antigravity"],
                    },
                ],
            }
            catalog_path.write_text(json.dumps(catalog_data), encoding="utf-8")
            data_state = releases._project_data_state(project)
            selected, ok, _ = releases._find_target_entry(
                catalog_data,
                None,
                "antigravity",
                data_state,
            )
            self.assertTrue(ok)
            self.assertEqual(selected["version"], "0.3.0")

            # Explicit opt-in still finds the experimental entry with clear disclosure notes.
            explicit, ok2, _ = releases._find_target_entry(
                catalog_data,
                "0.4.0-experimental.1",
                "antigravity",
                data_state,
            )
            self.assertTrue(ok2)
            self.assertEqual(explicit["version"], "0.4.0-experimental.1")
            self.assertIn(releases.EXPERIMENTAL_CHANNEL_NOTE, releases._known_limitations(explicit))


if __name__ == "__main__":
    unittest.main()
