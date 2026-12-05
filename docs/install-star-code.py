"""Install the published Star Code beta into the current coding project."""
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


RELEASE = "v0.4-experimental"
ARCHIVE_URL = "https://starlight-gaming.github.io/star-code/experimental/star-code-beta.zip"
ARCHIVE_SHA256 = "d85fc97a2d694d9e718dca6c9813f256caeab8862ec131307e7b91458ea20132"
ARCHIVE_BYTES = 282508
ACTIVATION = {
    "antigravity": "Open this local project in Antigravity. Check that Star Code is enabled in Customizations under Installed, then open a fresh project conversation.",
    "chatgpt": "Open this project in Codex and start a new chat. To add Star Code to the plugin picker, select Star Code from its marketplace in Plugins and click Install.",
    "claude": "Open this project in Claude Desktop's Code tab and start a fresh local code session. Type /star-start or describe your project idea there.",
    "opencode": "Open this project in OpenCode Desktop or start its terminal client in this directory. Start a fresh session and describe your idea.",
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


def package_installer(bundle, project, adapter, operation):
    # Isolated Python omits the script directory. Add only the verified release.
    entry = ("import runpy, sys; from pathlib import Path; "
             "root = sys.argv.pop(1); sys.path.insert(0, root); "
             "runpy.run_path(str(Path(root) / 'install.py'), run_name='__main__')")
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", entry, str(bundle), operation, adapter, str(project)],
        cwd=bundle, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or f"Package installer exited with status {result.returncode}.")
    return json.loads(result.stdout)


def install(adapter, local, preview_only):
    project = Path.cwd()
    if project.parent == project or project == Path.home().resolve():
        raise ValueError("Open the specific project you want to use before running setup.")
    staging_parent = Path(tempfile.gettempdir()).resolve()
    if staging_parent.is_relative_to(project):
        raise ValueError("Choose a temporary directory separate from this project.")
    data = archive_bytes(local)
    with tempfile.TemporaryDirectory(prefix="star-code-setup-", dir=staging_parent) as temporary:
        bundle = Path(temporary)
        extract_archive(data, bundle)
        preview = package_installer(bundle, project, adapter, "preview")
        report = {"version": RELEASE, "archive_sha256": ARCHIVE_SHA256,
                  "adapter": adapter, "preview": preview}
        if preview_only:
            return report
        outcome = package_installer(bundle, project, adapter, "install")
        # The frozen preview re-renders the adapter, validates its receipt and hashes each file.
        verified = package_installer(bundle, project, adapter, "preview")
        if (verified["summary"] != "already installed" or not verified["files"]
                or verified["files"] != preview["files"] or verified["files"] != outcome["files"]):
            raise ValueError("The installed files could not be verified against the release. Inspect the project receipt.")
        report.update(status=outcome["summary"], verified_files=len(verified["files"]),
                      receipt=f".star-code-install-{adapter}.json",
                      activation=ACTIVATION[adapter], activation_verified=False)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adapter", choices=sorted(ACTIVATION))
    parser.add_argument("--archive", type=Path, help="use a local copy of the exact published ZIP")
    parser.add_argument("--preview-only", action="store_true", help="show project paths without installing")
    args = parser.parse_args()
    if sys.version_info < (3, 9) or not sys.flags.isolated:
        parser.exit(1, "Run setup with an isolated Python 3.9 or later interpreter (-I -B).\n")
    try:
        report = install(args.adapter, args.archive, args.preview_only)
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as error:
        parser.exit(1, f"Setup stopped: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
