"""Offline verification suite for tools/stage_testing_site.py."""

from __future__ import annotations

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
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


class TestStageTestingSite(unittest.TestCase):
    def test_main_only_staging(self):
        with tempfile.TemporaryDirectory(prefix="star-code-pages-main-") as tmp:
            out = Path(tmp) / "_site"
            summary = stager.stage_site(ROOT, None, out)
            self.assertFalse(summary["testing_staged"])
            self.assertTrue((out / ".nojekyll").is_file())
            self.assertTrue((out / "index.html").is_file())
            self.assertFalse((out / "testing").exists())

    def test_dual_staging_html_pins_and_tamper_rejection(self):
        with tempfile.TemporaryDirectory(prefix="star-code-pages-dual-") as tmp:
            out = Path(tmp) / "_site"
            summary = stager.stage_site(ROOT, ROOT, out)
            self.assertTrue(summary["testing_staged"])
            self.assertEqual(
                (out / "star-code-beta.zip").read_bytes(),
                (ROOT / "docs" / "star-code-beta.zip").read_bytes(),
            )
            self.assertEqual(
                (out / "testing" / "star-code-beta.zip").read_bytes(),
                (ROOT / "docs" / "star-code-beta.zip").read_bytes(),
            )
            self.assertFalse((out / "testing" / ".nojekyll").exists())

            index_html = (out / "testing" / "index.html").read_text(encoding="utf-8")
            code_html = (out / "testing" / "code.html").read_text(encoding="utf-8")
            self.assertIn('class="preview-banner"', index_html)
            self.assertIn('class="preview-banner"', code_html)
            self.assertIn('<a class="nav-testing" href="../">Stable</a>', index_html)
            self.assertIn('<a class="nav-testing" href="../">Stable</a>', code_html)
            self.assertNotIn('href="testing/"', index_html)
            self.assertNotIn('href="testing/"', code_html)
            self.assertIn("https://starlight-gaming.github.io/star-code/testing/install.txt", index_html)

            # Tampering with the staged helper must fail verification loudly.
            helper_path = out / "testing" / "install-star-code.py"
            original_helper = helper_path.read_bytes()
            helper_path.write_bytes(original_helper + b"\n# tamper\n")
            with self.assertRaises(ValueError):
                stager.verify_staged_output(
                    ROOT,
                    ROOT,
                    out,
                    site_root=stager.SITE_ROOT,
                    testing_segment="testing",
                )
            helper_path.write_bytes(original_helper)

            # Tampering with CSP in staged HTML must fail verification loudly.
            index_path = out / "testing" / "index.html"
            index_path.write_text(index_html.replace("default-src 'none'", "default-src *"), encoding="utf-8")
            with self.assertRaises(ValueError):
                stager.verify_staged_output(
                    ROOT,
                    ROOT,
                    out,
                    site_root=stager.SITE_ROOT,
                    testing_segment="testing",
                )

    def test_rejects_non_https_non_loopback_testing_url(self):
        with tempfile.TemporaryDirectory(prefix="star-code-pages-url-") as tmp:
            out = Path(tmp) / "_site"
            with self.assertRaises(ValueError):
                stager.stage_site(ROOT, ROOT, out, testing_url="http://example.invalid/testing/")

    def test_end_to_end_loopback_installer_from_staged_testing(self):
        with tempfile.TemporaryDirectory(prefix="star-code-pages-e2e-") as tmp:
            base = Path(tmp)
            site_dir = base / "_site"
            project_dir = base / "sample-project"
            project_dir.mkdir()

            main_src = ROOT
            testing_src = ROOT
            exported_testing = base / "testing-ref"
            if _extract_git_ref("Testing", exported_testing):
                # Only use git archive when Testing already has the nav-testing link.
                if '<a class="nav-testing" href="testing/">Testing</a>' in (
                    exported_testing / "docs" / "index.html"
                ).read_text(encoding="utf-8"):
                    testing_src = exported_testing

            requested_paths: list[str] = []

            class RecordingHandler(QuietHandler):
                def do_GET(self):
                    requested_paths.append(self.path)
                    super().do_GET()

            handler = partial(RecordingHandler, directory=str(site_dir))
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            port = server.server_address[1]
            testing_url = f"http://127.0.0.1:{port}/testing/"
            summary = stager.stage_site(
                main_src,
                testing_src,
                site_dir,
                testing_url=testing_url,
            )
            self.assertTrue(summary["testing_staged"])

            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                recipe = json.loads((site_dir / "testing" / "install.txt").read_text(encoding="utf-8"))
                snippet = _extract_python_snippet(recipe["command"])
                result = subprocess.run(
                    [sys.executable, "-I", "-B", "-c", snippet, "antigravity"],
                    cwd=project_dir,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

            self.assertEqual(result.returncode, 0, msg=result.stderr or result.stdout)
            report = json.loads(result.stdout)
            self.assertEqual(report["version"], summary["testing_version"])
            self.assertEqual(report["archive_sha256"], summary["testing_zip_sha256"])
            self.assertTrue((project_dir / ".star-code-install-antigravity.json").is_file())
            self.assertEqual(
                requested_paths,
                ["/testing/install-star-code.py", "/testing/star-code-beta.zip"],
            )
            # Confirm the installed copy actually matches the staged Testing version.
            rules_text = (project_dir / ".agents" / "plugins" / "star-code" / "rules" / "AGENTS.md").read_text(
                encoding="utf-8"
            )
            if report["version"] == "v0.3":
                self.assertIn("code-privacy", rules_text)
                self.assertLess(rules_text.index("code-privacy"), rules_text.index("code-bounds"))
            else:
                self.assertIn("code-bounds", rules_text)


if __name__ == "__main__":
    unittest.main()
