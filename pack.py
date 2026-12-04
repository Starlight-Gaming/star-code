"""Build or verify the distribution using its explicit file list."""

import argparse
import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
INDEX = "package-files.json"
CHECKSUMS = "MANIFEST.sha256"
STAMP = (1980, 1, 1, 0, 0, 0)
SENSITIVE = (
    re.compile(rb"(?i)(?:/(?:Users|home)/|[a-z]:[\\/]Users[\\/])[^\s/\\]+"),
    re.compile(rb"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}"),
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(rb"https?://docs\.google\.com/document/d/[\w-]+"),
    re.compile(rb"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|AKIA[A-Z0-9]{16}|sk-[A-Za-z0-9_-]{32,})"),
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def member_name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._/-]+", value):
        raise ValueError(f"Invalid distribution path: {value!r}")
    path = PurePosixPath(value)
    if path.is_absolute() or str(path) != value or any(p in (".", "..") for p in path.parts):
        raise ValueError(f"Invalid distribution path: {value!r}")
    return path


def inspect_text(label, data, deny):
    if any(pattern.search(data) for pattern in SENSITIVE):
        raise ValueError(f"Sensitive-data pattern in {label}")
    folded = data.lower()
    if any(term.lower() in folded for term in deny):
        raise ValueError(f"Private audit term in {label}")


def source(root, deny=()):
    index = root / INDEX
    if index.is_symlink():
        raise ValueError("Package list must be a regular file")
    names = json.loads(index.read_bytes())
    if not isinstance(names, list) or names != sorted(set(names)) or INDEX not in names or CHECKSUMS in names:
        raise ValueError("Expected a sorted unique package list with its own entry")
    result = {}
    for name in names:
        rel = member_name(name)
        path = root.joinpath(*rel.parts)
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"Missing or linked package member: {name}")
        data = path.read_bytes()
        data.decode("utf-8")
        inspect_text(name, name.encode() + b"\n" + data, deny)
        result[name] = data
    result[CHECKSUMS] = "".join(f"{digest(data)}  {name}\n" for name, data in result.items()).encode()
    return result


def archive_bytes(members):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in sorted(members.items()):
            info = zipfile.ZipInfo(name, STAMP)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return out.getvalue()


def verify(data, members, deny=(), strict_repro=False):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.namelist() != sorted(members) or archive.comment:
            raise ValueError("Package membership, order or metadata differs")
        for info in archive.infolist():
            actual = archive.read(info)
            if actual != members[info.filename]:
                raise ValueError(f"Packaged bytes differ: {info.filename}")
            if info.date_time != STAMP or info.comment or info.extra or info.external_attr != (stat.S_IFREG | 0o644) << 16:
                raise ValueError(f"Unexpected ZIP metadata: {info.filename}")
            inspect_text(info.filename, actual, deny)
    if strict_repro and data != archive_bytes(members):
        raise ValueError("Archive differs from the reproducible build on this runtime")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["build", "verify"])
    parser.add_argument("archive", type=Path)
    parser.add_argument("--strict-repro", action="store_true",
                        help="Also require exact compressed archive bytes to match this runtime's zlib output.")
    parser.add_argument("--private-terms-stdin", action="store_true",
                        help="Read additional private strings to reject, one per line. Matches are never echoed.")
    args = parser.parse_args(argv)
    deny = tuple(s for s in sys.stdin.buffer.read().splitlines() if s) if args.private_terms_stdin else ()
    members = source(ROOT, deny)
    if args.operation == "build":
        data = archive_bytes(members)
        verify(data, members, deny, strict_repro=True)
        if args.archive.exists() or args.archive.is_symlink():
            raise ValueError("Destination already exists. Verify it or choose a fresh filename.")
        with tempfile.NamedTemporaryFile(dir=args.archive.parent, delete=False) as output:
            staged = Path(output.name)
            try:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
                os.link(staged, args.archive)
            finally:
                staged.unlink(missing_ok=True)
    else:
        data = args.archive.read_bytes()
        verify(data, members, deny, strict_repro=args.strict_repro)
    manifest_digest = digest(members[CHECKSUMS])
    print(f"{len(members)} members, {len(data)} bytes, content SHA-256 {manifest_digest}, archive SHA-256 {digest(data)}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, zipfile.BadZipFile) as error:
        sys.exit(str(error))
