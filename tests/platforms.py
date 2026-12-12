"""Which platform's tests run.

Each platform (Claude Code, Codex, Google Antigravity, OpenCode) has its own tests, and testing one
platform never runs, sets up or loads another platform's tests. The tests every platform shares (the
hook engine, the installer, privacy, releases) always run.

Pick the platform with ``STAR_CODE_TEST_PLATFORM``: one of claude, chatgpt (or codex), antigravity,
opencode, a comma-separated list of them, or all. Without it, the tests run for the coding app they
are running in (the markers in ``shared/detect.py``, such as ``CLAUDECODE``, ``CODEX_THREAD_ID``,
``ANTIGRAVITY_AGENT`` and ``OPENCODE``), and for every platform anywhere else, such as a plain terminal or CI.
``python3 -B tests/run.py claude`` is the short way to run one platform.

Every test module ends with ``load_tests = platforms.load_tests``. A test belongs to one platform
when its module sets ``PLATFORM``, or when it or its class is marked with ``@platforms.only(...)``.

The tests use the real path of the temporary folder, since macOS reaches it through a link, and
they also get a private, empty home folder (``STAR_CODE_HOME``), so an install under test never
looks at or changes the real home folder's skills, plugins or settings.
"""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
import unittest

PLATFORMS = ("claude", "chatgpt", "antigravity", "opencode")
# The release ZIP holds the package and its tests, but not the repository's web site, tools, CI files or Git
# history. Its MANIFEST.sha256 shows the tests are running from it (the self-test after an install does).
RELEASE_PACKAGE = os.path.isfile(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                              "MANIFEST.sha256"))
NOT_IN_PACKAGE = "needs the full repository (web site, tools, CI files or Git history), which the release ZIP leaves out"
ALIASES = {"codex": "chatgpt", "claude-code": "claude", "chatgpt-desktop": "chatgpt", "google-antigravity": "antigravity"}
NAMES = {"claude": "Claude Code", "chatgpt": "Codex and the ChatGPT desktop app", "antigravity": "Google Antigravity",
         "opencode": "OpenCode"}
ENV = "STAR_CODE_TEST_PLATFORM"

# macOS keeps temporary folders behind a link (/var is /private/var) and Windows can hand out short
# 8.3 names. Star Code refuses project paths through links, so the tests use the real path.
_real_temp = os.path.realpath(tempfile.gettempdir())
tempfile.tempdir = _real_temp
for _name in ("TMPDIR", "TEMP", "TMP"):
    os.environ[_name] = _real_temp

if "STAR_CODE_HOME" not in os.environ:
    _home = tempfile.mkdtemp(prefix="star-code-test-home-")
    os.environ["STAR_CODE_HOME"] = _home
    atexit.register(shutil.rmtree, _home, True)


sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shared import detect as _detect  # noqa: E402  (the one list of app markers, the same one DACI uses)


def _find_running_app() -> tuple[str, ...] | None:
    running = _detect.running_in()
    if not running and os.environ.get("CODEX_HOME"):
        running = ["chatgpt"]
    return tuple(running[:1]) or None


# Read which app the tests run in once, then take the app markers away: the installer's DACI Detect step would
# otherwise stop every test install for another app (see shared/detect.py). The DACI tests set markers themselves.
_RUNNING_APP = _find_running_app()
for _name in [name for names in _detect.MARKERS.values() for name in names]:
    os.environ.pop(_name, None)


def _detected() -> tuple[str, ...] | None:
    return _RUNNING_APP


def selected() -> tuple[str, ...]:
    """The platforms whose tests run now."""
    raw = os.environ.get(ENV, "").strip().casefold()
    if not raw:
        return _detected() or PLATFORMS
    if raw == "all":
        return PLATFORMS
    chosen = []
    for word in raw.replace(" ", ",").split(","):
        if not word:
            continue
        name = ALIASES.get(word, word)
        if name not in PLATFORMS:
            raise SystemExit(f"{ENV}: unknown platform {word!r}. Use one of {', '.join(PLATFORMS)} or all.")
        if name not in chosen:
            chosen.append(name)
    return tuple(chosen) or PLATFORMS


def runs(platform: str) -> bool:
    return ALIASES.get(platform, platform) in selected()


def adapters() -> tuple[str, ...]:
    """The adapters a test that covers every platform should loop over: the selected ones and the manual setup."""
    return tuple(name for name in ("antigravity", "claude", "chatgpt", "opencode", "manual")
                 if name == "manual" or name in selected())


def in_repository(test):
    """Skip a test that reads files only the repository has, when it runs from the release ZIP."""
    return unittest.skipIf(RELEASE_PACKAGE, NOT_IN_PACKAGE)(test)


def only(*platforms: str):
    """Mark a test, or a whole test class, as one platform's own."""
    names = tuple(ALIASES.get(name, name) for name in platforms)
    unknown = [name for name in names if name not in PLATFORMS]
    if unknown:
        raise ValueError(f"Unknown platform: {', '.join(unknown)}")

    def mark(item):
        item._star_platforms = names
        return item
    return mark


def _platforms_of(test) -> tuple[str, ...] | None:
    method = getattr(test, getattr(test, "_testMethodName", ""), None)
    for holder in (method, type(test), sys.modules.get(type(test).__module__)):
        found = getattr(holder, "_star_platforms", None) if holder is not None else None
        if found:
            return found
        module_platform = getattr(holder, "PLATFORM", None) if isinstance(holder, type(sys)) else None
        if module_platform:
            return (module_platform,)
    return None


_said = False


def _say_once() -> None:
    global _said
    if not _said and os.environ.get("STAR_CODE_TEST_QUIET") != "1":
        _said = True
        names = ", ".join(NAMES[name] for name in selected())
        print(f"Star Code tests: shared tests and {names}.", file=sys.stderr)


def keep(suite: unittest.TestSuite) -> unittest.TestSuite:
    """The same suite without the tests of platforms that were not picked."""
    picked = set(selected())
    kept = unittest.TestSuite()
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            inner = keep(test)
            if inner.countTestCases():
                kept.addTest(inner)
            continue
        owners = _platforms_of(test)
        if owners is None or picked.intersection(owners):
            kept.addTest(test)
    return kept


def load_tests(loader, tests, pattern):
    """unittest's hook: load only the shared tests and the picked platforms' tests."""
    _say_once()
    return keep(tests)
