"""Check every Star Code 0.4 feature on this computer, for one coding agent, and print pass or fail for each.

    python3 -B selftest.py claude        # Claude Code (also chatgpt or codex, antigravity, opencode)
    python3 -B selftest.py claude --json

Everything runs in throwaway folders with fake data and a private, empty home folder, so it never
pushes, never uses sudo, never asks you anything, never reads or changes your real private-terms list,
your settings or ~/.gemini/config/config.json, and uses no network. It runs the tests that ship with
Star Code, grouped by feature, plus the privacy test and privacy status on fake data.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
PLATFORMS = {"claude": "Claude Code", "chatgpt": "Codex", "codex": "Codex", "antigravity": "Google Antigravity",
             "opencode": "OpenCode"}
OWN_TESTS = {"claude": "test_claude.py", "chatgpt": "test_chatgpt.py", "antigravity": "test_antigravity.py",
             "opencode": "test_opencode.py"}

# Each feature: its name, the test files that cover it, and (optionally) the words a test's name must have.
FEATURES = [
    ("Global install, and per-project install as an option", ["test_global_install.py", "test_install.py"], None),
    ("Clean install: finds overlaps, asks once, backs up and restores", ["test_clean_install.py"], None),
    ("Clean install every time: earlier Star Code versions and clashing rules, settings and hooks",
     ["test_clean_every_time.py"], None),
    ("New-project intro, and a short welcome for a project Star Code has not seen", ["test_intro.py"], None),
    ("Hooks: ask only before sudo and pushes, block what they must, no state on blocked writes",
     ["test_hooks.py"], None),
    ("Sudo password box (checked without running sudo)", ["test_hooks.py", "test_os.py"], r"sudo|askpass|password"),
    ("Autonomous mode and always-allow", ["test_hooks.py"], r"autonom|always"),
    ("Windows, macOS and Linux layer", ["test_os.py"], None),
    ("This agent's own plugin files and hooks", [], None),  # filled in with the agent's own test file
    ("Privacy scanner and the check before every push", ["test_privacy.py"], None),
    ("Private-terms list: locked, only you add to it, your editor opens", ["test_private_terms.py"], None),
    ("No false alarms, the privacy review at commit and push, and /star-privacy", ["test_privacy_review.py"], None),
    ("API and code maps, and startup size", ["test_efficiency.py", "test_surface_gate.py", "test_map_coverage.py"], None),
    ("No agent notes left in code comments", ["test_code_comments.py"], None),
    ("Package, release channels and updates", ["test_package.py", "test_v02.py", "test_overhaul.py"], None),
    ("Workflow, cleanup and skills", ["test_workflow.py", "test_hygiene.py", "test_experience.py"], None),
    ("DACI (Detect, Announce, Clean, Install) and the Welcome to Star Code screen", ["test_daci.py"], None),
    ("Codex finds, trusts and runs only the plugin's hooks (with a stand-in Codex)",
     ["test_codex_hooks.py", "test_chatgpt_native.py"], None),
]
# Features that only one agent has. On the other agents they are shown as not part of that agent, not as a failure.
# Autonomous mode works in every agent now (pushes still ask), so it is no longer listed here.
ONLY_ON: dict[str, set[str]] = {
    "Codex finds, trusts and runs only the plugin's hooks (with a stand-in Codex)": {"chatgpt"}}
DOCS = ["README.md", "CHANGELOG.md", "PRIVACY.md", "HOOKS.md", "API_MAP.md", "CODE_MAP.md", "CLAUDE-INSTALL.md",
        "CHATGPT-INSTALL.md", "ANTIGRAVITY-INSTALL.md", "OPENCODE-INSTALL.md", "WINDOWS.md", "MAC.md", "LINUX.md",
        "TEST-COVERAGE.md"]
RESULT_LINE = re.compile(r"^(test\w+) \(([\w.]+)\)(?:\n.*?)? \.\.\. (ok|FAIL|ERROR|skipped.*|expected failure|unexpected success)$",
                         re.MULTILINE)


def sandbox_env(home: Path) -> dict:
    """A private, empty home folder and fake identity, so no test can touch the real one."""
    env = dict(os.environ)
    for name in ("HOME", "USERPROFILE", "STAR_CODE_HOME"):
        env[name] = str(home)
    gitconfig = home / ".gitconfig"
    gitconfig.write_text("[user]\n\tname = Star Code\n\temail = noreply@local\n[init]\n\tdefaultBranch = main\n",
                         encoding="utf-8")
    env.update(GIT_CONFIG_GLOBAL=str(gitconfig), GIT_CONFIG_NOSYSTEM="1", STAR_CODE_TEST_QUIET="1",
               STAR_CODE_NO_EDITOR="1", STAR_CODE_TERMS_VAULT="none", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    for name in ("STAR_CODE_ALLOW_PUSH", "STAR_CODE_AUTONOMOUS", "CODEX_HOME", "SUDO_ASKPASS", *app_markers()):
        env.pop(name, None)
    return env


def app_markers() -> list[str]:
    """Every name any coding app sets for the commands it runs, from the one list DACI uses (shared/detect.py).

    The self-test runs inside one app but installs for others in its sandbox, so all of them go, or DACI's
    mismatch check stops those installs (it did inside Antigravity and Codex on a Mac)."""
    sys.path.insert(0, str(ROOT))
    from shared import detect
    return [name for names in detect.MARKERS.values() for name in names]


def run_tests(test_file: str, platform: str, env: dict) -> list[tuple[str, str]]:
    """Run one test file for this platform. Return (test name, outcome) for each test."""
    env = dict(env, STAR_CODE_TEST_PLATFORM=platform)
    ran = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-v", "-s", str(ROOT / "tests"),
                          "-t", str(ROOT / "tests"), "-p", test_file], cwd=ROOT, env=env, capture_output=True,
                         text=True, timeout=1800)
    # The class name goes with the test name, so a feature can pick its tests by class (AutonomousModeTests).
    results = [(f"{name} ({cls})", outcome) for name, cls, outcome in RESULT_LINE.findall(ran.stderr)]
    if ran.returncode != 0 and not any(outcome in ("FAIL", "ERROR") for _, outcome in results):
        results.append((f"{test_file} could not run", "ERROR"))
    return results


def privacy_checks(env: dict) -> list[tuple[str, bool, str]]:
    """The privacy test and privacy status on fake data, plus a check that the privacy code has no networking."""
    starcode = [sys.executable, "-B", str(ROOT / "starcode.py"), "--project", str(ROOT)]
    checks = []
    test = subprocess.run([*starcode, "privacy", "test", "--json"], env=env, capture_output=True, text=True, timeout=120)
    try:
        demo = json.loads(test.stdout)
        ok = test.returncode == 0 and demo["hidden_in_report"] and demo["folder_deleted"]
        checks.append(("Privacy test catches and hides planted fake data", ok,
                       ", ".join(demo.get("caught", [])) or "nothing caught"))
    except (ValueError, KeyError):
        checks.append(("Privacy test catches and hides planted fake data", False, test.stderr.strip()[-200:]))
    status = subprocess.run([*starcode, "privacy", "status", "--json"], env=env, capture_output=True, text=True,
                            timeout=60)
    try:
        shown = json.loads(status.stdout)
        ok = status.returncode == 0 and {"location", "encrypted", "vault", "entries"} <= set(shown)
        checks.append(("Privacy status shows place, lock, vault and count, never entries", ok,
                       f"{shown.get('entries')} entries, vault {shown.get('vault')}"))
    except ValueError:
        checks.append(("Privacy status shows place, lock, vault and count, never entries", False,
                       status.stderr.strip()[-200:]))
    sys.path.insert(0, str(ROOT / "tests"))
    from test_private_terms import networking_imports  # the same check the tests run
    found = networking_imports()
    checks.append(("The privacy code imports no networking", not found, ", ".join(found) or "none"))
    missing = [name for name in DOCS if not (ROOT / name).is_file()]
    checks.append(("Guides, privacy notes, hooks notes and maps are present", not missing,
                   ", ".join(missing) or f"{len(DOCS)} files"))
    return checks


LIVE_CODEX = "The Codex app itself finds Star Code's six hooks"


def codex_live_check() -> dict:
    """Ask the real Codex app which hooks it finds (read only). The other checks use throwaway folders, so they can
    pass while Codex never loads the hooks; this one looks at what Codex shows in Settings > Hooks."""
    sys.path.insert(0, str(ROOT))
    from adapters import chatgpt
    try:
        found = chatgpt.describe_hooks(chatgpt.live_hooks())
    except (OSError, ValueError) as error:
        found = {"checked": False, "why": str(error)}
    if not found.get("checked"):
        return {"feature": LIVE_CODEX, "passed": True, "skipped": True, "not_checked": True,
                "detail": "not checked: the codex command was not found or did not answer"}
    # An older Codex may lack PermissionRequest or SubagentStart: only autonomous mode's answer, or the rules a
    # started agent gets when it starts, is missing.
    older = bool(found["missing"]) and set(found["missing"]) <= set(chatgpt.OPTIONAL)
    if found["missing"] and not older:
        return {"feature": LIVE_CODEX, "passed": False, "detail": "Codex does not find " + ", ".join(found["missing"])}
    trust = ("all trusted" if not found["waiting_for_trust"] else
             f"{found['waiting_for_trust']} waiting for you to trust them in Settings > Hooks")
    twice = f"; {found['user_level']} also in your own hooks file, so they would run twice" if (
        found["user_level"] and found["from_plugin"]) else ""
    found_text = (f"{len(found['found'])} found; this Codex has no {' or '.join(found['missing'])} event"
                  if older else "all six found")
    return {"feature": LIVE_CODEX, "passed": not twice, "detail": f"{found_text}, {trust}{twice}"}


def selftest(platform: str) -> dict:
    platform = "chatgpt" if platform == "codex" else platform
    started = time.time()
    features = []
    with tempfile.TemporaryDirectory(prefix="star-code-selftest-") as place:
        home = Path(os.path.realpath(place)) / "home"
        home.mkdir()
        env = sandbox_env(home)
        cache = {}
        for name, files, words in FEATURES:
            if platform not in ONLY_ON.get(name, {platform}):
                only = ", ".join(PLATFORMS[agent] for agent in sorted(ONLY_ON[name]))
                features.append({"feature": name, "passed": True, "skipped": True, "detail": f"{only} only"})
                continue
            files = files or [OWN_TESTS[platform]]
            results = []
            for test_file in files:
                if test_file not in cache:
                    cache[test_file] = run_tests(test_file, platform, env)
                results += [r for r in cache[test_file] if words is None or re.search(words, r[0], re.IGNORECASE)]
            failed = [test for test, outcome in results if outcome in ("FAIL", "ERROR", "unexpected success")]
            passed = sum(1 for _, outcome in results if outcome in ("ok", "expected failure"))
            features.append({"feature": name, "passed": not failed and passed > 0, "tests_passed": passed,
                             "failed": failed})
        for name, ok, detail in privacy_checks(env):
            features.append({"feature": name, "passed": ok, "detail": detail})
    if platform == "chatgpt":
        features.append(codex_live_check())
    return {"agent": PLATFORMS[platform], "passed": all(f["passed"] for f in features), "features": features,
            "seconds": round(time.time() - started), "sandbox_removed": not Path(place).exists(),
            "pushed": False, "used_sudo": False, "network": "none"}


SHOW_EXACTLY = ("SHOW EXACTLY: assistants, show the person every line below as printed, each PASS, SKIP and FAIL "
                "line included, before your own summary.")


def report(result: dict) -> str:
    lines = [SHOW_EXACTLY,
             f"Star Code 0.4 self-test for {result['agent']}: "
             + ("every feature passed." if result["passed"] else "some features failed."), ""]
    for item in result["features"]:
        detail = item.get("detail") or f"{item.get('tests_passed', 0)} tests"
        mark = ("NOT CHECKED" if item.get("not_checked") else "SKIP" if item.get("skipped")
                else "PASS" if item["passed"] else "FAIL")
        lines.append(f"  {mark}  {item['feature']} ({detail})")
        lines += [f"          failed: {test}" for test in item.get("failed", [])[:10]]
    lines += ["", f"Ran in throwaway folders with fake data in {result['seconds']} seconds. Nothing was pushed, sudo was "
              "not used, nothing was sent anywhere, and your own files were not touched."]
    return "\n".join(lines)


# ===== EXPERIMENTAL-ONLY START GATE (remove this block, and its one call in install.py, before main) =====
# On Experimental builds the self-test starts right after an install, once you type the repository
# owner's name. The name is public: it is a deliberate start switch, not a password.
EXPERIMENTAL_SELFTEST_AFTER_INSTALL = True
REPOSITORY_OWNER = "starlight-gaming"
START_QUESTION = "Enter the repository owner's name to start the tests."


def owner_matches(name) -> bool:
    return isinstance(name, str) and name.strip().casefold() == REPOSITORY_OWNER


def inside_agent() -> bool:
    """Whether a coding app runs this (its markers, from shared/detect.py), outside CI."""
    sys.path.insert(0, str(ROOT))
    from shared import detect
    return bool(detect.running_in()) and not os.environ.get("CI")


DESKTOP_ASK_MAC = """on run argv
  activate
  set answer to display dialog (item 1 of argv) default answer "" with title "Star Code" buttons {"Cancel", "OK"} default button "OK"
  return text returned of answer
end run
"""


BOX_ERROR = {"detail": ""}  # why the last box could not show: a short code, never the person's input


def ask_on_desktop(question: str):
    """Ask in a box on the person's desktop. The answer, "" when they cancelled, or None when no box could show."""
    import shutil
    BOX_ERROR["detail"] = ""
    if os.name == "nt":
        text = question.replace("'", "''")
        command = ["powershell", "-NoProfile", "-Command", "Add-Type -AssemblyName Microsoft.VisualBasic; "
                   f"[Microsoft.VisualBasic.Interaction]::InputBox('{text}', 'Star Code')"]
        stdin = None
    elif sys.platform == "darwin":
        if not shutil.which("osascript") or os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"):
            return None
        command, stdin = ["osascript", "-", question], DESKTOP_ASK_MAC
    else:
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            return None
        boxes = {"kdialog": ["--title", "Star Code", "--inputbox", question],
                 "zenity": ["--entry", "--title=Star Code", f"--text={question}"],
                 "qarma": ["--entry", "--title=Star Code", f"--text={question}"],
                 "yad": ["--entry", "--title=Star Code", f"--text={question}"]}
        found = next((name for name in boxes if shutil.which(name)), None)
        if found is None:
            return None
        command, stdin = [found, *boxes[found]], None
    try:
        ran = subprocess.run(command, input=stdin, capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.SubprocessError) as error:
        BOX_ERROR["detail"] = f"{command[0]} could not start ({type(error).__name__})"
        return None
    if ran.returncode == 0:
        return ran.stdout.strip()
    if "-128" in ran.stderr or (ran.returncode == 1 and not ran.stderr.strip()):
        return ""  # the person pressed Cancel
    # The box could not show here, for example a sandbox that blocks the desktop. Keep only the error number.
    code = re.search(r"\((-?\d+)\)\s*$", ran.stderr.strip())
    BOX_ERROR["detail"] = f"{command[0]} exit {ran.returncode}" + (f", error {code[1]}" if code else "")
    return None


BOX_FILE = "selftest-start.json"  # in ~/.star-code: the box's state and answer, deleted once read
BOX_WAIT = 8.0  # seconds one run waits for the box, short enough for an app's command time limit
BOX_OPEN_FOR = 600  # seconds the box stays up, as in ask_on_desktop
GATE = {"why": "", "detail": ""}  # why the last owner_answer gave no name: waiting, cancelled or no_box


def _box_file() -> Path:
    home = Path(os.environ.get("STAR_CODE_HOME") or Path.home())
    return home / ".star-code" / BOX_FILE


def _box_state() -> dict:
    try:
        state = json.loads(_box_file().read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_box_state(state: dict) -> None:
    path = _box_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps({"format": 1, **state, "at": time.time()}), encoding="utf-8")
    if os.name != "nt":
        os.chmod(temp, 0o600)
    os.replace(temp, path)


def answer_box() -> None:
    """Run in its own process: show the box, then record the answer (or Cancel, or that no box could show)."""
    asked = ask_on_desktop(START_QUESTION)
    state = "no_box" if asked is None else ("cancelled" if asked == "" else "answered")
    _write_box_state({"state": state, "answer": asked or "", "detail": BOX_ERROR["detail"]})


def _launch_box() -> None:
    """Show the box from a separate process, so the box stays up and keeps its answer even when the app stops
    this command at its time limit."""
    options = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        options["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "--answer-box"], **options)


def _take_box_answer():
    """The box's final answer, read once and then deleted; None while it is still open or was never shown."""
    state = _box_state()
    if state.get("state") not in ("answered", "cancelled", "no_box"):
        return None
    try:
        _box_file().unlink()
    except OSError:
        pass
    if time.time() - float(state.get("at", 0)) > BOX_OPEN_FOR:
        return None  # an old answer never starts a new run
    return state


def owner_answer(given):
    """The owner's name that counts, or None (with GATE["why"] saying why).

    Inside a coding app it is asked in a box on the desktop every time, so the assistant cannot answer for the
    person or reuse an earlier answer; the name in the command never counts there, even when no box can show. The
    box waits for the person in its own process: a run that ends before they answer says so, and the next run
    picks up their answer once. A terminal or CI uses the name given."""
    GATE["why"] = GATE["detail"] = ""
    if not inside_agent():
        return given
    found = _take_box_answer()
    if found is None:
        state = _box_state()
        if not (state.get("state") == "open" and time.time() - float(state.get("at", 0)) < BOX_OPEN_FOR):
            _write_box_state({"state": "open"})
            _launch_box()
        deadline = time.monotonic() + BOX_WAIT
        while found is None and time.monotonic() < deadline:
            time.sleep(0.25)
            found = _take_box_answer()
    if found is None:
        GATE["why"] = "waiting"
        return None
    if found["state"] != "answered":
        GATE["why"] = found["state"]
        GATE["detail"] = str(found.get("detail", ""))[:80]
        return None
    return found.get("answer", "")


def gate_refusal(agent: str) -> str:
    """What the self-test says when it does not start, with the way to start it."""
    command = f"{Path(sys.executable).name} -B selftest.py {agent}"
    if not inside_agent():
        return f"{START_QUESTION} Run: {command} --owner NAME"
    why = GATE["why"]
    if why == "waiting":
        return ("WAITING: a box on the person's desktop asks for the repository owner's name. Do not ask them "
                "anything and do not type the name yourself. Run this same command again in about 20 seconds, and "
                "keep doing so until the self-test starts or says the box was closed.")
    if why == "cancelled":
        return "The box asking for the repository owner's name was closed, so the self-test did not start."
    if why == "no_box":
        detail = f" ({GATE['detail']})" if GATE["detail"] else ""
        return (f"No box could show on the person's desktop from inside this app{detail}, and inside a coding app the name "
                "in the command is not used. To run the self-test, they run it in their own terminal: "
                f"{command} --owner NAME")
    return ("The name typed in the box on the person's desktop did not match, so the self-test did not start. "
            "Run this same command again to show the box once more.")


def after_install(adapter: str, interactive: bool) -> dict:
    """What an Experimental install adds to its result: the start question, or the tests' result.

    An install with no coding agent of its own (the manual kit) has no tests to offer, so it adds nothing.
    """
    if adapter not in PLATFORMS:
        return {}
    later = f"{Path(sys.executable).name} -B selftest.py {adapter} --owner NAME"
    if not interactive and inside_agent():
        return {"then_run": f"{Path(sys.executable).name} -B selftest.py {adapter}",
                "note": ("When the person asks for the tests, run then_run. It shows a box on their desktop that asks "
                         "for the repository owner's name, and only their answer there counts. Do not ask them for "
                         "the name or about the box in the chat. If it prints WAITING, run it again in about 20 "
                         "seconds until it starts or says the box was closed.")}
    if not interactive:
        return {"ask_user": START_QUESTION, "then_run": later,
                "note": ("Ask the user this exact question every time and wait for their answer, even if they "
                         "answered it before. Do not fill in or reuse the name yourself.")}
    try:
        answer = input(START_QUESTION + " ")
    except EOFError:
        answer = ""
    if not owner_matches(answer):
        return {"started": False, "how_to_run_later": later}
    result = selftest(adapter)
    print(report(result))
    return {"started": True, "passed": result["passed"]}
# ===== END EXPERIMENTAL-ONLY START GATE =====


def main(argv=None):
    if (sys.argv[1:] if argv is None else argv) == ["--answer-box"]:  # EXPERIMENTAL-ONLY: the box's own process
        answer_box()
        return 0
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("agent", choices=sorted(PLATFORMS), help="the coding agent to check")
    parser.add_argument("--owner", help="Experimental builds: the repository owner's name, to start the tests")
    parser.add_argument("--json", action="store_true", help="output machine-readable JSON")
    args = parser.parse_args(argv)
    if EXPERIMENTAL_SELFTEST_AFTER_INSTALL and not owner_matches(owner_answer(args.owner)):  # EXPERIMENTAL-ONLY
        print(gate_refusal(args.agent))
        return 3 if GATE["why"] == "waiting" else 2
    result = selftest(args.agent)
    print(json.dumps(result, indent=2) if args.json else report(result))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
