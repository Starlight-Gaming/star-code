"""Synthetic offline tests for Star Code v0.4 Experimental efficiency features and /starcode-pass."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters import antigravity, chatgpt, claude, manual, opencode
from shared import efficiency, privacy, releases, workflow


def _cli(project: Path, *args: str, stdin_text: str | None = None, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", str(ROOT / "starcode.py"), "--project", str(project), *args],
        input=stdin_text,
        env=env,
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

    def test_followup_walks_all_files_verifies_custom_findings_tracks_metric_regressions_and_prints_cli(self):
        with tempfile.TemporaryDirectory(prefix="star-code-pass-followup-") as tmp:
            project = Path(tmp)
            for idx in range(68):
                mod = project / "a_pkg" / f"mod_{idx:02d}.py"
                mod.parent.mkdir(parents=True, exist_ok=True)
                mod.write_text(f"x_{idx} = {idx}\n", encoding="utf-8")
            # Place test file lexically after 68 files so quick mode misses it while followup must find it.
            late_test = project / "z_dir" / "test_app.py"
            late_test.parent.mkdir(parents=True, exist_ok=True)
            late_test.write_text("def test_ok():\n    assert True\n", encoding="utf-8")
            (project / "CODE_MAP.md").write_text("# Code Map\n- `a_pkg/mod_00.py`\n", encoding="utf-8")
            (project / "API_MAP.md").write_text(
                "# API Map\n- `a_pkg/gone_1.py`\n- `a_pkg/gone_2.py`\n",
                encoding="utf-8",
            )

            digest = privacy.policy_digest(ROOT)
            workflow.run(project, "init", {
                "run_id": "pass-run-f2",
                "target": "sample",
                "revision": "rev-1",
                "source_owner": "lead",
                "policy_digest": digest,
            })
            _cli(project, "workflow", "privacy-init", "--owner", "lead", "--policy-digest", digest)
            rec = _cli(
                project,
                "workflow",
                "pass-record",
                "--pass-id",
                "pass-1",
                "--mode",
                "comprehensive",
                "--owner",
                "lead",
                "--coverage",
                "full baseline",
                "--open-finding",
                "sql-injection-in-auth",
                "--open-finding",
                "stale-map-paths:2",
            )
            self.assertEqual(rec.returncode, 0, msg=rec.stderr)

            # Worsen stale-map-paths from 2 to 3 while leaving sql-injection-in-auth unverified.
            (project / "API_MAP.md").write_text(
                "# API Map\n- `a_pkg/gone_1.py`\n- `a_pkg/gone_2.py`\n- `a_pkg/gone_3.py`\n",
                encoding="utf-8",
            )
            follow_json = json.loads(
                _cli(project, "starcode-pass", "--mode", "followup", "--previous-pass", "pass-1", "--json").stdout
            )
            self.assertEqual(follow_json["inventory"]["inspected_files"], follow_json["inventory"]["total_files"])
            self.assertGreater(follow_json["inventory"]["inspected_files"], efficiency.QUICK_FILE_CAP)
            self.assertTrue(follow_json["inventory"]["has_tests"])
            self.assertNotIn("no-test-suite-detected", follow_json["observations"])

            comp = follow_json["comparison"]
            self.assertEqual(comp["resolved"], [])
            self.assertIn("sql-injection-in-auth", comp["unchanged"])
            self.assertEqual(comp["unverified_custom_findings"], ["sql-injection-in-auth"])
            self.assertEqual(comp["regressed"], ["stale-map-paths:3"])
            self.assertEqual(comp["new"], [])

            plain_out = _cli(project, "starcode-pass", "--mode", "followup", "--previous-pass", "pass-1").stdout
            self.assertIn("Comparison vs pass-1:", plain_out)
            self.assertIn("regressed=['stale-map-paths:3']", plain_out)
            self.assertIn("Next step:", plain_out)

            # Once stale paths are fixed AND sql-injection-in-auth is verified in workflow.sqlite3, both resolve.
            (project / "API_MAP.md").write_text("# API Map\n- `a_pkg/mod_00.py`\n", encoding="utf-8")
            self.assertEqual(
                _cli(
                    project,
                    "workflow",
                    "criterion",
                    "--id",
                    "c-auth",
                    "--expectation",
                    "Parameterized SQL query",
                    "--method",
                    "executed",
                    "--owner",
                    "lead",
                    "--path",
                    "a_pkg/mod_00.py",
                ).returncode,
                0,
            )
            self.assertEqual(
                _cli(
                    project,
                    "workflow",
                    "finding",
                    "--cause",
                    "sql-injection-in-auth",
                    "--report",
                    "rep-auth",
                    "--owner",
                    "lead",
                    "--expected",
                    "Parameterized query",
                    "--observed",
                    "String concatenation",
                    "--impact",
                    "SQL injection risk",
                    "--severity",
                    "high",
                    "--confidence",
                    "high",
                    "--path",
                    "a_pkg/mod_00.py",
                    "--criterion",
                    "c-auth",
                    "--source",
                    "executed",
                    "--observer",
                    "tester",
                ).returncode,
                0,
            )
            self.assertEqual(
                _cli(
                    project,
                    "workflow",
                    "disposition",
                    "--cause",
                    "sql-injection-in-auth",
                    "--status",
                    "fixed-pending-verification",
                    "--reason",
                    "parameterized query implemented",
                    "--reviewer",
                    "lead",
                ).returncode,
                0,
            )
            self.assertEqual(
                _cli(
                    project,
                    "workflow",
                    "check",
                    "--id",
                    "chk-auth",
                    "--criterion",
                    "c-auth",
                    "--source",
                    "executed",
                    "--outcome",
                    "passed",
                    "--observer",
                    "tester",
                    "--procedure",
                    "pytest -q",
                    "--observation",
                    "auth parameterization test passed",
                    "--exit-code",
                    "0",
                ).returncode,
                0,
            )
            self.assertEqual(
                _cli(
                    project,
                    "workflow",
                    "disposition",
                    "--cause",
                    "sql-injection-in-auth",
                    "--status",
                    "verified",
                    "--reason",
                    "verified parameterized query",
                    "--reviewer",
                    "tester",
                    "--check",
                    "chk-auth",
                ).returncode,
                0,
            )
            follow2 = json.loads(
                _cli(project, "starcode-pass", "--mode", "followup", "--previous-pass", "pass-1", "--json").stdout
            )
            self.assertEqual(follow2["comparison"]["resolved"], ["sql-injection-in-auth", "stale-map-paths:2"])
            self.assertEqual(follow2["comparison"]["unchanged"], [])
            self.assertEqual(follow2["comparison"]["unverified_custom_findings"], [])

    def test_starcode_pass_parity_across_all_five_adapters_without_twelfth_skill(self):
        checks = {
            "antigravity": (antigravity, lambda f: self.assertIn(
                "`starcode-pass`", f[".agents/plugins/star-code/skills/star-code/SKILL.md"].decode())),
            "chatgpt": (chatgpt, lambda f: self.assertIn("`Star Code starcode-pass`", f["AGENTS.md"].decode())),
            "claude": (claude, lambda f: self.assertIn(".claude/commands/starcode-pass.md", f)),
            "opencode": (opencode, lambda f: self.assertIn(".opencode/commands/starcode-pass.md", f)),
            "manual": (manual, lambda f: self.assertIn("starcode-pass", f["star-code/START.md"].decode())),
        }
        for name in platforms.adapters():
            module, check = checks[name]
            with self.subTest(adapter=name):
                check(module.render(ROOT))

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

    @platforms.in_repository
    def test_scoped_root_state_map_config_git_ceiling_and_map_index_hardening(self):
        with tempfile.TemporaryDirectory(prefix="star-code-scope-root-", dir=ROOT / "tests") as tmp:
            # Placed under ROOT/tests (a Git repo) to verify untracked child projects report "untracked".
            project = Path(tmp) / "child_proj"
            (project / "src").mkdir(parents=True)
            (project / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")

            secret_term = "UltraSecretMapCodename"
            privacy.init_local_config(project)
            (project / ".star-code" / "privacy.json").write_text(
                json.dumps({
                    "format": 1,
                    "private_terms": [secret_term],
                    "allowed_identities": [],
                    "allowed_emails": [],
                    "allowed_domains": [],
                }),
                encoding="utf-8",
            )
            os.chmod(project / ".star-code" / "privacy.json", 0o600)

            (project / "src" / "API_MAP.md").write_text(
                f"# {secret_term} Heading\n"
                "- Internal secret: `./.star-code/privacy.json`\n"
                "- Escape attempt: `../outer.txt`\n"
                f"- Missing secret path: `sub/{secret_term}.py`\n"
                "- Prose basename: `nonexistent_helper.py`\n"
                "- Real file: `app.py`\n",
                encoding="utf-8",
            )

            # Verify --no-verify still rejects .. and ./.star-code/privacy.json while redacting private_terms.
            no_ver = json.loads(_cli(project, "--scope", "src", "map-index", "--no-verify", "--json").stdout)
            raw_no_ver = json.dumps(no_ver)
            self.assertNotIn(secret_term, raw_no_ver)
            self.assertNotIn("privacy.json", raw_no_ver)
            self.assertIn("../outer.txt", no_ver["stale_paths"])

            ver = json.loads(_cli(project, "--scope", "src", "map-index", "--json").stdout)
            self.assertNotIn(secret_term, json.dumps(ver))
            self.assertNotIn("nonexistent_helper.py", ver["stale_paths"])
            self.assertEqual(ver["verified_path_count"], 1)

            # Verify untracked child repo does not leak parent Git HEAD or injected GIT_DIR.
            injected_env = {**os.environ, "GIT_DIR": str(ROOT / ".git")}
            cd_untracked = json.loads(_cli(project, "--scope", "src", "context-digest", "--json", env=injected_env).stdout)
            self.assertEqual(cd_untracked["revision"], "untracked")

            # Verify workflow map-config --enabled off and root privacy-incident propagate to --scope src.
            digest = privacy.policy_digest(ROOT)
            workflow.run(project, "init", {
                "run_id": "scope-r1",
                "target": "demo",
                "revision": "rev-1",
                "source_owner": "lead",
                "policy_digest": digest,
            })
            _cli(project, "workflow", "map-config", "--enabled", "off", "--decision", "Owner disabled maps.")
            cd_maps_off = json.loads(_cli(project, "--scope", "src", "context-digest", "--json").stdout)
            self.assertFalse(cd_maps_off["maps"]["enabled"])
            mi_maps_off = json.loads(_cli(project, "--scope", "src", "map-index", "--json").stdout)
            self.assertEqual(mi_maps_off["status"], "opted-out")

            _cli(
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
                "Confirmed [REDACTED:credential:deadbeef] paused project.",
            )
            scoped_pass = json.loads(_cli(project, "--scope", "src", "starcode-pass", "--mode", "quick", "--json").stdout)
            self.assertTrue(scoped_pass["active_privacy_incident"])
            self.assertIn("privacy-incident-active", scoped_pass["observations"])
            self.assertIn("Code Privacy incident", scoped_pass["next_step"])

        # Star Code v0.4's own checkout must report zero stale map paths!
        own_pass = efficiency.starcode_pass_inventory(ROOT, ROOT, mode="quick", bundle=ROOT)
        self.assertEqual(own_pass["inventory"]["stale_map_paths"], [])
        self.assertEqual(own_pass["observations"], [])

    def test_incremental_privacy_scan_cache_safety_invalidation_and_live_gate(self):
        with tempfile.TemporaryDirectory(prefix="star-code-inc-priv-") as tmp:
            project = Path(tmp)
            benign_addr = "author" + "@" + "example.com"
            (project / "a.py").write_text(f"# Contact: {benign_addr}\nvalue = 1\n", encoding="utf-8")
            (project / "b.py").write_text("value = 2\n", encoding="utf-8")
            (project / "sub").mkdir()
            (project / "sub" / "c.py").write_text("value = 3\n", encoding="utf-8")
            secret_term = "SYNTH_PRIVATE_TOKEN_DELTA99"

            r1 = privacy.scan_files(project, incremental=True, bundle=ROOT)
            self.assertEqual(r1["scan_mode"], "incremental")
            self.assertEqual(r1["cache"]["hits"], 0)
            self.assertEqual(r1["cache"]["misses"], 3)
            self.assertEqual(r1["benign_count"], 1)

            cache_file = project / ".star-code" / "privacy-cache.json"
            self.assertTrue(cache_file.is_file())
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(cache_file.stat().st_mode), 0o600)

            cache_json = json.loads(cache_file.read_text(encoding="utf-8"))
            self.assertIn("scanner_digest", cache_json)
            self.assertEqual(cache_json["scanner_digest"], privacy._scanner_digest())
            # Keys must be SHA-256 digests, never plaintext relative filenames!
            for key in cache_json["entries"]:
                self.assertRegex(key, r"^[0-9a-f]{64}$")
            self.assertNotIn("a.py", cache_file.read_text(encoding="utf-8"))
            self.assertNotIn("sub/c.py", cache_file.read_text(encoding="utf-8"))

            # Second run with no changes hits cache cleanly and preserves exact benign_count.
            r2 = privacy.scan_files(project, incremental=True, bundle=ROOT)
            self.assertEqual(r2["cache"]["hits"], 3)
            self.assertEqual(r2["cache"]["misses"], 0)
            self.assertEqual(r2["benign_count"], 1)
            self.assertFalse(r2["cache"]["invalidated"])

            # Scoped scan (--scope sub) must preserve root cache entries instead of wiping them!
            r_sub = privacy.scan_files(project, scope="sub", incremental=True, bundle=ROOT)
            self.assertEqual(r_sub["cache"]["hits"], 1)
            self.assertEqual(r_sub["cache"]["entries"], 3)

            # Sensitive filenames with phone or password=... are caught and never cached or stored raw.
            # "=" rather than ":", which Windows does not allow in a file name.
            fn_phone = "phone=" + "+1-555" + "-234-5678.txt"
            fn_pass = "password=" + "MySecretPass12345.txt"
            (project / fn_phone).write_text("clean\n", encoding="utf-8")
            (project / fn_pass).write_text("clean\n", encoding="utf-8")
            r_fn = privacy.scan_files(project, incremental=True, bundle=ROOT)
            fn_cats = {item["category"] for item in r_fn["confirmed"]}
            self.assertIn("phone_number", fn_cats)
            self.assertIn("suspected_secret", fn_cats)
            raw_cache_after_fn = cache_file.read_text(encoding="utf-8")
            self.assertNotIn("555-234-5678", raw_cache_after_fn)
            self.assertNotIn("MySecretPass12345", raw_cache_after_fn)
            (project / fn_phone).unlink()
            (project / fn_pass).unlink()

            # Pre-planted hardlink at .privacy-cache.json.tmp must NEVER be clobbered, and 0644 cache is invalidated.
            victim = project / "victim.txt"
            victim.write_text("keep-victim-intact\n", encoding="utf-8")
            os.link(victim, project / ".star-code" / ".privacy-cache.json.tmp")
            if os.name == "posix":
                os.chmod(cache_file, 0o644)
                r_perm = privacy.scan_files(project, incremental=True, bundle=ROOT)
                self.assertTrue(r_perm["cache"]["invalidated"])
            self.assertEqual(victim.read_text(encoding="utf-8"), "keep-victim-intact\n")
            (project / ".star-code" / ".privacy-cache.json.tmp").unlink()
            victim.unlink()

            # Concurrent warm scans across 8 threads x 8 iterations must complete with 0 races/errors.
            def _worker(_idx: int) -> int:
                for _ in range(8):
                    rep = privacy.scan_files(project, incremental=True, bundle=ROOT)
                    if rep["confirmed"]:
                        raise AssertionError("Unexpected finding")
                return 8

            with ThreadPoolExecutor(max_workers=8) as pool:
                totals = list(pool.map(_worker, range(8)))
            self.assertEqual(sum(totals), 64)

            # Editing a file invalidates its cache entry and catches a newly introduced synthetic token.
            synth_key = "ghp_" + "A" * 36
            (project / "b.py").write_text(f"token = '{synth_key}'\n", encoding="utf-8")
            r3 = privacy.scan_files(project, incremental=True, bundle=ROOT)
            self.assertEqual(r3["cache"]["hits"], 2)
            self.assertEqual(r3["cache"]["misses"], 1)
            self.assertTrue(r3["confirmed"])
            cache_text = cache_file.read_text(encoding="utf-8")
            self.assertNotIn(synth_key, cache_text)
            self.assertNotIn(privacy._cache_entry_key("b.py"), json.loads(cache_text)["entries"])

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

    def test_condense_preserves_errors_exit_codes_negations_and_redacts_all_categories(self):
        synth_leak = "synthetic.leak" + "@" + "realmail.org"
        nfc_term = "caf\u00e9Secret"
        nfd_term = "cafe\u0301Secret"
        key_begin = "-----BEGIN " + "OPENSSH PRIVATE KEY-----"
        key_body = "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2gtZW"
        key_end = "-----END " + "OPENSSH PRIVATE KEY-----"
        synth_tok = "ghp_" + "C" * 36
        synth_pass = "SuperSecret" + "ProdPassword99!"
        synth_api = "custom_secret_value_" + "987654321"
        synth_phone = "+1-555-" + "234-5678"
        synth_addr = "742 " + "Evergreen " + "Street"
        synth_path = "/ho" + "me/synthuser/secret_dir/log.txt"
        synth_url = "https://docs.google.com/document/d/" + "1AbCdEfGhIjKlMnOpQrStUvWxYz"

        lines = [f"test_case_{i} (suite.T) ... ok" for i in range(40)]
        lines.insert(10, f"{key_begin}\n{key_body}\n{key_end}")
        lines.insert(15, "ERROR: do not skip verification; exit code 3")
        lines.insert(
            16,
            f"Leak {synth_leak} {nfd_term} {synth_tok} password=\"{synth_pass}\" "
            f"api_key={synth_api} {synth_phone} {synth_addr} {synth_path} {synth_url}",
        )
        lines.append("Ran 40 tests in 0.4s — FAILED (errors=1)")
        raw = "\n".join(lines) + "\n"
        cfg = {"private_terms": [nfc_term], "allowed_emails": set(), "allowed_domains": set()}

        out = efficiency.condense_output(raw, max_lines=20, redact=True, config=cfg)
        self.assertLess(out["condensed_lines"], out["original_lines"])
        self.assertIn("ERROR: do not skip verification; exit code 3", out["condensed"])
        self.assertIn("Ran 40 tests in 0.4s — FAILED (errors=1)", out["condensed"])
        for forbidden in (
            synth_leak, nfc_term, nfd_term, key_begin, key_body, key_end,
            synth_tok, synth_pass, synth_api, synth_phone, synth_addr, synth_path, synth_url,
        ):
            self.assertNotIn(forbidden, out["condensed"])
        self.assertIn("[REDACTED:personal_email:", out["condensed"])
        self.assertIn("[REDACTED:private_key:", out["condensed"])
        self.assertIn("[REDACTED:private_term:", out["condensed"])
        rescan = privacy.scan_text(out["condensed"], label="recheck", config=cfg, reveal=False)
        self.assertEqual(rescan["confirmed"], [])
        self.assertEqual(rescan["suspected"], [])

        # condense --file must refuse .star-code/* and .env / credential filenames with rc=2!
        with tempfile.TemporaryDirectory(prefix="star-code-condense-file-") as tmp:
            project = Path(tmp)
            privacy.init_local_config(project)
            (project / ".env").write_text("SECRET=1\n", encoding="utf-8")
            for blocked_rel in (".star-code/privacy.json", ".env", ".env.local", "id_rsa", "cert.pem"):
                proc = _cli(project, "condense", "--file", blocked_rel)
                self.assertEqual(proc.returncode, 2, msg=f"Expected rc=2 for {blocked_rel}")

    def test_condense_python_posix_errors_head_tail_markers_and_zero_byte_inflation(self):
        err_lines = [
            "ValueError: invalid literal",
            "KeyError: 'missing'",
            "FileNotFoundError: missing input",
            "FATAL: database corrupted",
            "Segmentation fault (core dumped)",
            "Command exited with code 1",
            "cp: cannot stat 'foo': Permission denied",
            "Aborted",
            "Killed",
        ]
        padded = [f"step {i}" for i in range(50)] + err_lines + [f"cleanup {j}" for j in range(30)]
        res = efficiency.condense_output("\n".join(padded) + "\n", max_lines=10)
        self.assertEqual(res["preserved_critical_lines"], len(err_lines))
        for el in err_lines:
            self.assertIn(el, res["condensed"])
        self.assertIn("[... 50 non-critical lines condensed", res["condensed"])
        self.assertIn("[... 30 non-critical lines condensed", res["condensed"])
        self.assertEqual(res["omitted_non_critical_lines"], 80)

        # Alternating short critical and blank lines must NEVER inflate byte size!
        alternating = "".join(f"error {i}\n\n" for i in range(30))
        no_inflate = efficiency.condense_output(alternating, max_lines=10)
        self.assertLessEqual(no_inflate["condensed_bytes"], no_inflate["original_bytes"])
        self.assertEqual(no_inflate["condensed"], alternating)
        self.assertEqual(no_inflate["condensed_lines"], no_inflate["original_lines"])
        self.assertEqual(no_inflate["omitted_non_critical_lines"], 0)

    @platforms.only("antigravity")
    def test_workflow_handoff_summary_pass_record_guards_and_experimental_catalog_exclusion(self):
        with tempfile.TemporaryDirectory(prefix="star-code-handoff-exp-") as tmp:
            project = Path(tmp)
            privacy.init_local_config(project)
            secret_client = "UltraPrivateClient"
            (project / ".star-code" / "privacy.json").write_text(
                json.dumps({
                    "format": 1,
                    "private_terms": [secret_client],
                    "allowed_identities": [],
                    "allowed_emails": [],
                    "allowed_domains": [],
                }),
                encoding="utf-8",
            )
            os.chmod(project / ".star-code" / "privacy.json", 0o600)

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

            # pass-record must reject private_terms/emails in --pass-scope, suspected secrets/phones, and duplicate IDs.
            synth_mail = "synth.person" + "@" + "realmail.org"
            bad_scope = _cli(
                project, "workflow", "pass-record", "--pass-id", "p-bad1", "--mode", "quick",
                "--owner", "lead", "--pass-scope", f"clients/{secret_client}/{synth_mail}", "--coverage", "ok",
            )
            self.assertEqual(bad_scope.returncode, 2)

            bad_secret = _cli(
                project, "workflow", "pass-record", "--pass-id", "p-bad2", "--mode", "quick",
                "--owner", "lead", "--coverage", "ok",
                "--open-finding", 'password="' + 'MyProdPassword98765!" ' + '+1 (555) ' + '234-5678',
            )
            self.assertEqual(bad_secret.returncode, 2)

            bad_dup = _cli(
                project, "workflow", "pass-record", "--pass-id", "p-bad3", "--mode", "quick",
                "--owner", "lead", "--coverage", "ok",
                "--open-finding", "dup-id", "--resolved-finding", "dup-id",
            )
            self.assertEqual(bad_dup.returncode, 2)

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
                "--exclude",
                "src/secrets_vault",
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
            self.assertEqual(hsum["status"], "active")
            self.assertEqual(hsum["grant_status"], "active")
            self.assertEqual(hsum["exclude"], ["src/secrets_vault"])
            self.assertTrue(hsum["worker_privacy_initialized"])
            self.assertFalse(hsum["active_privacy_incident"])

            # Direct shared/workflow.py CLI supports both passes and handoff-summary!
            wf_passes = subprocess.run(
                [sys.executable, "-B", str(ROOT / "shared" / "workflow.py"), "--project", str(project), "passes"],
                capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(wf_passes.returncode, 0, msg=wf_passes.stderr)
            wf_hsum = subprocess.run(
                [sys.executable, "-B", str(ROOT / "shared" / "workflow.py"), "--project", str(project), "handoff-summary"],
                input=json.dumps({"task": "t1"}), capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(wf_hsum.returncode, 0, msg=wf_hsum.stderr)

            # Revoking the grant reflects grant-revoked in handoff-summary!
            _cli(project, "workflow", "revoke", "--decision", "Owner revoked grant.")
            hsum_rev = json.loads(_cli(project, "workflow", "handoff-summary", "--task", "t1").stdout)
            self.assertEqual(hsum_rev["grant_status"], "revoked")
            self.assertEqual(hsum_rev["status"], "grant-revoked")
            self.assertEqual(hsum_rev["exclude"], ["src/secrets_vault"])

            # Verify default update/upgrade AND list_versions keep latest strictly on non-experimental releases.
            (project / "a.py").write_text("x = 1\n", encoding="utf-8")
            privacy.scan_files(project, incremental=True, bundle=ROOT)
            data_state = releases._project_data_state(project)
            self.assertTrue(data_state["has_privacy_cache"])
            self.assertIn("privacy_cache", data_state["digests"])

            catalog_path = project / "catalog.json"
            catalog_data = {
                "format": 1,
                "latest": "0.3.0",
                "releases": [
                    {
                        "version": "0.4",
                        "display_version": "v0.4",
                        "tag": "v0.4",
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
            selected, ok, _ = releases._find_target_entry(
                catalog_data,
                None,
                "antigravity",
                data_state,
            )
            self.assertTrue(ok)
            self.assertEqual(selected["version"], "0.3.0")

            # Install antigravity at 0.3.0 in a clean temp folder and check list_versions tags.
            with tempfile.TemporaryDirectory(prefix="star-code-vers-exp-") as vtmp:
                vproj = Path(vtmp)
                subprocess.run(
                    [sys.executable, "-B", str(ROOT / "install.py"), "install", "antigravity", str(vproj)],
                    check=True, capture_output=True, text=True,
                )
                listing = releases.list_versions(vproj, adapter="antigravity", catalog=catalog_path)
                self.assertEqual(listing["latest_version"], "0.3.0")
                self.assertEqual(listing["latest_display"], "v0.3")
                by_ver = {item["version"]: item for item in listing["compatible"]}
                self.assertFalse(by_ver["0.4"]["is_latest"])
                self.assertTrue(by_ver["0.3.0"]["is_latest"])
                opts = listing["questions"][0]["options"]
                self.assertIn("v0.4 (experimental, installed)", opts)
                self.assertIn("v0.3 (latest, older)", opts)

            # Explicit opt-in still finds the experimental entry with clear disclosure notes.
            explicit, ok2, _ = releases._find_target_entry(
                catalog_data,
                "0.4",
                "antigravity",
                data_state,
            )
            self.assertTrue(ok2)
            self.assertEqual(explicit["version"], "0.4")
            self.assertIn(releases.EXPERIMENTAL_CHANNEL_NOTE, releases._known_limitations(explicit))

load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
