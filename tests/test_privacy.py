"""Synthetic acceptance and regression tests for Star Code v0.3 (Code Privacy, incident pause, 3 foundations, default maps)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import importlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from zipfile import ZipFile

import adapters.common as adapter_common
import install
import pack
import starcode
from shared import authority, privacy, releases, workflow
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)

ROOT = Path(__file__).resolve().parents[1]


def _cli(project: Path, *args: str, stdin_text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", str(ROOT / "starcode.py"), "--project", str(project), *args],
        cwd=project,
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _git(repo: Path, *args: str, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.setdefault("GIT_CONFIG_NOSYSTEM", "1")
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(f"git {args} failed: {proc.stderr}")
    return proc


def _init_clean_repo(repo: Path) -> None:
    _git(repo, "init")
    _git(repo, "config", "user.name", "Star Code")
    _git(repo, "config", "user.email", "noreply@local")


def _synth_email(user: str = "alex", domain: str = "personalmail", tld: str = "org") -> str:
    return user + "@" + domain + "." + tld


def _synth_example_email(user: str = "demo") -> str:
    return user + "@" + "example" + "." + "org"


def _synth_gh_noreply(user: str = "star-bot") -> str:
    return "12345+" + user + "@" + "users.noreply." + "github.com"


def _synth_home_path(user: str = "sampledev") -> str:
    return "/" + "home" + "/" + user + "/workspace/secret.txt"


def _synth_private_doc() -> str:
    return "https://" + "docs.google." + "com/document/d/SyntheticPrivateDoc123456/edit"


def _synth_token() -> str:
    return "ghp_" + "A" * 24


def _synth_key_header() -> str:
    return "-----BEGIN " + "PRIVATE KEY-----"


def _synth_labeled_phone() -> str:
    return "Phone" + ": +1-555" + "-019-2834"


def _synth_unlabeled_phone() -> str:
    return "(555)" + " 234" + "-5678"


def _synth_labeled_address() -> str:
    return "Address" + ": 742 Evergreen " + "Terrace Street"


class PrivacyScannerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="priv-", dir=ROOT / "tests")
        self.addCleanup(self._tmp.cleanup)
        self.project = Path(self._tmp.name)

    def test_clean_repo_and_noreply_identities_pass_gate(self):
        _init_clean_repo(self.project)
        (self.project / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        (self.project / "LICENSE").write_text(
            "MIT License\n\nCopyright (c) 2026 Contributor <" + _synth_email("contrib", "oss-proj", "org") + ">\n",
            encoding="utf-8",
        )
        (self.project / "README.md").write_text(
            "Example contact: " + _synth_example_email("placeholder") + "\n",
            encoding="utf-8",
        )
        _git(self.project, "add", ".")
        _git(self.project, "commit", "-m", "Initial clean synthetic commit")

        _git(self.project, "config", "user.email", _synth_gh_noreply("builder"))
        (self.project / "app.py").write_text("def add(a, b):\n    return a + b + 0\n", encoding="utf-8")
        _git(self.project, "add", "app.py")
        _git(self.project, "commit", "-m", "Second clean noreply commit")

        proc = _cli(self.project, "privacy", "gate", "--json")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["decision"], "allowed")
        self.assertTrue(report["ok"])
        self.assertFalse(report["incident_required"])
        self.assertEqual(report["confirmed"], [])
        self.assertEqual(report["suspected"], [])
        self.assertGreaterEqual(report["summary"]["benign"], 4)
        self.assertIn("standard library", report["host_data_note"])

    def test_unsafe_author_committer_trailer_deleted_file_and_history_block_publication(self):
        _init_clean_repo(self.project)
        unsafe_email = _synth_email("realperson", "privatebox", "net")
        hist_token = _synth_token()
        (self.project / "main.py").write_text("x = 1\n", encoding="utf-8")
        (self.project / ".env").write_text(f"API={hist_token}\n", encoding="utf-8")
        _git(self.project, "add", "main.py", ".env")
        # Commit 1: SAFE author, UNSAFE committer, AND leaked .env + token later deleted!
        _git(
            self.project, "commit", "-m", "Historical commit with unsafe committer and deleted secret",
            env_extra={
                "GIT_AUTHOR_NAME": "Star Code",
                "GIT_AUTHOR_EMAIL": "noreply@local",
                "GIT_COMMITTER_NAME": "Real Person",
                "GIT_COMMITTER_EMAIL": unsafe_email,
            },
        )
        # Commit 2: delete .env so current tree is clean, add unsafe Co-Authored-By trailer
        (self.project / ".env").unlink()
        trailer_email = _synth_email("helper", "personalmail", "org")
        (self.project / "main.py").write_text("x = 2\n", encoding="utf-8")
        _git(self.project, "add", "-A")
        _git(
            self.project, "commit", "-m",
            f"Clean tip commit\n\nCo-Authored-By: Helper <{trailer_email}>",
        )

        # Redacted by default: raw emails & token must NOT appear in output!
        proc = _cli(self.project, "privacy", "gate", "--json")
        self.assertEqual(proc.returncode, 3)
        self.assertNotIn(unsafe_email, proc.stdout)
        self.assertNotIn(trailer_email, proc.stdout)
        self.assertNotIn(hist_token, proc.stdout)
        report = json.loads(proc.stdout)
        self.assertEqual(report["decision"], "blocked-incident")
        self.assertTrue(report["incident_required"])

        # Verify historical committer, current trailer, AND historical deleted .env + credential are all caught!
        exposures = {(f["category"], f["exposure"], f["surface"]) for f in report["confirmed"]}
        self.assertIn(("git_identity_email", "historical", "git"), exposures)
        self.assertIn(("git_identity_email", "current", "git"), exposures)
        self.assertIn(("sensitive_file", "historical", "git-history"), exposures)
        self.assertIn(("credential", "historical", "git-history"), exposures)

        # With explicit --reveal, exact values are returned privately
        revealed = json.loads(_cli(self.project, "privacy", "gate", "--json", "--reveal").stdout)
        revealed_vals = {f.get("value") for f in revealed["confirmed"]}
        self.assertIn(unsafe_email, revealed_vals)
        self.assertIn(trailer_email, revealed_vals)
        self.assertIn(hist_token, revealed_vals)

    def test_branch_email_user_name_email_annotated_tagger_and_ref_option_injection(self):
        _init_clean_repo(self.project)
        (self.project / "a.py").write_text("a = 1\n", encoding="utf-8")
        _git(self.project, "add", "a.py")
        _git(self.project, "commit", "-m", "Init")

        branch_email = _synth_email("branchuser", "privatebox", "org")
        _git(self.project, "branch", f"feature/{branch_email}")
        tagger_email = _synth_email("tagger", "privatebox", "org")
        _git(
            self.project, "tag", "-a", "v0.1-test", "-m", "Annotated test tag",
            env_extra={"GIT_COMMITTER_NAME": "Tagger", "GIT_COMMITTER_EMAIL": tagger_email},
        )
        name_email = _synth_email("inname", "privatebox", "org")
        _git(self.project, "config", "user.name", name_email)

        proc = _cli(self.project, "privacy", "git", "--json")
        self.assertEqual(proc.returncode, 3)
        # None of the raw emails may leak into default redacted output (even in ref/location!)
        for raw in (branch_email, tagger_email, name_email):
            self.assertNotIn(raw, proc.stdout)
        rep = json.loads(proc.stdout)
        locs = [f["location"] for f in rep["confirmed"]]
        self.assertTrue(any("git:config" in loc for loc in locs))
        self.assertTrue(any("git:tag:v0.1-test:tagger" in loc for loc in locs))
        self.assertTrue(any(loc.startswith("git:ref:feature/[REDACTED:personal_email:") for loc in locs))

        # Ref starting with '-' (option injection) must raise ValueError cleanly
        with self.assertRaisesRegex(ValueError, "Invalid Git ref"):
            privacy.scan_git(self.project, target_ref="--max-count=0", check_history=False)

    def test_staged_non_ascii_after_license_and_unicode_redaction_and_os_error_scrubbing(self):
        _init_clean_repo(self.project)
        (self.project / "base.py").write_text("ok = True\n", encoding="utf-8")
        _git(self.project, "add", "base.py")
        _git(self.project, "commit", "-m", "Base")

        # Configure local private terms including Unicode variants
        init_res = privacy.init_local_config(self.project)
        self.assertTrue(init_res["created"])
        cfg_path = self.project / ".star-code/privacy.json"
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(cfg_path.stat().st_mode), 0o600)
        secret_alias = "ZebulonPrivateHandle99"
        cfg_path.write_text(json.dumps({
            "format": 1,
            "private_terms": [secret_alias, "strasse", "Al\u00edce"],
            "allowed_identities": [],
            "allowed_emails": [],
            "allowed_domains": [],
        }), encoding="utf-8")

        # Stage LICENSE followed by non-ASCII filename containing a personal email -> MUST NOT suppress email!
        non_ascii_email = _synth_email("cafeowner", "privatebox", "org")
        (self.project / "LICENSE").write_text("MIT License\n", encoding="utf-8")
        cafe_file = self.project / "notes_caf\u00e9.txt"
        cafe_file.write_text(f"owner = {non_ascii_email}\n", encoding="utf-8")

        # Also test Unicode NFKC/NFD filenames: straße (matches strasse) and NFD Ali\u0301ce (matches NFC Alíce)
        sz_file = self.project / "notes_stra\u00dfe.txt"
        sz_file.write_text("clean = 1\n", encoding="utf-8")
        nfd_file = self.project / "notes_Ali\u0301ce.txt"
        nfd_file.write_text("clean = 2\n", encoding="utf-8")
        alias_file = self.project / f"notes_{secret_alias}.txt"
        alias_file.write_text(f"token = '{_synth_token()}'\npath = '{_synth_home_path()}'\n", encoding="utf-8")
        (self.project / ".env").write_text("KEY=1\n", encoding="utf-8")
        _git(self.project, "add", "LICENSE", cafe_file.name, sz_file.name, nfd_file.name, alias_file.name, ".env")

        staged_proc = _cli(self.project, "privacy", "staged", "--json")
        self.assertEqual(staged_proc.returncode, 3)
        for forbidden in (secret_alias, non_ascii_email, _synth_token(), "stra\u00dfe", "Ali\u0301ce", "Al\u00edce"):
            self.assertNotIn(forbidden, staged_proc.stdout)
        staged = json.loads(staged_proc.stdout)
        cats = {item["category"] for item in staged["confirmed"]}
        self.assertTrue({"sensitive_file", "private_filename", "credential", "local_path", "personal_email"} <= cats)

        # Draft text file with Unicode private name in filename: coverage.scanned must be redacted too!
        text_proc = _cli(self.project, "privacy", "text", "--file", nfd_file.name, "--json")
        self.assertNotIn("Ali\u0301ce", text_proc.stdout)
        self.assertNotIn("Al\u00edce", text_proc.stdout)

        # PR/release text checks
        pr_body = f"Release notes linking {_synth_private_doc()}\n{_synth_labeled_phone()}\n{_synth_labeled_address()}\n"
        pr_proc = _cli(self.project, "privacy", "text", "--json", stdin_text=pr_body)
        self.assertEqual(pr_proc.returncode, 3)
        pr_cats = {item["category"] for item in json.loads(pr_proc.stdout)["confirmed"]}
        self.assertTrue({"private_url", "phone_number", "street_address"} <= pr_cats)

        # Unreadable file OSError must NOT embed host absolute path in coverage.skipped
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError(13, "Permission denied", str(self.project / "base.py"))):
            f_rep = privacy.scan_files(self.project, config=privacy.load_private_config(self.project))
        self.assertNotIn(str(self.project), json.dumps(f_rep))

    def test_archive_scan_catches_leaks_and_caps_zip_bomb(self):
        bundle = self.project / "release.zip"
        comment_email = _synth_email("zipowner", "privatebox", "org")
        with ZipFile(bundle, "w") as zf:
            zf.comment = f"Built by {comment_email}".encode("utf-8")
            zf.writestr("safe.txt", f"{_synth_key_header()}\nbody\n")
            zf.writestr("server.key", "dummy\n")
        arch_proc = _cli(self.project, "privacy", "archive", "release.zip", "--json")
        self.assertEqual(arch_proc.returncode, 3)
        self.assertNotIn(comment_email, arch_proc.stdout)
        arch_rep = json.loads(arch_proc.stdout)
        arch_cats = {item["category"] for item in arch_rep["confirmed"]}
        self.assertTrue({"personal_email", "private_key", "sensitive_file"} <= arch_cats)

        # Oversized member stream (> MAX_SCAN_BYTES) is safely capped and skipped, and cumulative overflow fails closed
        big_zip = self.project / "big.zip"
        with ZipFile(big_zip, "w") as zf:
            zf.writestr("oversized.txt", b"A" * (privacy.MAX_SCAN_BYTES + 128))
        big_rep = privacy.scan_archive(big_zip)
        self.assertTrue(any("exceeds-" in item["reason"] for item in big_rep["coverage"]["skipped"]))

        with mock.patch.object(privacy, "MAX_ARCHIVE_UNCOMPRESSED_BYTES", 64):
            tiny_cap_zip = self.project / "cap.zip"
            with ZipFile(tiny_cap_zip, "w") as zf:
                zf.writestr("a.txt", b"x" * 50)
                zf.writestr("b.txt", b"y" * 50)
            cap_rep = privacy.scan_archive(tiny_cap_zip)
        self.assertTrue(cap_rep["coverage"]["unavailable"])

        # Root LICENSE inside a ZIP archive preserves benign attribution even when email is on a separate line
        lic_zip = self.project / "lic.zip"
        with ZipFile(lic_zip, "w") as zf:
            zf.writestr("LICENSE", "MIT License\n\nMaintainer: " + _synth_email("maint", "oss-proj", "org") + "\n")
        lic_rep = privacy.scan_archive(lic_zip)
        self.assertEqual(lic_rep["confirmed"], [])
        self.assertGreaterEqual(lic_rep["benign_count"], 1)

    def test_suspected_match_holds_review_without_declaring_breach(self):
        (self.project / "notes.txt").write_text(
            f"Call {_synth_unlabeled_phone()} for the synthetic fixture hotline.\n",
            encoding="utf-8",
        )
        proc = _cli(self.project, "privacy", "gate", "--no-git", "--json")
        self.assertEqual(proc.returncode, 3)
        rep = json.loads(proc.stdout)
        self.assertEqual(rep["decision"], "held-review")
        self.assertFalse(rep["incident_required"])
        self.assertEqual(rep["confirmed"], [])
        self.assertEqual(len(rep["suspected"]), 1)
        self.assertEqual(rep["suspected"][0]["category"], "suspected_phone")

    def test_unavailable_check_fails_closed_without_modifying_files(self):
        sample = self.project / "clean.py"
        sample.write_text("value = 42\n", encoding="utf-8")
        proc = _cli(self.project, "privacy", "gate", "--require-git", "--json")
        self.assertEqual(proc.returncode, 3)
        rep = json.loads(proc.stdout)
        self.assertEqual(rep["decision"], "held")
        self.assertFalse(rep["ok"])
        self.assertFalse(rep["incident_required"])
        self.assertTrue(rep["coverage"]["unavailable"])
        self.assertEqual(list(self.project.iterdir()), [sample])

        _init_clean_repo(self.project)
        with mock.patch.object(privacy, "_run_git", return_value=(127, "", "git not found")):
            res = privacy.gate_publication(self.project, require_git=True)
        self.assertEqual(res["decision"], "held")
        self.assertFalse(res["ok"])
        self.assertTrue(res["coverage"]["unavailable"])

    def test_explain_and_learn_enforce_privacy_across_scope_creds_and_suspected_secrets(self):
        privacy.init_local_config(self.project)
        secret_name = "PrivateRootTerm77"
        (self.project / ".star-code/privacy.json").write_text(json.dumps({
            "format": 1, "private_terms": [secret_name],
            "allowed_identities": [], "allowed_emails": [], "allowed_domains": [],
        }), encoding="utf-8")
        sub = self.project / "src"
        sub.mkdir()
        email = _synth_email("owner", "privatebox", "org")
        (sub / "contact.py").write_text(
            f"safe = 1\nEMAIL = '{email}'\nWHO = '{secret_name}'\nAPI_KEY = 'MyRealSecretValue987654'\n",
            encoding="utf-8",
        )
        (sub / "credentials.json").write_text('{"ok": true}\n', encoding="utf-8")

        # Safe line under --scope src passes
        self.assertEqual(_cli(self.project, "--scope", "src", "explain", "contact.py", "1", "1").returncode, 0)
        # Personal email, root-configured private term under --scope src, suspected secret, and credentials.json are ALL blocked!
        for fname, line, forbidden in (
            ("contact.py", "2", email),
            ("contact.py", "3", secret_name),
            ("contact.py", "4", "MyRealSecretValue987654"),
            ("credentials.json", "1", '{"ok": true}'),
        ):
            with self.subTest(fname=fname, line=line):
                blocked = _cli(self.project, "--scope", "src", "explain", fname, line, line)
                self.assertEqual(blocked.returncode, 2)
                self.assertNotIn(forbidden, blocked.stdout + blocked.stderr)

    def test_load_private_config_rejects_non_list_fields(self):
        privacy.init_local_config(self.project)
        (self.project / ".star-code/privacy.json").write_text(
            json.dumps({"format": 1, "private_terms": "NotAList"}), encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, "JSON list"):
            privacy.load_private_config(self.project)

    def test_merge_commit_conflict_secret_and_deleted_sensitive_file_caught_in_history(self):
        _init_clean_repo(self.project)
        (self.project / "shared.txt").write_text("base\n", encoding="utf-8")
        _git(self.project, "add", "shared.txt")
        _git(self.project, "commit", "-m", "Base commit")
        base_branch = _git(self.project, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()

        _git(self.project, "checkout", "-b", "side-branch")
        (self.project / "shared.txt").write_text("side-change\n", encoding="utf-8")
        _git(self.project, "add", "shared.txt")
        _git(self.project, "commit", "-m", "Side commit")

        _git(self.project, "checkout", base_branch)
        (self.project / "shared.txt").write_text("main-change\n", encoding="utf-8")
        _git(self.project, "add", "shared.txt")
        _git(self.project, "commit", "-m", "Main commit")

        # Merge conflict resolved by introducing a credential + .env in the 2-parent merge commit
        merge_proc = subprocess.run(
            ["git", "merge", "side-branch"],
            cwd=self.project,
            env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"},
            capture_output=True, text=True, check=False,
        )
        self.assertNotEqual(merge_proc.returncode, 0)
        merge_token = "ghp_" + ("M" * 26)
        (self.project / "shared.txt").write_text(f"resolved = '{merge_token}'\n", encoding="utf-8")
        (self.project / ".env").write_text("MERGE_SECRET=1\n", encoding="utf-8")
        _git(self.project, "add", "shared.txt", ".env")
        _git(self.project, "commit", "-m", "Resolve merge conflict")

        # Next commit deletes .env and cleans shared.txt so HEAD working tree is clean
        (self.project / ".env").unlink()
        (self.project / "shared.txt").write_text("clean-resolved\n", encoding="utf-8")
        _git(self.project, "add", "-A")
        _git(self.project, "commit", "-m", "Clean up after merge")

        proc = _cli(self.project, "privacy", "gate", "--json")
        self.assertEqual(proc.returncode, 3)
        self.assertNotIn(merge_token, proc.stdout)
        rep = json.loads(proc.stdout)
        self.assertEqual(rep["decision"], "blocked-incident")
        hist_cats = [f["category"] for f in rep["confirmed"] if f["surface"] == "git-history"]
        self.assertEqual(hist_cats.count("credential"), 1)
        self.assertEqual(hist_cats.count("sensitive_file"), 1)

    def test_encrypted_and_corrupt_archive_members_sanitize_labels_and_continue_scanning(self):
        privacy.init_local_config(self.project)
        secret_handle = "UltraSecretHandle42"
        (self.project / ".star-code/privacy.json").write_text(json.dumps({
            "format": 1, "private_terms": [secret_handle],
            "allowed_identities": [], "allowed_emails": [], "allowed_domains": [],
        }), encoding="utf-8")
        member_email = _synth_email("person", "privatebox", "org")
        second_token = "ghp_" + ("Z" * 26)
        enc_member_name = f"docs/{secret_handle}_{member_email}.txt"

        bundle = self.project / f"{secret_handle}_bundle.zip"
        with ZipFile(bundle, "w") as zf:
            zf.writestr(enc_member_name, "member one body\n")
            zf.writestr("plain_second.txt", f"TOKEN={second_token}\n")

        # Patch general-purpose flag bit 0x1 (encrypted) on the first local + central directory header
        raw = bytearray(bundle.read_bytes())
        self.assertEqual(raw[:4], b"PK\x03\x04")
        raw[6] |= 0x01
        cd_pos = raw.find(b"PK\x01\x02")
        self.assertGreater(cd_pos, 0)
        raw[cd_pos + 8] |= 0x01
        bundle.write_bytes(bytes(raw))

        rep = privacy.scan_archive(bundle, config=privacy.load_private_config(self.project), reveal=False)
        dumped = json.dumps(rep)
        for raw_secret in (secret_handle, member_email, second_token):
            self.assertNotIn(raw_secret, dumped)
        self.assertEqual(len(rep["coverage"]["unavailable"]), 1)
        unav = rep["coverage"]["unavailable"][0]
        self.assertEqual(unav["reason"], "encrypted-or-unreadable-archive-member")
        self.assertTrue(unav["surface"].startswith("archive:[REDACTED:private_term:"))
        # Remaining plaintext member MUST still be scanned and its credential caught!
        self.assertIn("plain_second.txt", " ".join(rep["coverage"]["scanned"]))
        cats = {item["category"] for item in rep["confirmed"]}
        self.assertIn("credential", cats)
        self.assertIn("private_filename", cats)
        self.assertIn("personal_email", cats)

        # Corrupt outer archive with private term + email in filename never leaks raw filename or str(exc)
        bad_zip = self.project / f"{secret_handle}_{member_email}.zip"
        bad_zip.write_bytes(b"not-a-valid-zip-header")
        bad_rep = privacy.scan_archive(bad_zip, config=privacy.load_private_config(self.project), reveal=False)
        bad_dump = json.dumps(bad_rep)
        self.assertNotIn(secret_handle, bad_dump)
        self.assertNotIn(member_email, bad_dump)
        self.assertNotIn(str(self.project), bad_dump)
        self.assertEqual(len(bad_rep["coverage"]["unavailable"]), 1)
        self.assertIn("corrupt-or-unreadable-archive", bad_rep["coverage"]["unavailable"][0]["reason"])

    def test_symlinked_sensitive_filename_caught_without_following_target(self):
        with tempfile.TemporaryDirectory(prefix="outside-", dir=ROOT / "tests") as outside_tmp:
            outside_file = Path(outside_tmp) / "outside_target.txt"
            outside_token = "ghp_" + ("Q" * 26)
            outside_file.write_text(f"OUTSIDE={outside_token}\n", encoding="utf-8")
            (self.project / ".env").symlink_to(outside_file)
            (self.project / "id_rsa").symlink_to(outside_file)
            (self.project / "clean.py").write_text("x = 1\n", encoding="utf-8")

            rep = privacy.scan_files(self.project)
            cats = [(f["category"], f["location"]) for f in rep["confirmed"]]
            self.assertIn(("sensitive_file", ".env"), cats)
            self.assertIn(("sensitive_file", "id_rsa"), cats)
            # Symlink target contents must NEVER be read
            self.assertNotIn("credential", {f["category"] for f in rep["confirmed"]})
            skipped_paths = {(s["path"], s["reason"]) for s in rep["coverage"]["skipped"]}
            self.assertIn((".env", "symlink"), skipped_paths)
            self.assertIn(("id_rsa", "symlink"), skipped_paths)

    def test_trailer_non_email_leaks_license_branch_name_and_allowed_domains_git_email(self):
        _init_clean_repo(self.project)
        (self.project / "mod.py").write_text("v = 1\n", encoding="utf-8")
        _git(self.project, "add", "mod.py")
        trailer_path = _synth_home_path("synthreporter")
        _git(
            self.project, "commit", "-m",
            f"Fix issue\n\nReported-by: Tester at {trailer_path} <noreply@local>",
        )
        ref_email = _synth_email("leakperson", "privatebox", "org")
        _git(self.project, "branch", f"{ref_email}/license")

        proc = _cli(self.project, "privacy", "gate", "--json")
        self.assertEqual(proc.returncode, 3)
        self.assertNotIn(trailer_path, proc.stdout)
        self.assertNotIn(ref_email, proc.stdout)
        rep = json.loads(proc.stdout)
        self.assertEqual(rep["decision"], "blocked-incident")
        cats = {f["category"] for f in rep["confirmed"]}
        self.assertIn("local_path", cats)
        self.assertIn("personal_email", cats)

        # Separate clean repo testing allowed_domains on Git author/committer emails
        corp_repo = self.project / "corp_sub"
        corp_repo.mkdir()
        _init_clean_repo(corp_repo)
        corp_domain = "allowed-corp" + ".org"
        corp_email = "dev" + "@" + corp_domain
        privacy.init_local_config(corp_repo)
        (corp_repo / ".star-code/privacy.json").write_text(json.dumps({
            "format": 1, "private_terms": [], "allowed_identities": [],
            "allowed_emails": [], "allowed_domains": [corp_domain],
        }), encoding="utf-8")
        _git(corp_repo, "config", "user.email", corp_email)
        (corp_repo / "ok.py").write_text("ok = True\n", encoding="utf-8")
        _git(corp_repo, "add", "ok.py")
        _git(
            corp_repo, "commit", "-m", "Allowed domain commit",
            env_extra={
                "GIT_AUTHOR_NAME": "Corp Dev",
                "GIT_AUTHOR_EMAIL": corp_email,
                "GIT_COMMITTER_NAME": "Corp Dev",
                "GIT_COMMITTER_EMAIL": corp_email,
            },
        )
        corp_proc = _cli(corp_repo, "privacy", "gate", "--json")
        self.assertEqual(corp_proc.returncode, 0, corp_proc.stdout + corp_proc.stderr)
        corp_rep = json.loads(corp_proc.stdout)
        self.assertEqual(corp_rep["decision"], "allowed")
        self.assertEqual(corp_rep["confirmed"], [])
        self.assertGreaterEqual(corp_rep["summary"]["benign"], 3)

    def test_scoped_privacy_gate_honors_project_root_disclosures(self):
        sub = self.project / "sub"
        sub.mkdir()
        press_email = _synth_email("press", "orgmail", "org")
        (sub / "contact.md").write_text(f"Contact: {press_email}\n", encoding="utf-8")

        initial = json.loads(_cli(self.project, "--scope", "sub", "privacy", "gate", "--no-git", "--destination", "press", "--json").stdout)
        self.assertEqual(initial["decision"], "blocked-incident")
        tag = initial["confirmed"][0]["redacted"]

        self.assertEqual(_cli(self.project, "workflow", "init", "--run-id", "d1", "--target", "app", "--revision", "r1", "--source-owner", "lead").returncode, 0)
        self.assertEqual(_cli(
            self.project, "workflow", "privacy-disclosure",
            "--decision", "Approve press contact on press page.",
            "--destination", "press", "--category", "personal_email",
            "--redacted", tag, "--location", "sub/contact.md",
        ).returncode, 0)

        root_gate = _cli(self.project, "privacy", "gate", "--no-git", "--destination", "press", "--json")
        scoped_gate = _cli(self.project, "--scope", "sub", "privacy", "gate", "--no-git", "--destination", "press", "--json")
        self.assertEqual(root_gate.returncode, 0, root_gate.stderr)
        self.assertEqual(scoped_gate.returncode, 0, scoped_gate.stderr)
        self.assertEqual(json.loads(scoped_gate.stdout)["decision"], "allowed")


class SecretAssignmentShapesTests(unittest.TestCase):
    """A password or key is found whatever the shape of its name: a prefixed variable name, or a
    quoted JSON, YAML or TOML key. Every value here is made up."""

    PASSWORD = "Tr0ub4dor" + "-Xq7-Lmn92"  # split so the project's own self-scan stays clean
    KEY = "a8f3k29dm10xqz7p4lw2vn6rb5tc8yh1"

    def _found(self, text):
        report = privacy.scan_text(text, label="sample")
        return [f for f in report["suspected"] if f["category"] == "suspected_secret"]

    def test_a_password_inside_a_json_key_and_value_pair_is_found(self):
        for text in (
            '{"password": "%s"}' % self.PASSWORD,
            '{\n  "database": {\n    "password": "%s"\n  }\n}' % self.PASSWORD,
            "{'password': '%s'}" % self.PASSWORD,
            '{"db_password":"%s","user":"app"}' % self.PASSWORD,
        ):
            with self.subTest(text=text):
                self.assertEqual(len(self._found(text)), 1)

    def test_an_api_key_whose_name_has_a_prefix_is_found(self):
        for text in (
            'MYAPP_API_KEY = "%s"' % self.KEY,
            "MYAPP_API_KEY=%s" % self.KEY,
            "export SERVICE_API_KEY=%s" % self.KEY,
            "db.password: %s" % self.PASSWORD,
            "x-api-key: %s" % self.KEY,
            "DB_PASSWORD=%s" % self.PASSWORD,
            '{"service_api_key": "%s"}' % self.KEY,
            "const stripeSecretKey = 1; STRIPE_SECRET_KEY='%s'" % self.KEY,
        ):
            with self.subTest(text=text):
                self.assertEqual(len(self._found(text)), 1)

    def test_names_that_only_contain_the_word_and_references_are_left_alone(self):
        for text in (
            'password_hash = "%s"' % self.KEY,
            'password_reset_url: "%s"' % self.KEY,
            'mypassword_field = "%s"' % self.KEY,
            '{"password": "${DB_PASSWORD}"}',
            "MYAPP_API_KEY=$MYAPP_API_KEY_FROM_THE_VAULT",
            'MYAPP_API_KEY = os.environ["MYAPP_API_KEY"]',
            '{"password": "changeme"}',
            "api_key = get_api_key_from_the_vault()",
            "self.add_password = self.passwd.add_password",
            "MYAPP_API_KEY = settings.secrets.myapp_api_key",
        ):
            with self.subTest(text=text):
                self.assertEqual(self._found(text), [])

    def test_the_review_and_redaction_see_the_same_shapes(self):
        text = 'MYAPP_API_KEY = "%s"\n{"password": "%s"}\n' % (self.KEY, self.PASSWORD)
        cleaned = privacy._scrub_suspected_secrets(text)
        self.assertNotIn(self.KEY, cleaned)
        self.assertNotIn(self.PASSWORD, cleaned)
        self.assertIn("MYAPP_API_KEY", cleaned)
        self.assertIn('"password"', cleaned)


class FalseAlarmsFromABigProjectTests(unittest.TestCase):
    """Field data from a read-only audit of a large game project: the gate held every push on four things that were
    not leaks. Each test keeps the real leak next to the false alarm, so the fix can't hide one."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="priv-", dir=ROOT / "tests")
        self.addCleanup(self._tmp.cleanup)
        self.project = Path(self._tmp.name)
        _init_clean_repo(self.project)

    def gate(self, **kwargs):
        return privacy.gate_publication(self.project, **kwargs)

    def commit(self, message="work", **env):
        _git(self.project, "add", "-A")
        _git(self.project, "commit", "-q", "-m", message, env_extra=env or None)

    def test_files_git_ignores_are_not_checked_but_tracked_ones_are(self):
        (self.project / ".gitignore").write_text("build/\n*.log\n", encoding="utf-8")
        (self.project / "app.py").write_text("x = 1\n", encoding="utf-8")
        self.commit()
        (self.project / "build").mkdir()
        for index in range(5):
            (self.project / "build" / f"obj{index}.d").write_text(_synth_home_path() + "\n", encoding="utf-8")
        (self.project / "run.log").write_text(_synth_home_path() + "\n", encoding="utf-8")
        report = self.gate()
        self.assertEqual(report["decision"], "allowed", report["confirmed"])
        skipped = [item for item in report["coverage"]["skipped"] if item["path"] == "git-ignored"]
        self.assertEqual(len(skipped), 1)
        self.assertIn("2 files and folders that Git ignores", skipped[0]["reason"])
        # A plain scan still reads them, and a tracked file with the same text is still caught.
        self.assertTrue(privacy.scan_files(self.project)["confirmed"])
        (self.project / "notes.txt").write_text(_synth_home_path() + "\n", encoding="utf-8")
        self.assertEqual(self.gate()["decision"], "blocked-incident")
        # So is a file Git tracks even though .gitignore now matches it.
        (self.project / "notes.txt").unlink()
        (self.project / "build" / "kept.txt").write_text(_synth_home_path() + "\n", encoding="utf-8")
        _git(self.project, "add", "-f", "build/kept.txt")
        self.assertEqual(self.gate()["decision"], "blocked-incident")

    def test_images_at_a_screen_scale_are_not_email_addresses(self):
        assets = self.project / "Assets.xcassets" / "AppIcon.appiconset"
        assets.mkdir(parents=True)
        names = [stem + "@" + scale for stem, scale in (("icon", "2x.png"), ("AppIcon-60", "3x.png"), ("logo", "1.5x~ipad.jpg"),
                                                          ("badge", "2x-dark.webp"), ("icon", "3x.pdf"))]
        for name in names:
            (assets / name).write_bytes(b"\x89PNG\x00")
        (assets / "Contents.json").write_text(json.dumps({"images": [{"filename": n} for n in names]}), encoding="utf-8")
        self.commit()
        self.assertEqual(self.gate()["decision"], "allowed", self.gate()["confirmed"])
        # A real address that only looks a little like one is still caught.
        for line in (_synth_email("jane", "2xample", "com"), _synth_email("me", "3x", "org")):
            with self.subTest(line=line):
                self.assertTrue(privacy.scan_text(line, label="t")["confirmed"])

    def test_service_identities_in_history_are_not_people(self):
        (self.project / "a.txt").write_text("1\n", encoding="utf-8")
        self.commit("web merge", GIT_COMMITTER_NAME="GitHub", GIT_COMMITTER_EMAIL="noreply@" + "github.com")
        (self.project / "a.txt").write_text("2\n", encoding="utf-8")
        self.commit("ci", GIT_AUTHOR_NAME="GitHub Action", GIT_AUTHOR_EMAIL="action@" + "github.com",
                    GIT_COMMITTER_NAME="github-actions[bot]",
                    GIT_COMMITTER_EMAIL="41898282+github-actions[bot]@users.noreply." + "github.com")
        (self.project / "a.txt").write_text("3\n", encoding="utf-8")
        self.commit("fix\n\nCo-Authored-By: An Assistant <noreply@" + "assistant-vendor.com>\n"
                    "Co-Authored-By: renovate[bot] <bot@" + "renovateapp.com>")
        report = self.gate()
        self.assertEqual(report["decision"], "allowed", report["confirmed"])
        # A person's address in the same places is still caught.
        (self.project / "a.txt").write_text("4\n", encoding="utf-8")
        self.commit("pair\n\nCo-Authored-By: Real Person <" + _synth_email("real", "privatebox", "net") + ">")
        self.assertEqual(self.gate()["decision"], "blocked-incident")

    def test_a_big_history_is_read_commit_by_commit_and_a_big_file_in_pieces(self):
        with mock.patch.object(privacy, "MAX_SCAN_BYTES", 2048):
            for index in range(6):
                (self.project / f"gen{index}.txt").write_text("".join(f"line {n}\n" for n in range(400)),
                                                             encoding="utf-8")
                self.commit(f"generated {index}")
            report = self.gate()
            self.assertEqual(report["decision"], "allowed", report["coverage"]["unavailable"])
            # A leak deep inside a big file in an old commit is found, though the file is far over the piece size.
            big = "".join(f"row {n}\n" for n in range(2000)) + "key = " + _synth_token() + "\n"
            (self.project / "data.txt").write_text(big, encoding="utf-8")
            self.commit("big")
            (self.project / "data.txt").unlink()
            self.commit("remove big")
            self.assertEqual(self.gate()["decision"], "blocked-incident")

    def test_one_commit_too_big_to_read_is_named_and_the_hold_stays(self):
        (self.project / "huge.txt").write_text("x\n" * 5000, encoding="utf-8")
        self.commit("vendored")
        with mock.patch.object(privacy, "MAX_COMMIT_DIFF_BYTES", 1024):
            report = self.gate()
        self.assertEqual(report["decision"], "held")
        reason = report["coverage"]["unavailable"][0]["reason"]
        self.assertIn("git show --stat", reason)
        self.assertIn("not checked", reason)


class ThreeFoundationParityTests(unittest.TestCase):
    def test_canonical_single_source_and_first_load_order_across_all_adapters_and_modes(self):
        expected = ("code-privacy", "code-bounds", "plain-english")
        registry = json.loads((ROOT / "shared/commands.json").read_text(encoding="utf-8"))
        self.assertEqual(tuple(registry["foundations"]), expected)
        self.assertEqual(starcode.FOUNDATIONS, expected)
        self.assertEqual(adapter_common.foundations_for(ROOT), expected)
        self.assertEqual(tuple(workflow.FOUNDATIONS), expected)

        handoff_schema = json.loads((ROOT / "shared/handoff.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(tuple(handoff_schema["properties"]["foundations"]["const"]), expected)
        self.assertEqual(handoff_schema["properties"]["skill_version"]["const"], registry["version"])
        self.assertIn("code-privacy", handoff_schema["properties"]["skill"]["enum"])
        self.assertEqual(len(handoff_schema["properties"]["skill"]["enum"]), 11)

        startup_targets = {
            "antigravity": ".agents/plugins/star-code/rules/AGENTS.md",
            "claude": ".claude/rules/star-code.md",
            "chatgpt": "AGENTS.md",
            "opencode": "AGENTS.md",
            "manual": "star-code/START.md",
        }
        for include_onboarding in (True, False):
            for adapter, target in ((n, t) for n, t in startup_targets.items() if n in platforms.adapters()):
                with self.subTest(adapter=adapter, include_onboarding=include_onboarding):
                    files = importlib.import_module("adapters." + adapter).render(
                        ROOT, include_onboarding=include_onboarding
                    )
                    text = files[target].decode("utf-8")
                    pos_priv = text.index("# Code Privacy")
                    pos_bounds = text.index("# Code Bounds")
                    pos_plain = text.index("# Plain English")
                    self.assertLess(pos_priv, pos_bounds)
                    self.assertLess(pos_bounds, pos_plain)
                    self.assertTrue(any(p.endswith("shared/privacy.py") for p in files))
                    self.assertTrue(any(p.endswith("skills/code-privacy/SKILL.md") for p in files))
                    self.assertTrue(any(p.endswith("skills/code-privacy/references/publication-gate.md") for p in files))
                    self.assertTrue(any(p.endswith("skills/code-privacy/references/incident-response.md") for p in files))

                    if adapter == "claude":
                        acct = files["star-code-import/project-instructions.txt"].decode("utf-8")
                        self.assertLess(acct.index("# Code Privacy"), acct.index("# Code Bounds"))
                        self.assertLess(acct.index("# Code Bounds"), acct.index("# Plain English"))
                        if include_onboarding:
                            self.assertLess(acct.index("# Code Privacy"), acct.index("star-code:cross-code"))
                        self.assertIn("star-code:code-privacy", acct)
                        with ZipFile(io.BytesIO(files["star-code-import/star-code.zip"])) as zf:
                            self.assertIn("skills/code-privacy/SKILL.md", zf.namelist())
                            self.assertIn("commands/privacy.md", zf.namelist())
                            self.assertIn("shared/privacy.py", zf.namelist())
                    if adapter == "opencode":
                        self.assertIn("code-privacy first", text)
                        cmd = files[".opencode/commands/star-privacy.md"].decode("utf-8")
                        self.assertIn("Apply code-privacy, code-bounds and plain-english", cmd)


class WorkflowPrivacyHandshakeAndIncidentTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="wfpriv-", dir=ROOT / "tests")
        self.addCleanup(self._tmp.cleanup)
        self.project = Path(self._tmp.name)
        workflow.run(self.project, "init", dict(
            run_id="r1", target="demo", revision="rev-1", source_owner="lead"
        ))

    def snap(self):
        return workflow.run(self.project, "status")

    def apply(self, kind, **fields):
        return workflow.run(
            self.project, "apply",
            dict(kind=kind, expected_sequence=self.snap()["sequence"], **fields),
        )["result"]

    def admit(self, **fields):
        base = dict(
            run_id="r1", target="demo", revision="rev-1",
            generation=self.snap()["approval"]["generation"] if self.snap()["approval"] else 0,
            instruction="rules-v03", task="t1", owner="w1",
            action="write", path="src/a.py", controls=True, contained=True,
        )
        return workflow.run(self.project, "admit", {**base, **fields})

    def test_worker_handshake_required_including_legacy_v02_db_and_policy_change(self):
        digest = self.snap()["privacy"]["policy_digest"]
        self.assertEqual(digest, privacy.policy_digest())
        self.apply("grant", target="demo", revision="rev-1", source="owner",
                   decision="Allow safe tasks", instruction="rules-v03",
                   tasks=["t1", "t2"], roots=["src"], actions=["read", "write"])

        with self.assertRaisesRegex(ValueError, "Code Privacy initialization"):
            self.apply("task", generation=1, id="t1", owner="w1", roots=["src/a"], actions=["write"])
        self.assertEqual(self.admit(owner="w1")["decision"], "held")

        with self.assertRaisesRegex(ValueError, "policy digest"):
            self.apply("privacy-init", owner="w1", policy_digest="stale-digest")

        self.apply("privacy-init", owner="w1", policy_digest=digest)
        self.apply("task", generation=1, id="t1", owner="w1", roots=["src/a"], actions=["write"])
        self.assertEqual(self.admit(owner="w1", path="src/a/app.py")["decision"], "allowed")

        self.apply("privacy-init", owner="lead", policy_digest="policy-digest-v2", update_policy=True)
        self.assertEqual(self.admit(owner="w1", path="src/a/app.py", generation=1)["decision"], "held")
        self.assertEqual(self.admit(owner="w1", path="src/a/app.py", generation=2)["decision"], "held")

        self.apply("privacy-init", owner="w1", policy_digest="policy-digest-v2")
        self.assertEqual(self.admit(owner="w1", path="src/a/app.py", generation=2)["decision"], "allowed")

        # Legacy v0.2 DB lacking 'privacy' key still requires privacy-init under v0.3
        legacy_dir = self.project / "legacy"
        legacy_dir.mkdir()
        workflow.run(legacy_dir, "init", dict(run_id="old", target="demo", revision="rev-1", source_owner="lead"))
        db = legacy_dir / ".star-code/workflow.sqlite3"
        from contextlib import closing
        with closing(sqlite3.connect(str(db))) as conn, conn:
            body = json.loads(conn.execute("SELECT body FROM workflow WHERE id = 1").fetchone()[0])
            body.pop("privacy", None)
            body.pop("maps", None)
            conn.execute("UPDATE workflow SET body = ? WHERE id = 1", (json.dumps(body),))
        workflow.run(legacy_dir, "apply", dict(
            kind="grant", expected_sequence=0, target="demo", revision="rev-1", source="owner",
            decision="Legacy grant", instruction="rules-v2", tasks=["t1"], roots=["src"], actions=["read"],
        ))
        with self.assertRaisesRegex(ValueError, "Code Privacy initialization"):
            workflow.run(legacy_dir, "apply", dict(
                kind="task", expected_sequence=1, generation=1, id="t1", owner="w1", roots=["src"], actions=["read"],
            ))

    def test_confirmed_incident_blocks_evidence_multi_incidents_and_strict_incident_assessment(self):
        digest = self.snap()["privacy"]["policy_digest"]
        for worker in ("w1", "w2", "late-worker"):
            self.apply("privacy-init", owner=worker, policy_digest=digest)
        self.apply("grant", target="demo", revision="rev-1", source="owner",
                   decision="Unattended safe tasks", instruction="rules-v03",
                   tasks=["t1", "t2", "t3"], roots=["src"], actions=["read", "write"],
                   unattended=True, until="tasks-complete")
        self.apply("task", generation=1, id="t1", owner="w1", roots=["src/a"], actions=["read", "write"])
        self.apply("task", generation=1, id="t2", owner="w2", roots=["src/b"], actions=["read", "write"])
        self.apply("criterion", revision="rev-1", id="c1", expectation="Works", method="executed", owner="w1", paths=["src"])

        # Journal rejects raw sensitive values in summary AND reporter AND configured private_terms!
        privacy.init_local_config(self.project)
        (self.project / ".star-code/privacy.json").write_text(json.dumps({
            "format": 1, "private_terms": ["SecretJournalName"],
            "allowed_identities": [], "allowed_emails": [], "allowed_domains": [],
        }), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "redacted summaries"):
            self.apply("privacy-incident", category="personal_email", scope="src/a/x.py",
                       exposure="current", summary=f"Leaked {_synth_email('bob', 'privatebox', 'org')}")
        with self.assertRaisesRegex(ValueError, "redacted summaries"):
            self.apply("privacy-incident", category="personal_email", scope="src/a/x.py",
                       exposure="current", summary="Redacted", reporter=_synth_email("rep", "privatebox", "org"))
        with self.assertRaisesRegex(ValueError, "redacted summaries"):
            self.apply("privacy-incident", category="private_term", scope="src/a/x.py",
                       exposure="current", summary="Found SecretJournalName in file")

        # Record TWO distinct active incidents -> second must NOT overwrite or drop the first!
        inc1 = self.apply(
            "privacy-incident", category="personal_email", scope="src/a/x.py",
            exposure="current", summary="Confirmed [REDACTED:personal_email:deadbeef] in src/a/x.py.",
        )
        inc2 = self.apply(
            "privacy-incident", category="credential", scope="src/b/y.py",
            exposure="current", summary="Confirmed [REDACTED:credential:cafebabe] in src/b/y.py.",
        )
        self.assertTrue(inc1["notify_owner"])
        self.assertTrue(inc2["notify_owner"])
        self.assertEqual(inc2["active_count"], 2)
        # Duplicate of inc1 does NOT re-notify
        dup1 = self.apply(
            "privacy-incident", category="personal_email", scope="src/a/x.py",
            exposure="current", summary="Confirmed [REDACTED:personal_email:deadbeef] in src/a/x.py.",
        )
        self.assertFalse(dup1["notify_owner"])

        # All evidence mutations (check, revision, signoff) are BLOCKED during an active privacy incident!
        with self.assertRaisesRegex(ValueError, "Code Privacy incident"):
            self.apply("revision", revision="rev-1", next_revision="rev-2", source_owner="lead", changed_paths=[])
        with self.assertRaisesRegex(ValueError, "Code Privacy incident"):
            self.apply("check", revision="rev-1", id="chk1", criterion="c1", source="executed",
                       outcome="passed", observer="rev", procedure="run", observation="ok", limits=[], exit_code=0)

        # Strict incident_assessment rules: requires supervised=True, fresh generation, within roots, never .star-code/privacy.json!
        cur_gen = self.snap()["approval"]["generation"]
        self.assertEqual(
            self.admit(task="t1", owner="w1", action="read", path="src/a/x.py",
                       generation=cur_gen, incident_assessment=True, supervised=False)["decision"],
            "held",
        )
        self.assertEqual(
            self.admit(task="t1", owner="w1", action="read", path="src/a/x.py",
                       generation=1, incident_assessment=True, supervised=True)["decision"],
            "held",
        )
        self.assertEqual(
            self.admit(task="t1", owner="w1", action="read", path=".star-code/privacy.json",
                       generation=cur_gen, incident_assessment=True, supervised=True)["decision"],
            "held",
        )
        self.assertEqual(
            self.admit(task="t1", owner="w1", action="read", path="outside/secret.py",
                       generation=cur_gen, incident_assessment=True, supervised=True)["decision"],
            "held",
        )
        self.assertEqual(
            self.admit(task="t1", owner="w1", action="read", path="src/a/x.py",
                       generation=cur_gen, incident_assessment=True, supervised=True)["decision"],
            "allowed",
        )

        # Morning surfaces BOTH active incidents
        morn = workflow.run(self.project, "morning")
        self.assertEqual(morn["scope_status"], "privacy-paused")
        self.assertEqual(len(morn["privacy_incidents"]), 2)

        # Ambiguous resolve without incident_id / all_incidents fails when 2 are active
        with self.assertRaisesRegex(ValueError, "Multiple active privacy incidents"):
            self.apply("privacy-resolve", source="owner", decision="Fixed one", remediation="Cleaned", resume=True)

        # Resolving only inc1 keeps project PAUSED until inc2 is also resolved!
        part = self.apply(
            "privacy-resolve", source="owner", decision="Fixed inc1",
            remediation="Cleaned src/a/x.py", incident_id=inc1["incident_id"], resume=True,
        )
        self.assertEqual(part["status"], "partially-resolved")
        self.assertFalse(part["resumed"])
        self.assertEqual(part["remaining_active"], [inc2["incident_id"]])
        self.assertEqual(self.admit(task="t2", owner="w2", path="src/b/y.py", generation=part["generation"])["decision"], "held")

        # Resolving inc2 WITH resume=True finally resumes work with a fresh generation
        done = self.apply(
            "privacy-resolve", source="owner", decision="Fixed inc2 and verified gate; resume.",
            remediation="Rotated token and re-ran privacy gate.", incident_id=inc2["incident_id"], resume=True,
        )
        self.assertEqual(done["status"], "resolved")
        self.assertTrue(done["resumed"])
        self.assertEqual(self.admit(task="t2", owner="w2", path="src/b/y.py", generation=done["generation"])["decision"], "allowed")

    def test_explicit_destination_disclosure_requires_exact_redacted_fingerprint_and_supports_revoke(self):
        press_email = _synth_email("press", "orgmail", "org")
        other_email = _synth_email("private-dev", "homebox", "net")
        (self.project / "contact.md").write_text(f"Press: {press_email}\n", encoding="utf-8")

        blocked = privacy.gate_publication(self.project, check_git=False, destination="press-page")
        self.assertEqual(blocked["decision"], "blocked-incident")
        press_tag = blocked["confirmed"][0]["redacted"]

        # Record owner disclosure bound to exact redacted fingerprint for press-page
        self.apply("privacy-disclosure", source="owner",
                   decision="Publish press email on press-page only.",
                   destination="press-page", category="personal_email", redacted=press_tag, location="contact.md")
        disclosures = self.snap()["privacy"]["disclosures"]

        # Exact destination + exact redacted email passes
        allowed = privacy.gate_publication(
            self.project, check_git=False, destination="press-page", disclosures=disclosures
        )
        self.assertEqual(allowed["decision"], "allowed")
        self.assertEqual(len(allowed["approved_disclosures"]), 1)

        # Adding a SECOND unrelated email in the same category MUST STILL BE BLOCKED!
        (self.project / "other.md").write_text(f"Private: {other_email}\n", encoding="utf-8")
        second_blocked = privacy.gate_publication(
            self.project, check_git=False, destination="press-page", disclosures=disclosures
        )
        self.assertEqual(second_blocked["decision"], "blocked-incident")
        self.assertEqual(len(second_blocked["confirmed"]), 1)
        (self.project / "other.md").unlink()

        # Different destination is STILL blocked
        other_dest = privacy.gate_publication(
            self.project, check_git=False, destination="release-notes", disclosures=disclosures
        )
        self.assertEqual(other_dest["decision"], "blocked-incident")

        # Revoking disclosure re-blocks press-page
        self.apply("privacy-disclosure-revoke", source="owner",
                   decision="Revoke press email disclosure.", destination="press-page", redacted=press_tag)
        after_revoke = privacy.gate_publication(
            self.project, check_git=False, destination="press-page",
            disclosures=self.snap()["privacy"]["disclosures"],
        )
        self.assertEqual(after_revoke["decision"], "blocked-incident")

    def test_concurrent_workers_preserve_atomic_sequence(self):
        digest = self.snap()["privacy"]["policy_digest"]
        seq = self.snap()["sequence"]

        def init_worker(worker_id: str) -> str:
            try:
                workflow.run(self.project, "apply", {
                    "kind": "privacy-init", "expected_sequence": seq,
                    "owner": worker_id, "policy_digest": digest,
                })
                return "committed"
            except ValueError:
                return "stale"

        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(init_worker, ["w-a", "w-b"]))
        self.assertCountEqual(outcomes, ["committed", "stale"])


class DefaultMapsAndTransparencyAuditTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="maps-", dir=ROOT / "tests")
        self.addCleanup(self._tmp.cleanup)
        self.project = Path(self._tmp.name)

    def test_maps_enabled_by_default_no_extra_onboarding_question_and_opt_out_preserves_existing_maps(self):
        form = json.loads(_cli(self.project, "start", "Build a note app", "--form").stdout)
        self.assertEqual(len(form["questions"]), 3)
        self.assertTrue(form["maps_enabled"])
        self.assertEqual(form["foundations"], ["code-privacy", "code-bounds", "plain-english"])
        self.assertEqual(list(self.project.iterdir()), [])

        api_map = self.project / "API_MAP.md"
        code_map = self.project / "CODE_MAP.md"
        api_map.write_text("# My Existing API Map\n", encoding="utf-8")
        code_map.write_text("# My Existing Code Map\n", encoding="utf-8")

        self.assertEqual(_cli(self.project, "ask", "Inspect my project").returncode, 0)
        self.assertEqual(api_map.read_text(encoding="utf-8"), "# My Existing API Map\n")
        self.assertEqual(code_map.read_text(encoding="utf-8"), "# My Existing Code Map\n")

        save = _cli(self.project, "start", "--maps", "off", "--save")
        self.assertEqual(save.returncode, 0, save.stderr)
        profile = json.loads(_cli(self.project, "profile").stdout)
        self.assertEqual(profile["maps"], "off")
        ask_out = _cli(self.project, "ask", "Check next step").stdout
        self.assertIn("Code Privacy, Code Bounds and Plain English are active.", ask_out)
        self.assertIn("disabled for this project", ask_out)
        self.assertEqual(api_map.read_text(encoding="utf-8"), "# My Existing API Map\n")
        self.assertEqual(code_map.read_text(encoding="utf-8"), "# My Existing Code Map\n")

        self.assertEqual(_cli(self.project, "workflow", "init", "--run-id", "m1", "--target", "app", "--revision", "r1", "--source-owner", "lead").returncode, 0)
        snap = json.loads(_cli(self.project, "workflow", "status").stdout)
        self.assertTrue(snap["maps"]["enabled"])
        self.assertEqual(_cli(self.project, "workflow", "map-config", "--writer", "mapper-1").returncode, 0)
        self.assertEqual(_cli(self.project, "workflow", "map-config", "--enabled", "off", "--decision", "User disabled maps for this repo.").returncode, 0)
        snap2 = json.loads(_cli(self.project, "workflow", "status").stdout)
        self.assertFalse(snap2["maps"]["enabled"])
        self.assertEqual(snap2["maps"]["writer"], "mapper-1")

    def test_star_code_own_maps_privacy_doc_and_self_scan_pass_cleanly(self):
        for name in ("API_MAP.md", "CODE_MAP.md", "PRIVACY.md"):
            path = ROOT / name
            self.assertTrue(path.is_file(), f"Missing canonical root document: {name}")
            text = path.read_text(encoding="utf-8")
            rep = privacy.scan_text(text, label=name)
            self.assertEqual(rep["confirmed"], [], f"Privacy hit in {name}: {rep['confirmed']}")
            for link in re.findall(r"\]\(([^)#\s]+)\)", text):
                if "://" in link:
                    continue
                self.assertTrue((ROOT / link).exists(), f"Broken link {link!r} in {name}")

        code_map = (ROOT / "CODE_MAP.md").read_text(encoding="utf-8")
        api_map = (ROOT / "API_MAP.md").read_text(encoding="utf-8")
        for sym in (
            "policy_digest", "load_private_config", "init_local_config", "redact_value",
            "contains_raw_sensitive", "check_sensitive_filename", "scan_text", "scan_files",
            "scan_staged", "scan_git", "scan_archive", "gate_publication",
        ):
            self.assertIn(sym, api_map)
            self.assertTrue(hasattr(privacy, sym), f"Missing symbol shared.privacy.{sym}")
        for rel in (
            "starcode.py", "install.py", "pack.py", "shared/privacy.py",
            "shared/workflow.py", "shared/authority.py", "shared/evidence.py",
            "shared/releases.py", "shared/commands.json", "adapters/common.py",
            "tools/stage_testing_site.py", "tools/test_stage_testing_site.py",
            ".github/workflows/pages.yml",
        ):
            self.assertIn(rel, code_map)
            if not platforms.RELEASE_PACKAGE or not rel.startswith(("tools/", ".github/")):
                self.assertTrue((ROOT / rel).is_file(), rel)

        # Self-scan Star Code's own files and Git history (skipping tests/ temp dirs via scope/files).
        # A fresh clone may have no git name or email set; give the check a synthetic safe one for this run
        # only (git's own GIT_CONFIG_* variables), so the scan tests the files and history, not this machine.
        identity = {"GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "Star Code",
                    "GIT_CONFIG_KEY_1": "user.email", "GIT_CONFIG_VALUE_1": "noreply@local"}
        with mock.patch.dict(os.environ, identity):
            self_rep = privacy.gate_publication(ROOT, check_files=True, check_git=True)
        self.assertEqual(self_rep["confirmed"], [], f"Self-scan confirmed hits: {self_rep['confirmed']}")
        self.assertEqual(self_rep["suspected"], [], f"Self-scan suspected hits: {self_rep['suspected']}")
        self.assertEqual(self_rep["decision"], "allowed")

    def test_release_downgrade_discloses_pre_v03_privacy_gap_blocks_active_incident_and_preserves_privacy_json(self):
        entry_v021 = {
            "version": "0.2.1",
            "min_python": "3.9",
            "adapters": ["manual"],
            "schema_version": 1,
            "known_limitations": [],
        }
        notes = releases._known_limitations(entry_v021)
        self.assertIn(releases.PRE_V03_PRIVACY_NOTE, notes)

        privacy.init_local_config(self.project)
        state = releases._project_data_state(self.project)
        self.assertTrue(state["has_privacy_config"])
        self.assertIn("privacy_config", state["digests"])
        self.assertFalse(state["has_active_privacy_incident"])

        # Active privacy incident blocks downgrading to pre-v0.3 release!
        workflow.run(self.project, "init", dict(run_id="r1", target="app", revision="rev1", source_owner="lead"))
        workflow.run(self.project, "apply", dict(
            kind="privacy-incident", expected_sequence=0, category="credential",
            scope="src/a.py", exposure="current", summary="Confirmed [REDACTED:credential:12345678].",
        ))
        inc_state = releases._project_data_state(self.project)
        self.assertTrue(inc_state["has_active_privacy_incident"])
        ok, reasons = releases._check_compatibility(entry_v021, "manual", inc_state)
        self.assertFalse(ok)
        self.assertTrue(any("Code Privacy incident" in r for r in reasons))

load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
