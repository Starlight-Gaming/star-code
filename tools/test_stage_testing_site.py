"""Offline verification suite for three-channel GitHub Pages staging."""

from __future__ import annotations

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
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


def _resolve_channel_sources(base: Path) -> tuple[Path, Path, Path]:
    main_src = base / "main-ref"
    if not _extract_git_ref("main", main_src):
        main_src = ROOT
    test_src = base / "testing-ref"
    if not _extract_git_ref("Testing", test_src):
        test_src = main_src
    exp_src = base / "experimental-ref"
    if not _extract_git_ref("Experimental", exp_src):
        exp_src = _mock_experimental_checkout(base, main_src)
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

            # All three channels expose distinct archives when built from distinct branches.
            if main_src != test_src and test_src != exp_src:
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
                        recipe = json.loads((site_dir / channel / "install.txt").read_text(encoding="utf-8"))
                        snippet = _extract_python_snippet(recipe["command"])
                        result = subprocess.run(
                            [sys.executable, "-I", "-B", "-c", snippet, "antigravity"],
                            cwd=proj,
                            capture_output=True,
                            text=True,
                            timeout=60,
                        )
                        self.assertEqual(result.returncode, 0, msg=result.stderr or result.stdout)
                        report = json.loads(result.stdout)
                        self.assertEqual(report["version"], expected_version)
                        self.assertEqual(report["archive_sha256"], expected_sha)
                        self.assertTrue((proj / ".star-code-install-antigravity.json").is_file())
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
