"""Run Star Code's tests for one platform: the shared tests and that platform's own, nothing else.

    python3 -B tests/run.py claude        # Claude Code and the Claude desktop app
    python3 -B tests/run.py chatgpt       # Codex and the ChatGPT desktop app (codex works too)
    python3 -B tests/run.py antigravity   # Google Antigravity
    python3 -B tests/run.py opencode      # OpenCode
    python3 -B tests/run.py all           # every platform, as CI does

Extra words go to unittest, for example -v or -k sudo.
"""

import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0].startswith("-"):
        raise SystemExit(__doc__)
    os.environ["STAR_CODE_TEST_PLATFORM"] = argv.pop(0)
    os.chdir(ROOT)
    sys.path[:0] = [str(ROOT), str(HERE)]
    import platforms  # noqa: E402  (checks the name)
    platforms.selected()
    program = unittest.main(module=None, argv=["run.py", "discover", "-s", str(HERE), "-t", str(HERE), *argv],
                            exit=False)
    raise SystemExit(0 if program.result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
