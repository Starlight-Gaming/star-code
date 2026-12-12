"""Codex: the plugin names its hooks file so Codex reads it, the install finishes inside Codex, and the hooks are checked
in the Codex app's own hook list, with no hook registered twice. A stand-in codex command plays the Codex app."""
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)
PLATFORM = "chatgpt"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from adapters import chatgpt  # noqa: E402

# The stand-in codex: plugin add, plugin list, plugin remove and app-server's hooks/list. It lists the plugin's own
# hooks only when FAKE_CODEX_PLUGIN_HOOKS is 1, and lists every Star Code entry in CODEX_HOME/hooks.json as
# user-level, the way Codex does.
FAKE = textwrap.dedent('''
    import json, os, sys
    from pathlib import Path
    codex = Path(os.environ["FAKE_CODEX_HOME"])
    log = codex / "calls.txt"
    with log.open("a", encoding="utf-8") as stream:
        stream.write(" ".join(sys.argv[1:]) + "\\n")
    args = sys.argv[1:]
    if args[:2] == ["plugin", "add"]:
        print(json.dumps({"version": os.environ.get("FAKE_CODEX_VERSION", "0.4"), "installedPath": str(codex)}))
    elif args[:2] == ["plugin", "list"]:
        print(json.dumps({"installed": [{"pluginId": "star-code@" + os.environ.get("FAKE_CODEX_MARKET", "star-code-personal"),
                                          "enabled": os.environ.get("FAKE_CODEX_ENABLED", "1") == "1"}],
                          "available": []}))
    elif args[:2] == ["plugin", "remove"]:
        print("{}")
    elif args[:1] == ["app-server"]:
        def hooks():
            found = []
            if os.environ.get("FAKE_CODEX_PLUGIN_HOOKS") == "1":
                for event in ("SessionStart", "SubagentStart", "UserPromptSubmit", "PreToolUse", "PermissionRequest",
                              "Stop"):
                    if event in ("PermissionRequest", "SubagentStart") and os.environ.get("FAKE_CODEX_OLD") == "1":
                        continue  # an older Codex without these events
                    found.append({"eventName": event, "pluginId": "star-code@star-code-personal",
                                  "command": "python3 -B $PLUGIN_ROOT/shared/hooks.py --host codex",
                                  "trustStatus": "untrusted"})
            path = codex / "hooks.json"
            if path.is_file():
                for event, groups in json.loads(path.read_text(encoding="utf-8"))["hooks"].items():
                    for group in groups:
                        for hook in group["hooks"]:
                            found.append(dict(hook, eventName=event, pluginId=None, sourcePath=str(path),
                                              trustStatus="untrusted"))
            return found
        for line in sys.stdin:
            message = json.loads(line)
            if message.get("method") == "initialize":
                print(json.dumps({"id": message["id"], "result": {"userAgent": "fake"}}), flush=True)
            elif message.get("method") == "hooks/list":
                print(json.dumps({"method": "noise", "params": {}}), flush=True)
                print(json.dumps({"id": message["id"], "result": {"data": [{"cwd": ".", "hooks": hooks(),
                                                                            "warnings": [], "errors": []}]}}), flush=True)
    else:
        sys.exit(2)
''')


class CodexReadsTheHooks(unittest.TestCase):
    """Codex lists none of a plugin's hooks, with no error, unless its manifest names the hooks file."""

    @classmethod
    def setUpClass(cls):
        cls.files = chatgpt.render(ROOT)

    def test_manifest_names_the_hooks_file(self):
        manifest = json.loads(self.files[f"{chatgpt.PLUGIN}/plugin.json"])
        path = manifest["extensions"]["com.openai"]["hooks"]
        self.assertEqual(path, "./hooks/hooks.json")
        hooks = json.loads(self.files[f"{chatgpt.PLUGIN}/{path[2:]}"])["hooks"]
        self.assertEqual(set(hooks), set(chatgpt.EVENTS))

    def test_global_install_names_it_too(self):
        saved = os.environ.get("STAR_CODE_HOME")
        with tempfile.TemporaryDirectory() as home:
            os.environ["STAR_CODE_HOME"] = home
            try:
                files = chatgpt.render(ROOT, scope="global")
            finally:
                os.environ.pop("STAR_CODE_HOME") if saved is None else os.environ.__setitem__("STAR_CODE_HOME", saved)
        manifest, = [json.loads(data) for name, data in files.items() if name.endswith("/star-code/plugin.json")]
        self.assertEqual(manifest["extensions"]["com.openai"]["hooks"], "./hooks/hooks.json")


class TheHooksFindTheSectionFromCodexsCopy(unittest.TestCase):
    """Codex runs a plugin's hooks from its own copy in ~/.codex/plugins/cache/. A path to AGENTS.md written relative
    to the plugin then points into the cache, and the hooks reported the section missing when it was there."""

    def test_the_cached_copy_finds_the_global_agents_md(self):
        import shutil
        import subprocess
        saved = os.environ.get("STAR_CODE_HOME")
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp).resolve()
            os.environ["STAR_CODE_HOME"] = str(home)
            try:
                files = chatgpt.render(ROOT, scope="global")
            finally:
                os.environ.pop("STAR_CODE_HOME") if saved is None else os.environ.__setitem__("STAR_CODE_HOME", saved)
            for name, data in files.items():
                (home / name).parent.mkdir(parents=True, exist_ok=True)
                (home / name).write_bytes(data)
            scope = json.loads((home / ".codex" / chatgpt.PLUGIN / "shared" / "install-scope.json").read_text())
            self.assertEqual(scope["instructions"], ["~/.codex/AGENTS.md"])
            cache = home / ".codex" / "plugins" / "cache" / "star-code-personal" / "star-code" / "0.4"
            shutil.copytree(home / ".codex" / chatgpt.PLUGIN, cache)
            project = home / "project"
            project.mkdir()
            check = ("import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); from shared import hooks; "
                     "print(hooks.missing_sections('codex', Path(sys.argv[2])))")
            env = dict(os.environ, STAR_CODE_HOME=str(home))
            for copy in (home / ".codex" / chatgpt.PLUGIN, cache):
                ran = subprocess.run([sys.executable, "-B", "-c", check, str(copy), str(project)], env=env,
                                     capture_output=True, text=True, timeout=60)
                self.assertEqual(ran.stdout.strip(), "[]", (copy, ran.stderr))
            (home / ".codex" / "AGENTS.md").write_text("# mine\n", encoding="utf-8")  # the section really gone
            ran = subprocess.run([sys.executable, "-B", "-c", check, str(cache), str(project)], env=env,
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(ran.stdout.strip(), "['~/.codex/AGENTS.md']", ran.stderr)


class CodexFinishesTheInstall(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name).resolve()
        self.home = base / "home"
        self.codex = self.home / ".codex"
        plugin = self.codex / chatgpt.PLUGIN
        (plugin / "hooks").mkdir(parents=True)
        (plugin / "shared").mkdir()
        (plugin / "hooks" / "hooks.json").write_bytes(chatgpt.render(ROOT)[f"{chatgpt.PLUGIN}/hooks/hooks.json"])
        script = base / "fake_codex.py"
        script.write_text(FAKE, encoding="utf-8")
        if os.name == "nt":
            cli = base / "codex.cmd"
            cli.write_text(f'@"{sys.executable}" -B "{script}" %*\r\n', encoding="utf-8")
        else:
            cli = base / "codex"
            cli.write_text(f"#!{sys.executable}\nimport runpy, sys\nsys.argv[0] = {str(script)!r}\n"
                           f"runpy.run_path({str(script)!r}, run_name='__main__')\n", encoding="utf-8")
            cli.chmod(cli.stat().st_mode | stat.S_IXUSR)
        self.env = {"STAR_CODE_HOME": str(self.home), chatgpt.CLI_ENV: str(cli), "FAKE_CODEX_HOME": str(self.codex)}
        self.saved = {name: os.environ.get(name) for name in [*self.env, "FAKE_CODEX_PLUGIN_HOOKS",
                                                              "FAKE_CODEX_ENABLED", "FAKE_CODEX_MARKET",
                                                              "FAKE_CODEX_OLD"]}
        os.environ.update(self.env)

    def tearDown(self):
        for name, value in self.saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.temp.cleanup()

    def calls(self):
        log = self.codex / "calls.txt"
        return log.read_text(encoding="utf-8").splitlines() if log.is_file() else []

    def user_hooks(self):
        path = self.codex / "hooks.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def test_runs_codex_install_and_finds_the_plugin_hooks(self):
        os.environ["FAKE_CODEX_PLUGIN_HOOKS"] = "1"
        out = chatgpt.finish_global_install("0.4", self.codex, self.home)
        self.assertTrue(out["done"], out)
        self.assertIn("plugin add star-code@star-code-personal --json", self.calls())
        self.assertEqual(out["hooks"]["found"], sorted(chatgpt.EVENTS))
        self.assertEqual(out["hooks"]["waiting_for_trust"], 6)
        self.assertIn("Settings > Hooks", out["next"])
        self.assertIn("trust", out["next"])
        self.assertIsNone(self.user_hooks())  # nothing registered twice

    def test_a_duplicate_in_your_hooks_file_is_taken_out_backed_up_and_yours_stay(self):
        os.environ["FAKE_CODEX_PLUGIN_HOOKS"] = "1"
        mine = {"type": "command", "command": "echo mine"}
        workaround = {"type": "command", "command": "python3 -B /x/.codex/plugins/star-code/shared/hooks.py "
                                                    "--host codex --event stop"}
        before = json.dumps({"hooks": {"Stop": [{"hooks": [mine, workaround]}],
                                       "PreToolUse": [{"hooks": [dict(workaround)]}]}})
        (self.codex / "hooks.json").write_text(before, encoding="utf-8")
        out = chatgpt.finish_global_install("0.4", self.codex, self.home)
        self.assertEqual(out["duplicates_removed"], 2)
        self.assertEqual(self.user_hooks(), {"hooks": {"Stop": [{"hooks": [mine]}]}})
        self.assertEqual(out["hooks"]["user_level"], 0)
        self.assertEqual(out["hooks"]["found"], sorted(chatgpt.EVENTS))
        backup, = (self.home / ".star-code" / "backups").glob("codex-hooks-*.json")
        self.assertEqual(backup.read_text(encoding="utf-8"), before)

    def test_an_older_codex_without_the_permission_hook_still_finishes_the_install(self):
        os.environ["FAKE_CODEX_PLUGIN_HOOKS"] = "1"
        os.environ["FAKE_CODEX_OLD"] = "1"
        out = chatgpt.finish_global_install("0.4", self.codex, self.home)
        self.assertTrue(out["done"], out)
        self.assertEqual(sorted(out["hooks"]["missing"]), ["PermissionRequest", "SubagentStart"])
        self.assertIn("autonomous mode", out["next"])
        self.assertIn("gets its skills only from its prompt", out["next"])

    def test_hooks_codex_cannot_find_are_named_and_never_registered_by_hand(self):
        os.environ["FAKE_CODEX_PLUGIN_HOOKS"] = "0"
        out = chatgpt.finish_global_install("0.4", self.codex, self.home)
        self.assertFalse(out["done"])
        self.assertEqual(out["hooks"]["missing"], list(chatgpt.EVENTS))
        self.assertIn("PreToolUse", out["next"])
        self.assertIsNone(self.user_hooks())

    def test_your_own_marketplace_name_is_used(self):
        os.environ["FAKE_CODEX_PLUGIN_HOOKS"] = "1"
        os.environ["FAKE_CODEX_MARKET"] = "my-stuff"
        catalog = self.home / chatgpt.CATALOG
        catalog.parent.mkdir(parents=True)
        catalog.write_text(json.dumps({"name": "my-stuff", "plugins": []}), encoding="utf-8")
        out = chatgpt.finish_global_install("0.4", self.codex, self.home)
        self.assertTrue(out["done"], out)
        self.assertIn("plugin add star-code@my-stuff --json", self.calls())

    def test_not_turned_on_says_so(self):
        os.environ["FAKE_CODEX_ENABLED"] = "0"
        out = chatgpt.finish_global_install("0.4", self.codex, self.home)
        self.assertFalse(out["done"])
        self.assertIn("turn on Star Code 0.4", out["next"])

    def test_no_codex_command_gives_the_steps_by_hand(self):
        os.environ.pop(chatgpt.CLI_ENV)
        out = chatgpt.finish_global_install("0.4", self.codex, self.home)
        self.assertFalse(out["done"])
        self.assertIn("Plugins", out["next"])
        self.assertIn("Settings > Hooks", out["next"])

    def test_uninstall_removes_it_from_codex_and_your_hooks_file(self):
        workaround = {"type": "command", "command": "python3 -B /x/shared/hooks.py --host codex --event stop"}
        (self.codex / "hooks.json").write_text(json.dumps({"hooks": {"Stop": [{"hooks": [workaround]}]}}),
                                               encoding="utf-8")
        out = chatgpt.finish_global_uninstall(self.codex)
        self.assertTrue(out["done"], out)
        self.assertEqual(out["hooks_removed"], 1)
        self.assertIn("plugin remove star-code@star-code-personal --json", self.calls())
        self.assertEqual(self.user_hooks(), {"hooks": {}})

    def test_the_install_command_finishes_in_codex(self):
        import contextlib
        import io
        import install
        import shutil
        shutil.rmtree(self.codex / "plugins")  # setUp's stand-in plugin; the real install writes its own
        os.environ["FAKE_CODEX_PLUGIN_HOOKS"] = "1"
        saved = os.getcwd()
        os.chdir(self.home)
        printed = io.StringIO()
        try:
            with contextlib.redirect_stdout(printed):
                install.main(["install", "chatgpt"])
        finally:
            os.chdir(saved)
        result = json.loads(printed.getvalue().split("\nStar Code 0.4 self-test")[0])
        self.assertEqual(result["summary"], "installed")
        self.assertTrue(result["codex"]["done"], result["codex"])
        self.assertIn("Settings > Hooks", result["codex"]["next"])
        self.assertIn("one list for your whole computer", result["private_terms"]["one_list"])
        self.assertNotIn("opened", result["private_terms"])  # the tests never open an editor

    def test_the_hint_never_offers_to_skip_trust(self):
        source = (ROOT / "adapters" / "chatgpt.py").read_text(encoding="utf-8")
        self.assertNotIn("bypass-hook-trust", source)
        self.assertIn("trust", chatgpt.RESTART)


load_tests = platforms.load_tests
