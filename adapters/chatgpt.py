"""Render a project marketplace and ordinary-request guidance for the desktop app."""

import json
import os
import shutil
import subprocess
from pathlib import Path

from adapters.common import (claude_style_hooks, core_files, foundation_text, home_folders, marked_section, onboarding_text,
                             under_home, user_level)


PLUGIN = "plugins/star-code"
CATALOG = ".agents/plugins/marketplace.json"
HOOKS = "./hooks/hooks.json"  # the hooks file, named in the manifest so Codex loads it
PERSONAL = "star-code-personal"  # the personal marketplace's name, unless you already had one with its own name
CLI_ENV = "STAR_CODE_CODEX_CLI"  # names the codex command; with STAR_CODE_HOME set (the tests) it is used only then
# Codex never runs a hook you have not trusted, and no plugin can trust its own hooks. So this step is yours.
RESTART = ("Quit Codex fully and open it again. Open Settings > Hooks (or Review hooks when Codex asks), trust "
           "Star Code's six hooks (SessionStart, SubagentStart, UserPromptSubmit, PreToolUse, PermissionRequest and Stop) and make "
           "sure they are "
           "turned on, then start a new chat. You do this once; Codex asks again only after a Star Code update "
           "changes a hook or its script.")


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def render(bundle: Path, *, include_onboarding: bool = True, scope: str = "project") -> dict[str, bytes]:
    """Render the project marketplace, or with scope="global" the personal one in the home folder.

    A global install puts the plugin in Codex's own folder (~/.codex/plugins/star-code), lists it in the personal
    marketplace (~/.agents/plugins/marketplace.json) and adds the instructions to ~/.codex/AGENTS.md.
    """
    files = _render(bundle, include_onboarding)
    if scope == "project":
        return files
    if scope != "global":
        raise ValueError(f"Unknown install scope: {scope}")
    home, codex, _ = home_folders()
    root = under_home(codex, home)
    plugin = f"{root}/{PLUGIN}"
    files = user_level(files, set(core_files(bundle, PLUGIN)),
                       {PLUGIN: plugin, "AGENTS.md": f"{root}/AGENTS.md", CATALOG: CATALOG},
                       {PLUGIN: "~/" + plugin}, plugin, [f"{root}/AGENTS.md"])
    catalog = json.loads(files[CATALOG])
    catalog["name"] = "star-code-personal"
    catalog["plugins"][0]["source"]["path"] = f"./{plugin}"
    files[CATALOG] = json_bytes(catalog)
    return files


def _render(bundle: Path, include_onboarding: bool) -> dict[str, bytes]:
    files = core_files(bundle, PLUGIN)
    registry = json.loads(files[f"{PLUGIN}/shared/commands.json"])
    manifest_path = bundle / "plugin.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("Missing regular plugin.json in the canonical bundle")
    manifest = json.loads(manifest_path.read_bytes())
    if manifest["name"] != "star-code" or manifest["version"] != registry["version"]:
        raise ValueError("Plugin identity differs from the command registry")
    manifest["extensions"] = {
        "com.openai": {
            "onboardingSkill": "./skills/cross-code/SKILL.md",
            # Codex finds a plugin's hooks only when the manifest names the file. Without this line Codex
            # lists none of Star Code's hooks, with no error, so Settings > Hooks stays empty.
            "hooks": HOOKS,
            "interface": {
                "displayName": "Star Code",
                "category": "Developer Tools",
                "defaultPrompt": ["Start a project with Star Code."],
            },
        }
    }
    files[f"{PLUGIN}/plugin.json"] = json_bytes(manifest)
    files[f"{PLUGIN}/{HOOKS[2:]}"] = json_bytes(
        {"hooks": claude_style_hooks("codex", "PLUGIN_ROOT", "shared/hooks.py")}
    )
    files[CATALOG] = json_bytes({
        "name": "star-code-local",
        "interface": {"displayName": "Star Code"},
        "plugins": [{
            "name": manifest["name"],
            "source": {"source": "local", "path": f"./{PLUGIN}"},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": "Developer Tools",
        }],
    })

    routes = []
    for command, owner in registry["commands"].items():
        if owner in {"status", "quality", "starcode-pass"}:
            target = f"{PLUGIN}/shared/protocol.md"
        else:
            target = f"{PLUGIN}/skills/{owner}/SKILL.md"
        routes.append(f"- `Star Code {command}` → `{target}`")
    onboarding_block = (
        "\n" + onboarding_text(
            f"{PLUGIN}/skills",
            "Call request_user_input_async when the session exposes it. Otherwise call "
            "request_user_input if the active mode supports it. Group the missing choices "
            "in one form using the tool's supported question and option fields. Wait for "
            "the user's submitted answers, including after an asynchronous call.",
        )
        if include_onboarding else ""
    )
    instructions = (
        "# Star Code project instructions\n\n"
        + foundation_text(f"{PLUGIN}/skills", bundle)
        + onboarding_block
        + "\nWhen the user names a Star Code command, read its instructions below. "
        "Use the project profile for known answers. A request for explain is read-only. "
        "Run any local helper from the selected project only "
        "when its action and effects are covered.\n\n"
        + "\n".join(routes)
        + "\n"
    )
    files["AGENTS.md"] = marked_section(instructions).encode("utf-8")
    return files


EVENTS = ("SessionStart", "SubagentStart", "UserPromptSubmit", "PreToolUse", "PermissionRequest", "Stop")
# Older Codex versions have no PermissionRequest or SubagentStart event. Without them only autonomous mode's answer
# to Codex's own approval prompts, or the rules a new agent gets when it starts, is missing (a started agent's
# prompt still names its skills), so the install still counts as finished.
OPTIONAL = ("PermissionRequest", "SubagentStart")
USER_HOOKS = "hooks.json"  # Codex's user-level hooks file, in ~/.codex


def _codex_cli():
    named = os.environ.get(CLI_ENV)
    if named:
        return named
    if os.environ.get("STAR_CODE_HOME"):
        return None
    return shutil.which("codex")


def _run_codex(*arguments):
    cli = _codex_cli()
    if not cli:
        return None
    try:
        result = subprocess.run([cli, *arguments], capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=180, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        return result.returncode, json.loads(result.stdout) if result.stdout.strip() else {}
    except ValueError:
        return result.returncode, {}


def _event(name) -> str:
    return "".join(ch for ch in str(name).casefold() if ch.isalnum())


def _ours(hook: dict) -> bool:
    text = json.dumps(hook)
    return "shared/hooks.py" in text.replace("\\\\", "/") and "--host codex" in text


def live_hooks(folder=None):
    """Ask the Codex app itself which hooks it finds, the list it shows in Settings > Hooks.

    Runs ``codex app-server`` and sends it ``hooks/list``. This only reads; it changes nothing. Returns the hooks
    as Codex reports them, or None when the codex command is missing or does not answer.
    """
    import queue
    import threading
    cli = _codex_cli()
    if not cli:
        return None
    try:
        server = subprocess.Popen([cli, "app-server", "--listen", "stdio://"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                  errors="replace")
    except OSError:
        return None
    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(line) for line in server.stdout], daemon=True).start()

    def call(number, method, params):
        server.stdin.write(json.dumps({"id": number, "method": method, "params": params}) + "\n")
        server.stdin.flush()
        while True:
            line = lines.get(timeout=60)
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict) and message.get("id") == number:
                return message.get("result")

    try:
        call(1, "initialize", {"clientInfo": {"name": "star-code-install", "title": "Star Code install",
                                              "version": "0.4"}, "capabilities": {}})
        server.stdin.write(json.dumps({"method": "initialized"}) + "\n")
        server.stdin.flush()
        listed = call(2, "hooks/list", {"cwds": [str(folder or Path.home())]})
    except (OSError, ValueError, queue.Empty):
        listed = None
    finally:
        try:
            server.stdin.close()
        except OSError:
            pass
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        server.stdout.close()
    if not isinstance(listed, dict):
        return None
    return [hook for entry in listed.get("data", []) if isinstance(entry, dict)
            for hook in entry.get("hooks", []) if isinstance(hook, dict)]


def describe_hooks(hooks) -> dict:
    """Which of Star Code's six hooks Codex finds, where from, and whether you have trusted them yet."""
    if hooks is None:
        return {"checked": False}
    ours = [hook for hook in hooks if _ours(hook)]
    wanted = {_event(name): name for name in EVENTS}
    from_plugin = {wanted[_event(h.get("eventName"))] for h in ours
                   if str(h.get("pluginId") or "").startswith("star-code@") and _event(h.get("eventName")) in wanted}
    user_level = [h for h in ours if not h.get("pluginId")]
    found = {wanted[_event(h.get("eventName"))] for h in ours if _event(h.get("eventName")) in wanted}
    trusted = [h for h in ours if _event(h.get("trustStatus")) == "trusted"]
    return {"checked": True, "found": sorted(found), "missing": [e for e in EVENTS if e not in found],
            "from_plugin": sorted(from_plugin), "user_level": len(user_level),
            "user_level_files": sorted({str(h.get("sourcePath")) for h in user_level}),
            "trusted": len(trusted), "waiting_for_trust": len(ours) - len(trusted)}


def _hooks_file(codex):
    return Path(codex) / USER_HOOKS


def _read_user_hooks(path):
    if path.is_symlink():
        raise ValueError(f"{path} is a link. Star Code leaves it alone.")
    if not path.is_file():
        return {"hooks": {}}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(value.get("hooks", {}), dict):
        raise ValueError(f"{path} has a layout Star Code does not recognise. Star Code leaves it alone.")
    value.setdefault("hooks", {})
    return value


def _write_user_hooks(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".star-code-writing")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def remove_user_level_hooks(codex, backups=None) -> int:
    """Take Star Code's own entries out of ~/.codex/hooks.json and keep everything else. Returns how many went.

    The plugin brings its own hooks, so an entry here would run each hook twice. An earlier test copy put
    some here by hand. When any go, the whole file is first copied to ``backups`` (~/.star-code/backups).
    """
    path = _hooks_file(codex)
    if not path.is_file():
        return 0
    original = path.read_bytes()
    value = _read_user_hooks(path)
    removed = 0
    for event, groups in list(value["hooks"].items()):
        if not isinstance(groups, list):
            continue
        kept_groups = []
        for group in groups:
            hooks = group.get("hooks", []) if isinstance(group, dict) else []
            kept = [hook for hook in hooks if not (isinstance(hook, dict) and _ours(hook))]
            removed += len(hooks) - len(kept)
            if kept or not hooks:
                kept_groups.append(dict(group, hooks=kept) if hooks else group)
        if kept_groups:
            value["hooks"][event] = kept_groups
        else:
            del value["hooks"][event]
    if removed:
        if backups is not None:
            import datetime
            stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
            Path(backups).mkdir(parents=True, exist_ok=True)
            (Path(backups) / f"codex-hooks-{stamp}.json").write_bytes(original)
        _write_user_hooks(path, value)
    return removed


def personal_marketplace(home) -> str:
    """The name of your personal plugin marketplace (~/.agents/plugins/marketplace.json), which lists Star Code."""
    try:
        name = json.loads((Path(home) / CATALOG).read_bytes()).get("name")
    except (OSError, ValueError, AttributeError):
        name = None
    return name if isinstance(name, str) and name else PERSONAL


def finish_global_install(version: str, codex=None, home=None) -> dict:
    """Have Codex itself install Star Code, check 0.4 is on, and check that the Codex app finds all six hooks.

    Writing the files only lists Star Code in the personal marketplace. Codex copies a plugin into its own cache
    and turns it on in ~/.codex/config.toml only through its own install, so the global install runs it here.
    Then it asks the Codex app which hooks it finds, the same list Settings > Hooks shows. Any Star Code entries
    in ~/.codex/hooks.json are taken out (after a backup), since the plugin's own hooks would then run twice.
    """
    from adapters.common import home_folders
    found_home, found_codex, _ = home_folders()
    codex = Path(codex or found_codex)
    home = Path(home or found_home)
    market = personal_marketplace(home)
    plugin_id = f"star-code@{market}"
    by_hand = ("In Codex, open Plugins, find Star Code in your personal plugins and choose Install. " + RESTART)
    added = _run_codex("plugin", "add", plugin_id, "--json")
    if added is None:
        return {"done": False, "why": "The codex command was not found.", "next": by_hand}
    code, value = added
    if code:
        return {"done": False, "why": "Codex could not install Star Code.", "next": by_hand}
    listed = _run_codex("plugin", "list", "--available", "--json", "--marketplace", market)
    installed = listed[1].get("installed", []) if listed and not listed[0] and isinstance(listed[1], dict) else []
    entry = next((item for item in installed if isinstance(item, dict) and item.get("pluginId") == plugin_id), None)
    if not entry or entry.get("enabled") is not True or str(value.get("version", version)) != version:
        return {"done": False, "why": f"Codex installed Star Code but {version} is not turned on.",
                "next": f"In Codex, open Plugins and turn on Star Code {version}. " + RESTART}
    out = {"done": True, "enabled": version, "plugin": plugin_id}
    try:
        out["duplicates_removed"] = remove_user_level_hooks(codex, home / ".star-code" / "backups")
        if out["duplicates_removed"]:
            out["duplicates_backup"] = "~/.star-code/backups"
        hooks = describe_hooks(live_hooks())
    except (OSError, ValueError) as error:
        hooks = {"checked": False, "why": str(error)}
    out["hooks"] = hooks
    if not hooks.get("checked"):
        out["next"] = RESTART + " Star Code could not ask Codex for its hook list, so check that all six show there."
    elif hooks["missing"] and set(hooks["missing"]) <= set(OPTIONAL):
        gaps = []
        if "PermissionRequest" in hooks["missing"]:
            gaps.append("in autonomous mode Codex still shows its own approval prompts")
        if "SubagentStart" in hooks["missing"]:
            gaps.append("an agent that another agent starts gets its skills only from its prompt")
        out["next"] = (f"Your Codex has no {' or '.join(h for h in hooks['missing'])} hook yet, so "
                       + " and ".join(gaps) + ". Everything else works. " + RESTART)
    elif hooks["missing"]:
        out["done"] = False
        out["next"] = ("Codex does not find these Star Code hooks: " + ", ".join(hooks["missing"]) + ". Update "
                       "Codex, run this install again, then: " + RESTART)
    elif hooks["waiting_for_trust"]:
        out["next"] = ("Codex finds all six Star Code hooks, but they do nothing until you trust them. " + RESTART)
    else:
        out["next"] = "Codex finds all six Star Code hooks and you have trusted them. Start a new chat in Codex."
    return out


def finish_global_uninstall(codex=None) -> dict:
    """Have Codex remove Star Code from its own plugin cache too, and take its entries out of ~/.codex/hooks.json."""
    from adapters.common import home_folders
    home, found_codex, _ = home_folders()
    try:
        cleared = remove_user_level_hooks(Path(codex or found_codex), Path(home) / ".star-code" / "backups")
    except (OSError, ValueError):
        cleared = 0
    listed = _run_codex("plugin", "list", "--json")
    if listed is None or listed[0] or not isinstance(listed[1], dict):
        return {"done": False, "hooks_removed": cleared,
                "next": "If Codex still lists Star Code in Plugins, uninstall it there."}
    ours = [item["pluginId"] for item in listed[1].get("installed", [])
            if isinstance(item, dict) and str(item.get("pluginId", "")).startswith("star-code@")]
    failed = [plugin for plugin in ours if (_run_codex("plugin", "remove", plugin, "--json") or (1,))[0]]
    if failed:
        return {"done": False, "hooks_removed": cleared,
                "next": "If Codex still lists Star Code in Plugins, run: codex plugin remove " + failed[0]}
    return {"done": True, "hooks_removed": cleared, "removed_from_codex": ours}
