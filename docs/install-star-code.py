"""Install the published Star Code beta for every project (global), or into the current project with --project."""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import stat
import subprocess
import sys
import tempfile
import urllib.request
import zipfile


RELEASE = "v0.4"
ARCHIVE_URL = "https://starlight-gaming.github.io/star-code/experimental/star-code-beta.zip"
ARCHIVE_SHA256 = "60c45d14a5cab3e64a74af9dd5f3180f3f3a2cc3e3332c7126f03ef4bba58298"
ARCHIVE_BYTES = 644798
ACTIVATION = {
    "antigravity": "Open this local project in Antigravity. Check that Star Code is enabled in Customizations under Installed, then open a fresh project conversation.",
    "chatgpt": "Open this project in Codex and start a new chat. To add Star Code to the plugin picker, select Star Code from its marketplace in Plugins and click Install.",
    "claude": "Open this project in Claude Desktop's Code tab and start a fresh local code session. Type /star-start or describe your project idea there.",
    "opencode": "Open this project in OpenCode Desktop or start its terminal client in this directory. Start a fresh session and describe your idea.",
}
# A global install is in the app's own folders in your home folder, so it works in every project.
GLOBAL_ACTIVATION = {
    "antigravity": "Quit Antigravity fully and open it again, so it loads Star Code. Then check that Star Code is turned on in Customizations under Installed, and start a new conversation in any project.",
    "chatgpt": "Quit Codex fully and open it again. Then approve Star Code's hooks in Settings > Hooks (or Review hooks when Codex asks), and start a new chat in any project.",
    "claude": "Start a fresh Claude Code session in any project. Type /star-start or describe your project idea there.",
    "opencode": "Quit OpenCode fully and open it again, so it loads Star Code. Then start a new session in any project.",
}
# The first line of a finished install, once the clean-up and the install are done (the end of DACI).
APP_NAMES = {"antigravity": "Google Antigravity", "chatgpt": "Codex", "claude": "Claude Code", "opencode": "OpenCode"}
GLOBAL_PLACES = {
    "antigravity": "~/.gemini/config/plugins/star-code",
    "chatgpt": "~/.codex (plugin and AGENTS.md) and ~/.agents/plugins/marketplace.json",
    "claude": "~/.claude",
    "opencode": "~/.config/opencode",
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def archive_bytes(local):
    if local is None:
        opener = urllib.request.build_opener(NoRedirect())
        stream = opener.open(ARCHIVE_URL, timeout=30)
    else:
        if local.resolve() != local.absolute() or not local.is_file():
            raise ValueError("Choose a regular local copy of the published archive.")
        stream = local.open("rb")
    with stream:
        data = stream.read(ARCHIVE_BYTES + 1)
    if len(data) != ARCHIVE_BYTES or hashlib.sha256(data).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("The archive differs from the published beta. No package code was executed.")
    return data


def extract_archive(data, bundle):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist():
            relative = PurePosixPath(info.filename)
            if (relative.is_absolute() or str(relative) != info.filename
                    or ".." in relative.parts or "\\" in info.filename or ":" in info.filename
                    or not stat.S_ISREG(info.external_attr >> 16)):
                raise ValueError("Unexpected archive member.")
            path = bundle.joinpath(*relative.parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as output:
                output.write(archive.read(info))


def package_installer(bundle, project, adapter, operation, *extra):
    """Run the release's install.py. project None installs globally (once for every project)."""
    # Isolated Python omits the script directory. Add only the verified release.
    entry = ("import runpy, sys; from pathlib import Path; "
             "root = sys.argv.pop(1); sys.path.insert(0, root); "
             "runpy.run_path(str(Path(root) / 'install.py'), run_name='__main__')")
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", entry, str(bundle), operation, adapter,
         *([str(project)] if project is not None else ["--global", "--workspace", str(Path.cwd())]), *extra],
        cwd=bundle, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or f"Package installer exited with status {result.returncode}.")
    return json.loads(result.stdout)


def install(adapter, local, preview_only, approve=None, per_project=False, another_app=False):
    project = Path.cwd() if per_project else None
    if per_project and (project.parent == project or project == Path.home().resolve()):
        raise ValueError("Open the specific project you want to use before running setup, "
                         "or leave out --project to install Star Code for every project.")
    staging_parent = Path(tempfile.gettempdir()).resolve()
    if per_project and staging_parent.is_relative_to(project):
        raise ValueError("Choose a temporary directory separate from this project.")
    data = archive_bytes(local)
    with tempfile.TemporaryDirectory(prefix="star-code-setup-", dir=staging_parent) as temporary:
        bundle = Path(temporary)
        extract_archive(data, bundle)
        other = ["--for-another-app"] if another_app else []
        # DACI: Detect and Announce happen in the release's install.py, before anything is cleaned or installed.
        preview = package_installer(bundle, project, adapter, "preview", *other)
        where = "this project" if per_project else "every project"
        report = {"announce": preview.get("announce", f"Installing for {APP_NAMES[adapter]}"), "version": RELEASE, "adapter": adapter, "scope": "project" if per_project else "global",
                  "archive_sha256": ARCHIVE_SHA256}
        if preview_only:
            report.update(result=f"Star Code {RELEASE[1:]} (build {ARCHIVE_SHA256[:8]}) is ready to install for {where} in {APP_NAMES[adapter]}. "
                                 "Nothing was installed.", preview=preview)
            if not per_project:
                report["installs_into"] = GLOBAL_PLACES[adapter]
            return report
        if preview.get("approval") and approve != preview["approval"]:
            # A clean install backs up and removes what overlaps. That needs the user's yes to this exact list.
            report.update(status="waiting for your yes", needs_your_yes=preview["needs_your_yes"],
                          ask=preview["ask"], approval=preview["approval"],
                          next="Show the user this list and ask. Only after a yes, run the same command again "
                               "with --approve and this approval code. After a no, change nothing.")
            return report
        outcome = package_installer(bundle, project, adapter, "install", *other,
                                    *(["--approve", approve] if preview.get("approval") else []))
        # The frozen preview re-renders the adapter, validates its receipt and hashes each file.
        verified = package_installer(bundle, project, adapter, "check")
        if (verified["summary"] != "already installed" or not verified["files"]
                or verified["files"] != preview["files"] or verified["files"] != outcome["files"]):
            raise ValueError("The installed files could not be verified against the release. Inspect the project receipt.")
        # Lead with the welcome (first install only), then one plain sentence and the next step. The checksums and counts sit under details.
        if outcome.get("welcome_screen"):  # only the first install for this app shows the whole welcome screen
            report = {**({"show_first": outcome["show_first"]} if outcome.get("show_first") else {}),
                      "welcome_screen": outcome["welcome_screen"], **report}
        report["status"] = outcome["summary"]
        report["result"] = (f"Star Code {RELEASE[1:]} (build {ARCHIVE_SHA256[:8]}) is installed for {where} in {APP_NAMES[adapter]}, "
                            f"and all {len(verified['files'])} files match the release.")
        report["next"] = (ACTIVATION if per_project else GLOBAL_ACTIVATION)[adapter]
        codex = outcome.get("codex")
        if isinstance(codex, dict) and codex.get("next"):
            report["next"] = codex["next"]
        for key in ("codex", "private_terms", "self_test", "replaced", "removed", "backup", "restore"):
            if key in outcome:
                report[key] = outcome[key]
        report["details"] = {"files_checked": len(verified["files"]),
                             "receipt": (f".star-code-install-{adapter}.json" if per_project
                                         else f"~/.star-code-install-{adapter}.json"),
                             "installs_into": "this project" if per_project else GLOBAL_PLACES[adapter]}
        return report

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adapter", choices=sorted(ACTIVATION))
    parser.add_argument("--archive", type=Path, help="use a local copy of the exact published ZIP")
    parser.add_argument("--preview-only", action="store_true", help="show the paths without installing")
    parser.add_argument("--project", action="store_true",
                        help="install into the current project only, instead of once for every project")
    parser.add_argument("--approve", metavar="CODE",
                        help="the approval code shown with the list of what will be backed up and removed, "
                             "given only after the user says yes")
    parser.add_argument("--for-another-app", dest="another_app", action="store_true",
                        help="only when the person asked to install for an app other than the one this runs in")
    args = parser.parse_args()
    if sys.version_info < (3, 9) or not sys.flags.isolated:
        parser.exit(1, "Run setup with an isolated Python 3.9 or later interpreter (-I -B).\n")
    try:
        report = install(args.adapter, args.archive, args.preview_only, args.approve, args.project, args.another_app)
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as error:
        parser.exit(1, f"Setup stopped: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
