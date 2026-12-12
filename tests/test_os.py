"""Windows, macOS and Linux: every adapter rendered for each system, and the one OS layer they share.

These render the files the installer would write on each system (STAR_CODE_OS picks it), so they run
on any computer. The GitHub workflow (.github/workflows/tests.yml) also runs the whole suite on real
Windows, macOS and Linux machines.
"""

import importlib
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from shared import hooks, system  # noqa: E402

SYSTEMS = ("windows", "mac", "linux")


def render(adapter, chosen):
    with mock.patch.dict(os.environ, {system.OS_ENV: chosen}):
        return importlib.import_module(f"adapters.{adapter}").render(ROOT)


def handlers(data):
    # Tool events group handlers under "hooks"; Antigravity's SessionStart and Stop list handlers directly.
    return [handler for groups in data.values() for group in groups for handler in group.get("hooks", [group])]


class SharedLayer(unittest.TestCase):
    def test_current_reads_the_override_and_its_aliases(self):
        for word, expected in (("windows", "windows"), ("Win32", "windows"), ("macos", "mac"), ("darwin", "mac"),
                               ("linux", "linux")):
            with self.subTest(word=word), mock.patch.dict(os.environ, {system.OS_ENV: word}):
                self.assertEqual(system.current(), expected)
        with mock.patch.dict(os.environ, {system.OS_ENV: "amiga"}), self.assertRaises(ValueError):
            system.current()

    def test_current_without_the_override_matches_this_computer(self):
        with mock.patch.dict(os.environ, {system.OS_ENV: ""}):
            expected = "windows" if os.name == "nt" else "mac" if sys.platform == "darwin" else "linux"
            self.assertEqual(system.current(), expected)

    def test_python_launcher(self):
        self.assertEqual(system.python("windows"), "py -3")
        self.assertEqual(system.python("mac"), "python3")
        self.assertEqual(system.python("linux"), "python3")

    def test_every_system_has_its_guide_in_the_package(self):
        packaged = set(json.loads((ROOT / "package-files.json").read_text(encoding="utf-8")))
        for chosen in SYSTEMS:
            guide = system.GUIDES[chosen]
            self.assertIn(guide, packaged)
            self.assertTrue((ROOT / guide).is_file())
        self.assertIn("not yet tested on a real Windows desktop", (ROOT / "WINDOWS.md").read_text(encoding="utf-8"))

    def test_platform_guides_point_to_the_os_guides(self):
        for guide in ("CLAUDE-INSTALL.md", "CHATGPT-INSTALL.md", "ANTIGRAVITY-INSTALL.md", "OPENCODE-INSTALL.md"):
            text = (ROOT / guide).read_text(encoding="utf-8")
            with self.subTest(guide=guide):
                for name in system.GUIDES.values():
                    self.assertIn(f"]({name})", text)
                self.assertIn("```powershell\npy -3 -B install.py", text)

    def test_shipped_text_has_no_stray_control_characters(self):
        # A Windows path such as tests\run.py written into a guide by mistake becomes a carriage return.
        packaged = json.loads((ROOT / "package-files.json").read_text(encoding="utf-8"))
        for name in packaged:
            data = (ROOT / name).read_bytes()
            if b"\0" in data:
                continue
            with self.subTest(file=name):
                stray = sorted({byte for byte in data if byte < 32 and byte not in (9, 10)})
                self.assertEqual(stray, [])
        self.assertIn("py -3 -B tests\\run.py claude", (ROOT / "CLAUDE-INSTALL.md").read_text(encoding="utf-8"))

    def test_clones_keep_lf_line_endings(self):
        self.assertIn("* text=auto eol=lf", (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines())

    def test_windows_escalation_is_treated_like_sudo(self):
        for command in ("gsudo choco install git", "Start-Process pwsh -Verb RunAs", "sudo winget upgrade --all",
                        "runas /user:Administrator cmd"):
            with self.subTest(command=command):
                self.assertTrue(hooks.ESCALATION_PATTERN.search(command))

    @unittest.skipUnless(os.name == "nt", "Windows has no sudo password box")
    def test_no_password_box_on_windows(self):
        self.assertIsNone(hooks.sudo_prefix(ROOT))


@platforms.only("claude")
class ClaudeOnEachSystem(unittest.TestCase):
    def test_linux_and_mac_hooks_run_in_sh(self):
        for chosen in ("linux", "mac"):
            files = render("claude", chosen)
            for name in (".claude/settings.json", "star-code-import/hooks/hooks.json"):
                if name not in files:
                    continue
                for handler in handlers(json.loads(files[name])["hooks"]):
                    with self.subTest(system=chosen, file=name, command=handler["command"]):
                        self.assertTrue(handler["command"].startswith("python3 -B "))
                        self.assertNotIn("shell", handler)
            local = handlers(json.loads(files[".claude/settings.json"])["hooks"])
            self.assertIn('"$CLAUDE_PROJECT_DIR/.claude/shared/hooks.py"', local[0]["command"])

    def test_windows_hooks_run_in_powershell_with_py(self):
        files = render("claude", "windows")
        local = handlers(json.loads(files[".claude/settings.json"])["hooks"])
        self.assertTrue(local)
        for handler in local:
            with self.subTest(command=handler["command"]):
                self.assertEqual(handler["shell"], "powershell")
                self.assertIn('& py -3 -B "$env:CLAUDE_PROJECT_DIR/.claude/shared/hooks.py" --host claude', handler["command"])
                self.assertNotIn("python3", handler["command"])
                # Still recognised as Star Code's own hook by the merge and the clean install.
                self.assertIn("shared/hooks.py", handler["command"])
                self.assertIn("--host ", handler["command"])

    def test_windows_rules_say_py(self):
        files = render("claude", "windows")
        rules = b"".join(data for name, data in files.items() if name.endswith(".md") and "rules" in name)
        self.assertIn(b"py -3", rules)


@platforms.only("chatgpt")
class CodexOnEachSystem(unittest.TestCase):
    def test_one_hook_file_carries_both_commands(self):
        outputs = {chosen: render("chatgpt", chosen) for chosen in SYSTEMS}
        names = [name for name in outputs["linux"] if name.endswith("hooks/hooks.json")]
        self.assertTrue(names)
        for name in names:
            self.assertEqual(outputs["linux"][name], outputs["windows"][name])
            self.assertEqual(outputs["linux"][name], outputs["mac"][name])
            for handler in handlers(json.loads(outputs["windows"][name])["hooks"]):
                with self.subTest(command=handler["command"]):
                    self.assertTrue(handler["command"].startswith('python3 -B "$PLUGIN_ROOT/shared/hooks.py"'))
                    self.assertTrue(handler["commandWindows"].startswith('py -3 -B "${PLUGIN_ROOT}/shared/hooks.py"'))
                    self.assertNotIn("|| exit 1", handler["commandWindows"])


@platforms.only("antigravity")
class AntigravityOnEachSystem(unittest.TestCase):
    def hook_file(self, chosen):
        files = render("antigravity", chosen)
        name = next(name for name in files if name.endswith("/hooks.json"))
        return handlers(json.loads(files[name])["star-code"])

    def test_launcher_per_system(self):
        for chosen, launcher in (("windows", "py -3 -B shared/hooks.py"), ("mac", "python3 -B shared/hooks.py"),
                                 ("linux", "python3 -B shared/hooks.py")):
            for handler in self.hook_file(chosen):
                with self.subTest(system=chosen, command=handler["command"]):
                    self.assertTrue(handler["command"].startswith(launcher))
                    self.assertIn("--host antigravity", handler["command"])


@platforms.only("opencode")
class OpenCodeOnEachSystem(unittest.TestCase):
    def test_plugin_picks_the_launcher_when_it_runs(self):
        outputs = {chosen: render("opencode", chosen) for chosen in SYSTEMS}
        name = next(name for name in outputs["linux"] if name.startswith(".opencode/plugins/"))
        plugin = outputs["linux"][name].decode("utf-8")
        self.assertEqual(outputs["windows"][name], outputs["linux"][name])
        self.assertIn('process.platform === "win32"', plugin)
        self.assertIn('windows ? "py" : "python3"', plugin)
        self.assertIn('windows ? ["-3"] : []', plugin)

    def test_status_command_names_the_launcher(self):
        files = render("opencode", "windows")
        status = next(data for name, data in files.items() if name.endswith("star-status.md"))
        self.assertIn(b"py -3 -B .opencode/starcode.py", status)


load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
