"""Build the four offline Star Code beta downloads from their published inputs."""
import argparse
import hashlib
import io
import os
from pathlib import Path
import stat
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
VERSION = "v0.4"
FROZEN = {
    "install-star-code.py": "be127a1fca701f65f07ef658b7c5475ffc54020a4b218712da14c792eda0b0cd",
    "star-code-beta.zip": "637ec85ff95b4d3677d7ff19109ad186cdeedee09b3909931660c2d7cd378938",
}
# Asset suffix, pinned adapter ID, display name, the platform's own install guide, and app-specific activation.
KITS = (
    ("codex", "chatgpt", "Codex", "CHATGPT-INSTALL.md",
     "Open this project in Codex and start a fresh chat. To add Star Code to the plugin picker, open Plugins, select Star Code from its marketplace, and click Install."),
    ("claude-code", "claude", "Claude Code", "CLAUDE-INSTALL.md",
     "Open this project in Claude Desktop's Code tab, or start Claude Code in the project. Start a fresh local code session and describe your idea, or enter /star-start."),
    ("antigravity", "antigravity", "Google Antigravity", "ANTIGRAVITY-INSTALL.md",
     "Open this local project in Antigravity. Check that Star Code is enabled under Customizations, Installed, and start a fresh conversation in the project."),
    ("opencode", "opencode", "OpenCode", "OPENCODE-INSTALL.md",
     "Open this project in OpenCode Desktop, or start OpenCode in the project folder. Begin a fresh session and describe your idea, or enter /star-start."),
)

# What changes between Windows, macOS and Linux; each kit carries all three.
OS_GUIDES = ("WINDOWS.md", "MAC.md", "LINUX.md")

SETUP = '''"""Install Star Code for @DISPLAY@ from the files in this download."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="existing project directory")
    parser.add_argument("--preview-only", action="store_true", help="list the paths without installing")
    parser.add_argument("--approve", metavar="CODE", help="your yes to the list setup showed, with its approval code")
    args = parser.parse_args()
    if sys.version_info < (3, 9) or not sys.flags.isolated:
        parser.exit(1, "Run setup with Python 3.9 or newer and the -I -B options. See README.txt.\\n")

    kit = Path(__file__).resolve().parent
    supplied = args.project.expanduser().absolute()
    project = Path(os.path.abspath(supplied))
    if (not project.is_dir() or supplied.resolve() != project
            or any(path.is_symlink() for path in (supplied, *supplied.parents))):
        parser.exit(1, "Choose the real path to an existing project directory.\\n")
    if project == kit:
        parser.exit(1, "Choose your project folder instead of this extracted installer folder.\\n")

    helper = kit / "install-star-code.py"
    if (helper.is_symlink() or not helper.is_file()
            or hashlib.sha256(helper.read_bytes()).hexdigest() != "@HELPER_HASH@"):
        parser.exit(1, "The bundled installer differs from the published helper. Extract a fresh copy.\\n")
    command = [sys.executable, "-I", "-S", "-B", str(helper), "@ADAPTER@",
               "--archive", str(kit / "star-code-beta.zip")]
    if args.preview_only:
        command.append("--preview-only")
    if args.approve:
        command += ["--approve", args.approve]
    return subprocess.run(command, cwd=project).returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except OSError as error:
        sys.exit(f"Setup stopped: {error}")
'''

README = '''Star Code {version} for {display}

1. Extract this entire download into its own folder. Open a terminal in that
   extracted folder. You need Python 3.9 or later and an existing project on
   a filesystem that supports hard links. Installation works offline.

2. Replace the example project path with your own folder. Keep the quotes.
   macOS or Linux:  python3 -I -B setup.py "../My Project"
   Windows:         py -3 -I -B setup.py "..\\My Project"
   If the Windows launcher is unavailable, use python instead of py -3 with
   an installed Python 3.9 or later. Add --preview-only to see the file list
   before installing. Run the command without that option to install.
   If setup lists earlier Star Code files, overlapping plugins or
   instruction sections and asks whether you allow removing them, nothing
   has changed yet. To allow it, run the same command again with
   --approve and the approval code it showed. Everything removed is backed
   up first. {guide} explains each step. WINDOWS.md, MAC.md and LINUX.md
   say what is different on each system (Windows is not yet tested on a
   real Windows desktop).

3. {activate}

The installer checks the packaged beta, previews changes, and verifies each
installed file against its receipt. An existing conflicting file stops setup.
The verification result covers files on disk. Open a fresh project session to
use them in your app.
'''


def digest(data):
    return hashlib.sha256(data).hexdigest()


def frozen_inputs():
    inputs = {}
    for name, expected in FROZEN.items():
        path = ROOT / "docs" / name
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"Missing regular published input: {name}")
        data = path.read_bytes()
        if digest(data) != expected:
            raise ValueError(f"Published input digest mismatch: {name}")
        inputs[name] = data
    return inputs


def build_kit(inputs, adapter, display, guide, activate):
    script = SETUP.replace("@ADAPTER@", adapter).replace("@DISPLAY@", display)
    script = script.replace("@HELPER_HASH@", FROZEN["install-star-code.py"])
    readme = README.format(version=VERSION, display=display, activate=activate, guide=guide)
    members = {**inputs, "setup.py": script.encode("utf-8"), "README.txt": readme.encode("utf-8"),
               guide: (ROOT / guide).read_bytes(),
               **{name: (ROOT / name).read_bytes() for name in OS_GUIDES}}
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, data in sorted(members.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            compression = zipfile.ZIP_STORED if name == "star-code-beta.zip" else zipfile.ZIP_DEFLATED
            archive.writestr(info, data, compress_type=compression, compresslevel=9)
    return output.getvalue()


def matches_or_absent(path, data):
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.read_bytes() != data)):
        raise ValueError(f"An existing item differs from the requested kit: {path.name}")
    return path.exists()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist/manual-v0.4")
    output = parser.parse_args().output.absolute()
    if output.resolve() != Path(os.path.abspath(output)):
        parser.exit(1, "Choose a regular destination directory.\n")
    inputs = frozen_inputs()
    kits = {f"star-code-{name}.zip": build_kit(inputs, adapter, display, guide, activate)
            for name, adapter, display, guide, activate in KITS}
    for name, data in kits.items():
        matches_or_absent(output / name, data)
    output.mkdir(parents=True, exist_ok=True)
    for name, data in kits.items():
        destination = output / name
        if not matches_or_absent(destination, data):
            with tempfile.TemporaryDirectory(dir=output) as staging:
                staged = Path(staging, name)
                staged.write_bytes(data)
                try:
                    os.link(staged, destination)
                except FileExistsError:
                    matches_or_absent(destination, data)
        print(f"{digest(data)}  {name}  ({len(data)} bytes)")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
