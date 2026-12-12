"""Offline verification suite for three-channel GitHub Pages staging."""

from __future__ import annotations

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import stage_testing_site as stager


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        return

# The markers coding apps set for the commands they run (shared/detect.py). The install under test must not see them.
APP_MARKERS = {"CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CODEX_SANDBOX",
               "CODEX_CI", "ANTIGRAVITY_AGENT", "ANTIGRAVITY_PROJECT_ID", "OPENCODE", "OPENCODE_PID",
               "OPENCODE_BIN_PATH", "OPENCODE_SERVER", "OPENCODE_CLIENT"}


def _extract_git_ref(ref: str, destination: Path) -> bool:
    check = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", ref],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if check.returncode != 0:
        return False
    archive = subprocess.run(
        ["git", "archive", "--format=tar", ref],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive.stdout), mode="r:") as bundle:
        extract_kwargs = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
        bundle.extractall(destination, **extract_kwargs)
    return True


def _extract_python_snippet(command: str) -> str:
    prefix = 'PYTHON -I -B -c "'
    suffix = '" ADAPTER'
    if not command.startswith(prefix) or not command.endswith(suffix):
        raise AssertionError("Unexpected install.txt command envelope")
    return command[len(prefix):-len(suffix)]


def _rewrite_docs_to_stable(docs_dir: Path, *, keep_top_for_testing: bool = False) -> None:
    """Normalize a channel docs copy into a valid Stable (or Testing-ready) docs directory."""
    site_root = stager.SITE_ROOT
    exp_root = f"{site_root}experimental/"
    test_root = f"{site_root}testing/"

    bundle_bytes = (docs_dir / "star-code-beta.zip").read_bytes()
    bundle_sha = stager.digest(bundle_bytes)
    bundle_len = len(bundle_bytes)

    helper_path = docs_dir / "install-star-code.py"
    old_helper_raw = helper_path.read_bytes()
    old_helper_len = len(old_helper_raw)
    old_helper_sha = stager.digest(old_helper_raw)
    helper_text = old_helper_raw.decode("utf-8")
    for ch_prefix in (exp_root, test_root):
        helper_text = helper_text.replace(ch_prefix, site_root)
    new_helper_raw = helper_text.encode("utf-8")
    new_helper_len = len(new_helper_raw)
    new_helper_sha = stager.digest(new_helper_raw)
    helper_path.write_bytes(new_helper_raw)

    recipe_path = docs_dir / "install.txt"
    recipe = json.loads(recipe_path.read_text(encoding="utf-8"))
    if isinstance(recipe.get("package"), dict):
        recipe["package"]["url"] = site_root + "star-code-beta.zip"
        recipe["package"]["sha256"] = bundle_sha
        recipe["package"]["bytes"] = bundle_len
        if not keep_top_for_testing:
            recipe["package"]["version"] = str(recipe["package"].get("version", "v0.3")).replace("-experimental", "")
    if isinstance(recipe.get("helper"), dict):
        recipe["helper"]["url"] = site_root + "install-star-code.py"
        recipe["helper"]["sha256"] = new_helper_sha
    cmd = str(recipe.get("command") or "")
    for ch_prefix in (exp_root, test_root):
        cmd = cmd.replace(ch_prefix, site_root)
    cmd = cmd.replace(f"response.read({old_helper_len + 1})", f"response.read({new_helper_len + 1})")
    cmd = cmd.replace(f"len(data) != {old_helper_len}", f"len(data) != {new_helper_len}")
    cmd = cmd.replace(old_helper_sha, new_helper_sha)
    recipe["command"] = cmd
    recipe_path.write_bytes((json.dumps(recipe, indent=2) + "\n").encode("utf-8"))

    prompt_path = docs_dir / "install-prompt.txt"
    prompt_path.write_text(
        f"Install Star Code in this project using the official setup at {site_root}install.txt",
        encoding="utf-8",
    )

    catalog_path = docs_dir / "releases.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    non_exp = [
        dict(entry)
        for entry in catalog.get("releases", [])
        if entry.get("channel") != "experimental" and "/experimental/" not in str(entry.get("url", ""))
    ]
    if keep_top_for_testing or not non_exp:
        top_entry = dict((catalog.get("releases") or [{}])[0])
        top_entry["channel"] = "prerelease" if keep_top_for_testing else "release"
        top_entry["url"] = site_root + "star-code-beta.zip"
        top_entry["sha256"] = bundle_sha
        top_entry["bytes"] = bundle_len
        if not keep_top_for_testing:
            ver_clean = str(top_entry.get("version", "0.3.0")).split("-")[0]
            top_entry["version"] = ver_clean
            top_entry["display_version"] = f"v{ver_clean}"
            top_entry["tag"] = f"v{ver_clean}"
        catalog["releases"] = [top_entry, *non_exp]
    else:
        catalog["releases"] = non_exp
    top = catalog["releases"][0]
    catalog["latest"] = top.get("display_version") or top.get("version")
    catalog_path.write_bytes((json.dumps(catalog, indent=2) + "\n").encode("utf-8"))

    stable_bar = stager._channel_bar_html(
        "stable",
        testing_segment="testing",
        experimental_segment="experimental",
    )
    banner_re = re.compile(
        r'\n?\s*<div class="preview-banner[^"]*"[^>]*>\s*<div class="shell preview-banner-inner">.*?</div>\s*</div>',
        re.S,
    )
    for html_name in ("index.html", "code.html"):
        html_path = docs_dir / html_name
        page = html_path.read_text(encoding="utf-8")
        for ch_prefix in (exp_root, test_root):
            page = page.replace(ch_prefix, site_root)
        page = banner_re.sub("", page)
        if stager.CHANNEL_BAR_RE.search(page):
            page = stager.CHANNEL_BAR_RE.sub(stable_bar, page, count=1)
        html_path.write_text(page, encoding="utf-8")


def _mock_stable_checkout(base: Path, source_root: Path) -> Path:
    dest = base / "mock-stable"
    shutil.copytree(source_root / "docs", dest / "docs")
    _rewrite_docs_to_stable(dest / "docs", keep_top_for_testing=False)
    return dest


def _mock_testing_checkout(base: Path, source_root: Path) -> Path:
    dest = base / "mock-testing"
    shutil.copytree(source_root / "docs", dest / "docs")
    _rewrite_docs_to_stable(dest / "docs", keep_top_for_testing=True)
    return dest


def _mock_experimental_checkout(base: Path, source_root: Path) -> Path:
    """Create a synthetic Experimental checkout when the branch does not exist yet."""
    dest = base / "mock-experimental"
    shutil.copytree(source_root / "docs", dest / "docs")
    index_path = dest / "docs" / "index.html"
    index_text = index_path.read_text(encoding="utf-8")
    if stager.EXPERIMENTAL_BRANCH_URL not in index_text:
        index_text = index_text.replace(
            f'href="{stager.REPOSITORY}"',
            f'href="{stager.EXPERIMENTAL_BRANCH_URL}"',
            1,
        )
        index_path.write_text(index_text, encoding="utf-8")
    return dest


def _is_experimental_checkout(root: Path) -> bool:
    catalog_path = root / "docs" / "releases.json"
    if not catalog_path.is_file():
        return False
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    return any(
        e.get("channel") == "experimental" or "/experimental/" in str(e.get("url", ""))
        for e in catalog.get("releases", [])
    )


def _resolve_channel_sources(base: Path) -> tuple[Path, Path, Path]:
    main_src = base / "main-ref"
    if not _extract_git_ref("main", main_src):
        main_src = _mock_stable_checkout(base, ROOT) if _is_experimental_checkout(ROOT) else ROOT
    test_src = base / "testing-ref"
    if not _extract_git_ref("Testing", test_src):
        test_src = _mock_testing_checkout(base, ROOT) if _is_experimental_checkout(ROOT) else main_src
    exp_src = base / "experimental-ref"
    if not _extract_git_ref("Experimental", exp_src):
        exp_src = ROOT if _is_experimental_checkout(ROOT) else _mock_experimental_checkout(base, main_src)
    return main_src, test_src, exp_src


class TestStageThreeChannels(unittest.TestCase):
    def test_main_only_staging(self):
        with tempfile.TemporaryDirectory(prefix="star-code-pages-main-") as tmp:
            base = Path(tmp)
            main_src, _, _ = _resolve_channel_sources(base)
            out = base / "_site"
            summary = stager.stage_site(main_src, None, out)
            self.assertFalse(summary["testing_staged"])
            self.assertFalse(summary["experimental_staged"])
            self.assertTrue((out / ".nojekyll").is_file())
            self.assertTrue((out / "index.html").is_file())
            self.assertFalse((out / "testing").exists())
            self.assertFalse((out / "experimental").exists())

    def test_rejects_experimental_catalog_as_stable_root(self):
        with tempfile.TemporaryDirectory(prefix="star-code-pages-guard-") as tmp:
            base = Path(tmp)
            _, _, exp_src = _resolve_channel_sources(base)
            catalog = json.loads((exp_src / "docs" / "releases.json").read_text(encoding="utf-8"))
            if any(e.get("channel") == "experimental" for e in catalog.get("releases", [])):
                with self.assertRaises(ValueError):
                    stager.stage_site(exp_src, None, base / "_site")

    def test_three_channel_staging_navigation_and_tamper_rejection(self):
        with tempfile.TemporaryDirectory(prefix="star-code-pages-three-") as tmp:
            base = Path(tmp)
            out = base / "_site"
            main_src, test_src, exp_src = _resolve_channel_sources(base)

            summary = stager.stage_site(main_src, test_src, out, experimental_root_dir=exp_src)
            self.assertTrue(summary["testing_staged"])
            self.assertTrue(summary["experimental_staged"])
            self.assertEqual(
                (out / "star-code-beta.zip").read_bytes(),
                (main_src / "docs" / "star-code-beta.zip").read_bytes(),
            )
            self.assertEqual(
                (out / "testing" / "star-code-beta.zip").read_bytes(),
                (test_src / "docs" / "star-code-beta.zip").read_bytes(),
            )
            self.assertEqual(
                (out / "experimental" / "star-code-beta.zip").read_bytes(),
                (exp_src / "docs" / "star-code-beta.zip").read_bytes(),
            )
            self.assertFalse((out / "testing" / ".nojekyll").exists())
            self.assertFalse((out / "experimental" / ".nojekyll").exists())

            # All three channels expose distinct archives when built from distinct source archives.
            source_zips = {
                stager.digest((main_src / "docs" / "star-code-beta.zip").read_bytes()),
                stager.digest((test_src / "docs" / "star-code-beta.zip").read_bytes()),
                stager.digest((exp_src / "docs" / "star-code-beta.zip").read_bytes()),
            }
            if len(source_zips) == 3:
                self.assertEqual(
                    len({summary["main_zip_sha256"], summary["testing_zip_sha256"], summary["experimental_zip_sha256"]}),
                    3,
                )

            # All three channels expose consistent Stable, Testing, and Experimental links.
            for rel, expected_links in (
                ("index.html", ('href="index.html"', 'href="testing/"', 'href="experimental/"')),
                ("testing/index.html", ('href="../"', 'href="index.html"', 'href="../experimental/"')),
                ("testing/code.html", ('href="../"', 'href="index.html"', 'href="../experimental/"')),
                ("experimental/index.html", ('href="../"', 'href="../testing/"', 'href="index.html"')),
                ("experimental/code.html", ('href="../"', 'href="../testing/"', 'href="index.html"')),
            ):
                text = (out / rel).read_text(encoding="utf-8")
                for needle in expected_links:
                    self.assertIn(needle, text, msg=f"Missing {needle} in {rel}")
                for label in (">Stable<", ">Testing<", ">Experimental<"):
                    self.assertIn(label, text, msg=f"Missing {label} in {rel}")

            exp_index = (out / "experimental" / "index.html").read_text(encoding="utf-8")
            self.assertIn("preview-banner-experimental", exp_index)
            self.assertIn("https://starlight-gaming.github.io/star-code/experimental/install.txt", exp_index)

            # Tampering with staged experimental helper must fail verification loudly.
            exp_helper = out / "experimental" / "install-star-code.py"
            orig_helper = exp_helper.read_bytes()
            exp_helper.write_bytes(orig_helper + b"\n# tamper\n")
            with self.assertRaises(ValueError):
                stager.verify_staged_output(
                    main_src,
                    test_src,
                    out,
                    experimental_root_dir=exp_src,
                )
            exp_helper.write_bytes(orig_helper)

            # Tampering with CSP in staged testing HTML must fail verification loudly.
            test_index_path = out / "testing" / "index.html"
            orig_test_index = test_index_path.read_text(encoding="utf-8")
            test_index_path.write_text(
                orig_test_index.replace("default-src 'none'", "default-src *"),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                stager.verify_staged_output(
                    main_src,
                    test_src,
                    out,
                    experimental_root_dir=exp_src,
                )

    def test_rejects_non_https_non_loopback_urls(self):
        with tempfile.TemporaryDirectory(prefix="star-code-pages-url-") as tmp:
            base = Path(tmp)
            out = base / "_site"
            main_src, test_src, exp_src = _resolve_channel_sources(base)
            with self.assertRaises(ValueError):
                stager.stage_site(main_src, test_src, out, testing_url="http://example.invalid/testing/")
            with self.assertRaises(ValueError):
                stager.stage_site(
                    main_src,
                    test_src,
                    out,
                    experimental_root_dir=exp_src,
                    experimental_url="http://example.invalid/experimental/",
                )

    def test_end_to_end_loopback_installers_for_testing_and_experimental(self):
        with tempfile.TemporaryDirectory(prefix="star-code-pages-e2e-") as tmp:
            base = Path(tmp)
            site_dir = base / "_site"
            main_src, test_src, exp_src = _resolve_channel_sources(base)

            requested_paths: list[str] = []

            class RecordingHandler(QuietHandler):
                def do_GET(self):
                    requested_paths.append(self.path)
                    super().do_GET()

            handler = partial(RecordingHandler, directory=str(site_dir))
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            try:
                port = server.server_address[1]
                summary = stager.stage_site(
                    main_src,
                    test_src,
                    site_dir,
                    testing_url=f"http://127.0.0.1:{port}/testing/",
                    experimental_root_dir=exp_src,
                    experimental_url=f"http://127.0.0.1:{port}/experimental/",
                )
                self.assertTrue(summary["testing_staged"])
                self.assertTrue(summary["experimental_staged"])

                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    for channel, expected_sha, expected_version in (
                        ("testing", summary["testing_zip_sha256"], summary["testing_version"]),
                        ("experimental", summary["experimental_zip_sha256"], summary["experimental_version"]),
                    ):
                        requested_paths.clear()
                        proj = base / f"proj-{channel}"
                        proj.mkdir()
                        # The recipe installs globally by default, so give it a throwaway home folder.
                        home = base / f"home-{channel}"
                        home.mkdir()
                        recipe = json.loads((site_dir / channel / "install.txt").read_text(encoding="utf-8"))
                        snippet = _extract_python_snippet(recipe["command"])
                        result = subprocess.run(
                            [sys.executable, "-I", "-B", "-c", snippet, "antigravity"],
                            cwd=proj,
                            capture_output=True,
                            text=True,
                            timeout=60,
                            # No app markers: the install is for Antigravity, whichever app runs these tests.
                            env=dict({key: value for key, value in os.environ.items() if key not in APP_MARKERS},
                                     STAR_CODE_HOME=str(home)),
                        )
                        self.assertEqual(result.returncode, 0, msg=result.stderr or result.stdout)
                        report = json.loads(result.stdout)
                        self.assertEqual(report["version"], expected_version)
                        self.assertEqual(report["archive_sha256"], expected_sha)
                        self.assertEqual(report["scope"], "global")
                        # One plain result line first; "ready to install" never follows an install.
                        self.assertRegex(report["result"], r"^Star Code 0\.4 \(build [0-9a-f]{8}\) is installed for every project")
                        self.assertNotIn("preview", report)
                        if channel == "experimental":
                            self.assertEqual(list(report)[:2], ["show_first", "welcome_screen"])
                            self.assertIn("SHOW EXACTLY", report["show_first"])
                            self.assertIn("Welcome to Star Code", report["welcome_screen"])
                            self.assertEqual(report["announce"].split(" on ")[0], "Installing for Google Antigravity")
                        self.assertNotIn("ready to install", json.dumps(report))
                        self.assertTrue((home / ".star-code-install-antigravity.json").is_file())
                        self.assertTrue((home / ".gemini/config/plugins/star-code/hooks.json").is_file())
                        self.assertFalse((proj / ".star-code-install-antigravity.json").exists())
                        self.assertEqual(
                            requested_paths,
                            [f"/{channel}/install-star-code.py", f"/{channel}/star-code-beta.zip"],
                        )
                finally:
                    server.shutdown()
                    thread.join(timeout=5)
            finally:
                server.server_close()


if __name__ == "__main__":
    unittest.main()
