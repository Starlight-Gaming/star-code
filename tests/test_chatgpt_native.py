"""Opt-in, offline verification using a local macOS or Linux coding runtime."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from adapters import chatgpt
from install import apply
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)
PLATFORM = "chatgpt"  # this module is this platform's own tests


BUNDLE = Path(__file__).resolve().parents[1]
BINARY = os.environ.get("STAR_CODE_CODEX_BINARY")
SANDBOX = "/usr/bin/sandbox-exec"


def contained_command(binary, root):
    if sys.platform == "darwin":
        parameters = {"BINARY": binary, "ROOT": root}
        ancestors = []
        for index, parent in enumerate(root.parents):
            name = f"PARENT{index}"
            parameters[name] = parent
            ancestors.append(f'(literal (param "{name}"))')

        profile = """
(version 1)
(deny default)
(deny file-read* (with errno ENOENT))
(allow process-exec* (literal (param "BINARY")))
(allow file-read* (literal (param "BINARY")) (subpath (param "ROOT"))
    (subpath "/System/Library") (subpath "/usr/lib") (subpath "/usr/share")
    (literal "/dev/random") (literal "/dev/urandom") (literal "/dev/zero") (literal "/dev/null"))
(allow file-write* (subpath (param "ROOT")) (literal "/dev/null"))
(allow file-read-data (literal "/"))
(allow sysctl-read)
(allow process-info* (target self))
"""
        profile += "(allow file-read-metadata " + " ".join(ancestors) + ")"
        command = [SANDBOX]
        for name, value in parameters.items():
            command.extend(["-D", f"{name}={value}"])
        return [*command, "-p", profile, str(binary)]
    if sys.platform == "linux":
        bwrap = shutil.which("bwrap")
        if not bwrap:
            raise unittest.SkipTest("Linux native sandbox verification requires bwrap.")
        cmd = [bwrap, "--unshare-net", "--die-with-parent", "--proc", "/proc", "--dev", "/dev"]
        for sysdir in ("/usr", "/lib", "/lib64", "/bin", "/etc/ld.so.cache", "/etc/ld.so.conf", "/etc/ld.so.conf.d"):
            if Path(sysdir).exists():
                cmd.extend(["--ro-bind", sysdir, sysdir])
        if not str(binary).startswith("/usr/"):
            cmd.extend(["--ro-bind", str(binary), str(binary)])
        cmd.extend(["--bind", str(root), str(root), str(binary)])
        return cmd
    raise unittest.SkipTest(f"Unsupported platform for native sandbox verification: {sys.platform}")


def input_text(items):
    return [part["text"] for item in items for part in item.get("content", [])
            if part.get("type") == "input_text"]


@unittest.skipUnless(BINARY, "Set STAR_CODE_CODEX_BINARY to opt into the native Codex runtime test.")
class NativeDesktopRuntimeTests(unittest.TestCase):
    def test_offline_marketplace_and_ordinary_request(self):
        self.assertIn(sys.platform, ("darwin", "linux"), "This verification uses macOS sandbox-exec or Linux bwrap.")
        binary = Path(BINARY).resolve(strict=True)
        self.assertTrue(binary.is_file() and os.access(binary, os.X_OK))
        rendered = chatgpt.render(BUNDLE)
        with tempfile.TemporaryDirectory(prefix=".native-check-", dir=BUNDLE) as temporary:
            root = Path(temporary)
            project = root / "project"
            project.mkdir()
            environment = {"LANG": "C", "PATH": "/usr/bin:/bin", "RUST_BACKTRACE": "0"}
            for key in ("HOME", "CODEX_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR", "TMPDIR"):
                directory = root / key.lower()
                directory.mkdir()
                environment[key] = str(directory)
            command = contained_command(binary, root)

            def run(*args):
                result = subprocess.run([*command, *args], cwd=project, env=environment,
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, f"{args!r}: {result.stderr}")
                return result.stdout

            def request(*args):
                return json.loads(run(*args))

            self.assertEqual(apply(project, "chatgpt", rendered, "install")["summary"], "installed")
            catalog = json.loads(rendered[chatgpt.CATALOG])
            entry, = catalog["plugins"]
            plugin_id = f'{entry["name"]}@{catalog["name"]}'
            source = project / entry["source"]["path"]

            def available():
                return request("plugin", "list", "--available", "--json", "--marketplace", catalog["name"])

            version = run("--version").strip()
            self.assertEqual(request("plugin", "marketplace", "add", ".", "--json")["marketplaceName"],
                             catalog["name"])
            entry, = available()["available"]
            self.assertEqual((entry["pluginId"], entry["installed"]), (plugin_id, False))
            added = request("plugin", "add", plugin_id, "--json")
            cached = Path(added["installedPath"]).resolve()
            self.assertTrue(cached.is_relative_to(Path(environment["CODEX_HOME"])))
            self.assertEqual(added["version"], json.loads((source / "plugin.json").read_bytes())["version"])
            installed, = available()["installed"]
            self.assertEqual((installed["pluginId"], installed["enabled"]), (plugin_id, True))
            membership = {p.relative_to(source) for p in source.rglob("*") if p.is_file()}
            self.assertEqual(membership, {p.relative_to(cached) for p in cached.rglob("*") if p.is_file()})
            for path in sorted(membership):
                self.assertEqual((source / path).read_bytes(), (cached / path).read_bytes(), str(path))

            question = "What does this small function do?"
            context = input_text(request("debug", "prompt-input", question))
            self.assertIn(question, context)
            guidance = (project / "AGENTS.md").read_text(encoding="utf-8")
            self.assertTrue(any(guidance.rstrip() in item for item in context))
            commands = json.loads((source / "shared/commands.json").read_bytes())["commands"]
            names = set(commands.values()) - {"quality", "status", "starcode-pass"}
            for name in names:
                self.assertTrue(any(f"star-code:{name}:" in item for item in context), name)
            for name in commands:
                self.assertIn(f"`Star Code {name}`", guidance)
            for name in ("code-privacy", "code-bounds", "plain-english"):
                body = (BUNDLE / "skills" / name / "SKILL.md").read_text().split("\n---\n", 1)[1].strip()
                original_links = re.sub(r"\]\([^)]*/(references/[^)]+)\)", r"](\1)", guidance)
                self.assertIn(body, original_links)
            self.assertLess(guidance.index("# Code Privacy"), guidance.index("# Code Bounds"))
            self.assertLess(guidance.index("# Code Bounds"), guidance.index("# Plain English"))
            self.assertIn("--project . start", guidance)
            self.assertIn("--project . status", guidance)

            self.assertEqual(request("plugin", "remove", plugin_id, "--json")["pluginId"], plugin_id)
            self.assertFalse(cached.exists())
            after = available()
            self.assertEqual(after["installed"], [])
            self.assertFalse(after["available"][0]["enabled"])
            after_prompt = input_text(request("debug", "prompt-input", question))
            for name in names:
                self.assertFalse(any(f"star-code:{name}:" in item for item in after_prompt), name)
            request("plugin", "marketplace", "remove", catalog["name"], "--json")
            self.assertEqual(available(), {"installed": [], "available": []})
            self.assertEqual(apply(project, "chatgpt", rendered, "uninstall")["summary"], "removed")
            self.assertEqual(list(project.iterdir()), [])
            checksum = hashlib.sha256(guidance.encode()).hexdigest()
            print(f"{version} | {len(membership)} package files | {len(names)} skills | {len(commands)} routes"
                  f" | {len(guidance.encode())} startup bytes | SHA-256 {checksum}")

load_tests = platforms.load_tests
