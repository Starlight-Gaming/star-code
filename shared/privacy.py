"""Local read-only privacy scanner and fail-closed publication gate.

Standard library only. Zero telemetry, zero network calls, zero third-party
dependencies. All reports redact matched sensitive values by default.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import stat
import subprocess
import tempfile
import time
import unicodedata
import zipfile
import zlib

BUNDLE = Path(__file__).resolve().parents[1]
MAX_SCAN_BYTES = 1024 * 1024
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 32 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 4096
MAX_COMMIT_DIFF_BYTES = 256 * 1024 * 1024  # one commit's diff above this is too big to read safely
SKIP_DIRS = frozenset({
    ".git", ".star-code", "node_modules", "__pycache__", ".venv", "venv",
    ".mypy_cache", ".pytest_cache", ".ruff_cache",
})
SENSITIVE_FILENAMES = frozenset({
    ".env", ".npmrc", ".pypirc", ".netrc", ".htpasswd",
    "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa",
    "credentials.json", "service-account.json",
})
SENSITIVE_SUFFIXES = frozenset({".pem", ".key", ".p12", ".pfx", ".kdbx", ".jks", ".keystore"})
SAFE_ENV_SUFFIXES = frozenset({".example", ".sample", ".template", ".dist"})

HOST_DATA_NOTE = (
    "Star Code's privacy scanner runs strictly locally with Python's standard library "
    "(zero telemetry, zero hidden uploads, zero external scanning). This local behavior "
    "is separate from your host AI provider's own prompt and session data handling."
)
DEFAULT_LIMITATIONS = (
    "Pattern-based local scanning cannot detect unknown personal names or handles unless configured privately in .star-code/privacy.json or --private-terms-stdin.",
    "Binary files, images, screenshots, excluded dependency/cache folders (such as node_modules and .venv), and blobs larger than 1 MiB are not text-parsed and are listed under coverage.skipped.",
    "Pseudonymous Git author and committer metadata does not make a public hosting account anonymous.",
    "Star Code installs no Git hooks. Its host hooks run only in apps that support them and after you trust them there (see HOOKS.md); tools outside those apps are not automatically blocked.",
    "Previously published remote branches, PR refs, forks and provider caches require separate verification outside local files.",
)

# Regexes are constructed without embedding literal private-pattern examples.
# An asset name such as icon@2x (a PNG) or Logo@1.5x~ipad (a JPEG) has the shape of an address but is a file at a screen
# scale, so the part after @ may not be a scale followed by a file type.
_ASSET_SCALE = (r"\d+(?:\.\d+)?x(?:[~_-][A-Za-z0-9-]+)*\.(?:png|jpe?g|gif|svg|webp|heic|heif|avif|ico|icns|tiff?|bmp|pdf"
                r"|ktx2?|dds|astc|exr|car)")
_EMAIL_RE = re.compile(r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9._%+-]{1,64}@(?!" + _ASSET_SCALE + r"(?![A-Za-z0-9._%+-]))"
                       r"[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,24})(?![A-Za-z0-9._%+-])")
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY(?: BLOCK)?-----")
_PRIVATE_KEY_BLOCK_RE = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY(?: BLOCK)?-----[\s\S]*?-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY(?: BLOCK)?-----"
)
_UNCLOSED_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY(?: BLOCK)?-----(?:\r?\n(?:[A-Za-z0-9+/=]{16,}|[A-Za-z0-9-]+:\s*[^\r\n]+|\s*))*"
)
_REDACTED_TAG_RE = re.compile(r"\[REDACTED:[a-z_]+:[0-9a-f]{8}\]")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_CREDENTIAL_RE = re.compile(
    r"\b(?:"
    r"gh[pousr]_[A-Za-z0-9]{20,}"
    r"|github_" + r"pat_[A-Za-z0-9_]{20,}"
    r"|(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|AIza[0-9A-Za-z_-]{35}"
    r"|glpat-[A-Za-z0-9_-]{20,}"
    r"|npm_[A-Za-z0-9]{20,}"
    r"|pypi-[A-Za-z0-9_-]{24,}"
    r"|(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}"
    r"|sk-(?:live-|test-|proj-)?[A-Za-z0-9_-]{20,}"
    r"|xox" + r"[baprs]-[A-Za-z0-9-]{15,}"
    r")\b"
)
_LOCAL_PATH_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9_\\])(?:"
    r"/(?:home|users)/[A-Za-z0-9][A-Za-z0-9._-]{0,63}(?:/[^\s\"'`<>|;,\)\]]*)?"
    r"|[A-Za-z]:[\\/]users[\\/][A-Za-z0-9][A-Za-z0-9._-]{0,63}(?:[\\/][^\s\"'`<>|;,\)\]]*)?"
    r"|/volum" + r"es/[A-Za-z0-9][A-Za-z0-9._ -]{0,63}"
    r"|file" + r"://[^\s\"'`<>|;,\)\]]+"
    r")"
)
_PRIVATE_URL_RE = re.compile(
    r"https?://(?:docs\.google\.com/(?:document|spreadsheets|presentation)/d/"
    r"|drive\.google\.com/(?:file/d/|drive/folders/))[A-Za-z0-9_-]{12,}"
)
_LABELED_PHONE_RE = re.compile(
    r"(?i)\b(?:phone|tel|telephone|mobile|cell)\s*[:=]\s*"
    r"(\+?\d{1,3}[\s.-]?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4})\b"
)
_SUSPECTED_PHONE_RE = re.compile(
    r"(?<![A-Za-z0-9._/-])(\+\d{1,3}[\s.-]\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}"
    r"|\(\d{3}\)\s*\d{3}[\s.-]\d{4})(?![A-Za-z0-9._/-])"
)
_STREET_SUFFIX = r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Court|Ct|Way|Place|Pl|Circle|Cir)"
_LABELED_ADDRESS_RE = re.compile(
    rf"(?i)\b(?:home\s+address|street\s+address|mailing\s+address|address)\s*[:=]\s*"
    rf"(\d{{1,6}}\s+[A-Z][A-Za-z0-9.'-]+(?:\s+[A-Z][A-Za-z0-9.'-]+){{0,3}}\s+{_STREET_SUFFIX}\.?)\b"
)
_SUSPECTED_ADDRESS_RE = re.compile(
    rf"(?<![A-Za-z0-9])(\d{{2,6}}\s+[A-Z][a-zA-Z.'-]+(?:\s+[A-Z][a-zA-Z.'-]+){{0,2}}\s+{_STREET_SUFFIX}\.?)(?![A-Za-z0-9])"
)
_SUSPECTED_SECRET_RE = re.compile(
    # The key may carry a prefix (MYAPP_API_KEY, db.password, x-api-key) and may be a quoted
    # JSON, YAML or TOML key ("password": "..."), so the name is not required to start a word.
    r"""(?i)(?<![A-Za-z0-9])(?:[A-Za-z0-9]+[_.-])*(?:api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|private[_-]?key|password|passwd|secret[_-]?key)(?![A-Za-z0-9])["']?\s*[:=]\s*(?:["']([^"'\s]{12,128})["']|([A-Za-z0-9_./+=~!-]{16,128})(?=\s|$|#|,|;|\}))"""
)
_CODE_REFERENCE_RE = re.compile(r"[A-Za-z_]+(?:\.[A-Za-z_]+)+(?:\(\))?")  # no digits, so a token with dots still counts
_BENIGN_SECRET_VALUES = frozenset({
    "changeme", "change-me", "change_me", "placeholder", "your-api-key",
    "your_api_key", "your-token-here", "example-token", "dummy-secret",
    "test-secret-value", "replace-me", "not-a-real-secret", "redacted",
})
_LICENSE_HINT_RE = re.compile(
    r"(?i)\b(?:copyright|spdx-license-identifier|mit license|apache license|bsd license|permission is hereby granted|all rights reserved)\b"
)
_LICENSE_FILENAMES = frozenset({"license", "license.md", "license.txt", "copying", "notice", "notice.md", "notice.txt"})
_SAFE_NOREPLY_DOMAINS = (
    "users.noreply.github.com",
    "users.noreply.gitlab.com",
    "noreply.codeberg.org",
    "users.noreply.gitea.com",
    "noreply.github.com",
)
# Addresses that belong to a service, never to a person: a no-reply mailbox at any domain, a bot account,
# and the fixed addresses Git hosting and CI services sign their commits with.
_SERVICE_LOCAL_PARTS = frozenset({"noreply", "no-reply", "donotreply", "do-not-reply", "do_not_reply"})
_SERVICE_EMAILS = frozenset({
    # Written as (name, domain) so the shipped file holds no address-shaped text.
    "@".join(pair) for pair in (
        ("action", "github.com"), ("actions", "github.com"), ("github-actions", "github.com"),
        ("support", "dependabot.com"), ("bot", "renovateapp.com"), ("renovate", "whitesourcesoftware.com"),
        ("gitlab-bot", "gitlab.com"), ("bitbucket-pipelines", "atlassian.com"))
})
_SYNTHETIC_DOMAINS = (
    "example.com",
    "example.org",
    "example.net",
)
_SYNTHETIC_TLDS = (".example", ".invalid", ".test", ".localhost")
_TRAILER_EMAIL_RE = re.compile(
    r"(?im)^(Co-Authored-By|Signed-off-by|Reviewed-by|Acked-by|Reported-by|Author)\s*:\s*([^<\n]+?)\s*<([^>\s]+)>\s*$"
)
# A Git remote's name as git remote lists it; anything else is treated as an unknown destination.
_REMOTE_NAME_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]*")
_GIT_STRIP_ENV = frozenset({"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"})


def _folded(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


# Star Code's own public names. They are public by design, so they are never flagged as private, even if
# a private-terms entry matches part of them (for example a term "gaming" inside "starlight-gaming").
# The repository and Pages addresses contain these names, so they are covered too.
PUBLIC_IDENTIFIERS = ("starlight-gaming", "starlight gaming", "star-code", "star code", "starcode")
_PUBLIC_RE = re.compile("|".join(re.escape(name) for name in PUBLIC_IDENTIFIERS), re.IGNORECASE)


def _mask_public(folded: str) -> str:
    """Blank out Star Code's public names in already-folded text, keeping its length."""
    return _PUBLIC_RE.sub(lambda match: " " * len(match.group(0)), folded)


def _term_in(folded_text: str, folded_term: str) -> bool:
    """Tell whether a private term appears in folded text outside Star Code's public names."""
    return bool(folded_term) and folded_term in _mask_public(folded_text)


def _protect_public(text: str) -> tuple[str, list[str]]:
    """Swap the public names for placeholders before private terms are replaced, so they stay as written."""
    kept: list[str] = []

    def _keep(match: re.Match[str]) -> str:
        kept.append(match.group(0))
        return f"\ue000{len(kept) - 1}\ue001"

    return _PUBLIC_RE.sub(_keep, text), kept


def _restore_public(text: str, kept: list[str]) -> str:
    return re.sub("\ue000(\\d+)\ue001", lambda match: kept[int(match.group(1))], text) if kept else text


def redact_value(value: str, category: str) -> str:
    """Return a deterministic redacted tag without exposing raw sensitive text."""
    digest = hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()[:8]
    return f"[REDACTED:{category}:{digest}]"


def _is_actionable_suspected_secret(val: str) -> bool:
    if not val or val.casefold() in _BENIGN_SECRET_VALUES or set(val) <= {"x", "X", "*", "0", ".", "-"}:
        return False
    if _CREDENTIAL_RE.search(val):
        return False
    if val.startswith(("$", "os.", "env.", "process.", "{", "<")):
        return False
    if _CODE_REFERENCE_RE.fullmatch(val):
        return False  # a dotted name such as self.passwd.add_password is code, not a value
    if _REDACTED_TAG_RE.fullmatch(val):
        return False
    return True


def _scrub_group1(pattern: re.Pattern[str], text: str, category: str) -> str:
    def _repl(match: re.Match[str]) -> str:
        val = match.group(1)
        rel_start = match.start(1) - match.start(0)
        rel_end = match.end(1) - match.start(0)
        whole = match.group(0)
        return whole[:rel_start] + redact_value(val, category) + whole[rel_end:]

    return pattern.sub(_repl, text)


def _scrub_suspected_secrets(text: str) -> str:
    def _repl(match: re.Match[str]) -> str:
        g_idx = 1 if match.group(1) is not None else 2
        val = match.group(g_idx) or ""
        if not _is_actionable_suspected_secret(val):
            return match.group(0)
        rel_start = match.start(g_idx) - match.start(0)
        rel_end = match.end(g_idx) - match.start(0)
        whole = match.group(0)
        return whole[:rel_start] + redact_value(val, "suspected_secret") + whole[rel_end:]

    return _SUSPECTED_SECRET_RE.sub(_repl, text)


def _scrub_built_in_patterns(text: str, allowed_emails: set[str] | None = None, allowed_domains: set[str] | None = None) -> str:
    """Redact built-in sensitive patterns inside location/ref labels."""
    out = _PRIVATE_KEY_BLOCK_RE.sub(lambda m: redact_value(m.group(0), "private_key"), text)
    out = _PRIVATE_KEY_RE.sub(lambda m: redact_value(m.group(0), "private_key"), out)
    out = _PRIVATE_URL_RE.sub(lambda m: redact_value(m.group(0), "private_url"), out)
    out = _LOCAL_PATH_RE.sub(lambda m: redact_value(m.group(0), "local_path"), out)
    out = _CREDENTIAL_RE.sub(lambda m: redact_value(m.group(0), "credential"), out)

    def _sub_email(match: re.Match[str]) -> str:
        addr = match.group(1)
        dom = addr.casefold().partition("@")[2]
        if is_safe_noreply_email(addr, allowed_emails) or is_synthetic_email(addr) or (allowed_domains and dom in allowed_domains):
            return addr
        return redact_value(addr, "personal_email")

    out = _EMAIL_RE.sub(_sub_email, out)
    out = _scrub_group1(_LABELED_PHONE_RE, out, "phone_number")
    out = _scrub_group1(_SUSPECTED_PHONE_RE, out, "suspected_phone")
    out = _scrub_group1(_LABELED_ADDRESS_RE, out, "street_address")
    out = _scrub_group1(_SUSPECTED_ADDRESS_RE, out, "suspected_address")
    out = _scrub_suspected_secrets(out)
    return out


def _sanitize_label(label: str, config: dict, *, reveal: bool = False) -> str:
    """Redact configured private terms (Unicode NFKC/casefold aware) and built-in sensitive patterns in labels."""
    if not label:
        return label
    if reveal:
        for term in config.get("hidden_term_list", ()):
            label = re.sub(re.escape(term), redact_value(term, "private_term"), label, flags=re.IGNORECASE)
        return label
    sanitized = _scrub_built_in_patterns(
        label,
        allowed_emails=config.get("allowed_emails"),
        allowed_domains=config.get("allowed_domains"),
    )
    terms = [t for t in config.get("private_terms", []) if t]
    if not terms:
        return sanitized
    sanitized, kept = _protect_public(sanitized)
    # Normalize NFC/NFKC so NFD combining marks or ligatures never dodge redaction.
    for term in terms:
        folded_term = _folded(term)
        if not folded_term or folded_term not in _folded(sanitized):
            continue
        replacement = redact_value(term, "private_term")
        direct = re.sub(re.escape(term), replacement, sanitized, flags=re.IGNORECASE)
        if folded_term not in _folded(direct):
            sanitized = direct
            continue
        # Fallback for NFKC/casefold differences (e.g. combining accents or ß vs ss):
        # redact each matching slash/colon/bang-delimited segment without leaking raw text.
        parts = re.split(r"([/:!])", sanitized)
        for idx, part in enumerate(parts):
            if part not in {"/", ":", "!"} and folded_term in _folded(part):
                norm_part = unicodedata.normalize("NFKC", part)
                direct_norm = re.sub(re.escape(unicodedata.normalize("NFKC", term)), replacement, norm_part, flags=re.IGNORECASE)
                parts[idx] = direct_norm if folded_term not in _folded(direct_norm) else replacement
        sanitized = "".join(parts)
    return _restore_public(sanitized, kept)


def _os_error_reason(exc: OSError) -> str:
    """Format an OSError reason without embedding absolute host paths."""
    return exc.strerror or type(exc).__name__


def policy_digest(bundle: Path | None = None) -> str:
    """Return the SHA-256 digest of the canonical Code Privacy policy skill."""
    root = Path(bundle).resolve() if bundle is not None else BUNDLE
    skill = root / "skills" / "code-privacy" / "SKILL.md"
    if skill.is_symlink() or not skill.is_file():
        raise ValueError("Missing canonical skills/code-privacy/SKILL.md policy file.")
    return hashlib.sha256(skill.read_bytes()).hexdigest()


def is_safe_noreply_email(email: str, allowed_emails: set[str] | None = None) -> bool:
    """Return True if an email is an accepted privacy-safe noreply or explicitly allowed identity."""
    cleaned = email.strip().casefold()
    if not cleaned:
        return False
    if allowed_emails and cleaned in allowed_emails:
        return True
    if cleaned == "noreply@local":
        return True
    if "@" not in cleaned:
        return False
    local, _, domain = cleaned.partition("@")
    if not local or not domain:
        return False
    if domain in _SAFE_NOREPLY_DOMAINS:
        return True
    return is_service_email(cleaned)


def is_service_email(email: str) -> bool:
    """Return True for an address that belongs to a service rather than a person (see _SERVICE_EMAILS)."""
    cleaned = email.strip().casefold()
    local, sep, domain = cleaned.partition("@")
    if not local or not sep or not domain:
        return False
    return (cleaned in _SERVICE_EMAILS or local.split("+", 1)[0] in _SERVICE_LOCAL_PARTS
            or local.endswith("[bot]"))


def is_synthetic_email(email: str) -> bool:
    """Return True for RFC 2606 / explicitly synthetic placeholder domains."""
    cleaned = email.strip().casefold()
    if "@" not in cleaned:
        return False
    _, _, domain = cleaned.partition("@")
    return domain in _SYNTHETIC_DOMAINS or domain.endswith(_SYNTHETIC_TLDS)


def contains_raw_sensitive(text: str, private_terms: tuple[str, ...] | list[str] = ()) -> bool:
    """Return True if text appears to contain unredacted personal data, credentials, keys, paths, or private terms."""
    if not isinstance(text, str) or not text:
        return False
    if (
        _PRIVATE_KEY_RE.search(text)
        or _CREDENTIAL_RE.search(text)
        or _LOCAL_PATH_RE.search(text)
        or _PRIVATE_URL_RE.search(text)
        or _LABELED_PHONE_RE.search(text)
        or _SUSPECTED_PHONE_RE.search(text)
        or _LABELED_ADDRESS_RE.search(text)
        or _SUSPECTED_ADDRESS_RE.search(text)
    ):
        return True
    for match in _SUSPECTED_SECRET_RE.finditer(text):
        val = match.group(1) or match.group(2) or ""
        if _is_actionable_suspected_secret(val):
            return True
    for match in _EMAIL_RE.finditer(text):
        addr = match.group(1)
        if not is_safe_noreply_email(addr) and not is_synthetic_email(addr):
            return True
    if private_terms:
        folded_text = _folded(text)
        for term in private_terms:
            if isinstance(term, str) and term.strip() and _term_in(folded_text, _folded(term.strip())):
                return True
    return False


def _safe_project_path(root: Path, relative: str) -> Path:
    path = Path(relative)
    if path.anchor or ".." in path.parts:
        raise ValueError("Use a project-relative path inside the selected scope.")
    current = root
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"Refusing linked path component inside scope: {part}")
    return current


def _require_list_field(raw: dict, field: str) -> list:
    value = raw.get(field, [])
    if not isinstance(value, list):
        raise ValueError(f".star-code/privacy.json field {field!r} must be a JSON list.")
    return value


def load_private_config(project: Path, extra_terms: tuple[str, ...] | list[str] = ()) -> dict:
    """Read optional project-private .star-code/privacy.json without creating or modifying files."""
    root = Path(project).absolute()
    cfg = {
        "loaded": False,
        "path": ".star-code/privacy.json",
        "private_terms": [],
        "allowed_emails": set(),
        "allowed_domains": set(),
        "allowed_identities": [],
        "warnings": [],
    }
    config_path = _safe_project_path(root, ".star-code/privacy.json")
    if config_path.exists():
        info = config_path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError(".star-code/privacy.json must be an ordinary unshared regular file.")
        if os.name != "nt" and (info.st_mode & 0o077):
            cfg["warnings"].append(".star-code/privacy.json has broad filesystem permissions; restrict it with chmod 600.")
        raw = json.loads(config_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("format") != 1:
            raise ValueError(".star-code/privacy.json must be a JSON object with format: 1.")
        cfg["loaded"] = True
        for term in _require_list_field(raw, "private_terms"):
            if isinstance(term, str) and term.strip():
                cfg["private_terms"].append(term.strip())
        for addr in _require_list_field(raw, "allowed_emails"):
            if isinstance(addr, str) and addr.strip():
                cfg["allowed_emails"].add(addr.strip().casefold())
        for dom in _require_list_field(raw, "allowed_domains"):
            if isinstance(dom, str) and dom.strip():
                cfg["allowed_domains"].add(dom.strip().casefold().lstrip("@"))
        for ident in _require_list_field(raw, "allowed_identities"):
            if isinstance(ident, dict):
                name = str(ident.get("name", "")).strip()
                email = str(ident.get("email", "")).strip().casefold()
                if name or email:
                    cfg["allowed_identities"].append({"name": name, "email": email})
                    if email:
                        cfg["allowed_emails"].add(email)

    personal, personal_warnings = load_personal_terms()
    cfg["personal_terms"] = len(personal)
    # Terms from the user's own list are never shown, not even with --reveal.
    cfg["hidden_term_list"] = list(personal)
    cfg["hidden_terms"] = {_folded(term) for term in personal}
    cfg["warnings"].extend(personal_warnings)
    seen_terms = {_folded(t) for t in cfg["private_terms"]}
    for term in personal:
        key = _folded(term)
        if key not in seen_terms:
            seen_terms.add(key)
            cfg["private_terms"].append(term)
    for term in extra_terms:
        if isinstance(term, str) and term.strip():
            key = _folded(term.strip())
            if key not in seen_terms:
                seen_terms.add(key)
                cfg["private_terms"].append(term.strip())
    return cfg


# Your own private-terms list lives in shared/private_terms.py, one short module you can read on its own.
PERSONAL_TERMS_LABEL = "~/.star-code/private-terms"


def _terms_module():
    try:
        from shared import private_terms
    except ImportError:
        import private_terms
    return private_terms


def load_personal_terms() -> tuple[list[str], list[str]]:
    """Return (terms, warnings) from your private-terms list. A list that can't be read raises ValueError,
    so the privacy gate fails closed rather than scanning without it."""
    return _terms_module().load()


def personal_terms_status() -> dict:
    """Where the list is, whether it is locked, which vault and how many entries. Never the entries."""
    return _terms_module().status()


def setup_personal_terms() -> dict:
    """Create an empty private-terms list (locked when a vault is available), if there is none yet."""
    return _terms_module().setup()


PRIVATE_TERM_PLACEHOLDER = "[private]"


def remove_terms_from_files(project: Path, config: dict | None = None) -> dict:
    """Replace each private term found in the project's text files with [private], in place.

    Only the user's own terms (the private-terms list, .star-code/privacy.json and any extra terms in the
    config) are replaced. Git, .star-code, links, binary files and files over the scan limit are left alone.
    Reports file names and counts only, never the terms. Git keeps the old text until you commit, so
    `git diff` shows every change.
    """
    root = Path(project).absolute()
    cfg = config if config is not None else load_private_config(root)
    terms = sorted({t for t in cfg.get("private_terms", []) if t.strip()}, key=len, reverse=True)
    changed, replaced = [], 0
    if not terms:
        return {"files_changed": [], "replacements": 0, "terms": 0}
    pattern = re.compile("|".join(re.escape(t) for t in terms), re.IGNORECASE)
    for folder, dirs, filenames in os.walk(root):
        current = Path(folder)
        dirs[:] = [d for d in dirs if d not in {".git", ".star-code"} and not (current / d).is_symlink()]
        for name in filenames:
            path = current / name
            try:
                info = path.lstat()
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_SCAN_BYTES:
                continue
            data = path.read_bytes()
            if b"\0" in data:
                continue
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                continue
            guarded, kept = _protect_public(text)
            new, count = pattern.subn(PRIVATE_TERM_PLACEHOLDER, guarded)
            new = _restore_public(new, kept)
            if count:
                temporary = path.with_name(f".{name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
                fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, stat.S_IMODE(info.st_mode) or 0o600)
                try:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(new.encode("utf-8"))
                    os.replace(temporary, path)
                except BaseException:
                    temporary.unlink(missing_ok=True)
                    raise
                changed.append(path.relative_to(root).as_posix())
                replaced += count
    return {"files_changed": sorted(changed), "replacements": replaced, "terms": len(terms),
            "placeholder": PRIVATE_TERM_PLACEHOLDER}


def init_local_config(project: Path) -> dict:
    """Create a project-private .star-code/privacy.json template (mode 0600) if absent."""
    root = Path(project).absolute()
    if any(node.is_symlink() for node in (root, *root.parents)) or not root.is_dir():
        raise ValueError("Choose an existing, unlinked project directory.")
    folder = _safe_project_path(root, ".star-code")
    target = _safe_project_path(root, ".star-code/privacy.json")
    if target.exists():
        return {"created": False, "path": ".star-code/privacy.json",
                "message": "Existing .star-code/privacy.json was preserved."}
    folder.mkdir(mode=0o700, exist_ok=True)
    template = {
        "format": 1,
        "private_terms": [],
        "allowed_identities": [],
        "allowed_emails": [],
        "allowed_domains": [],
    }
    payload = (json.dumps(template, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return {
        "created": True,
        "path": ".star-code/privacy.json",
        "message": (
            "Created private .star-code/privacy.json (mode 0600). Keep .star-code/ out of Git; "
            "add private names, handles or identifiers locally if desired."
        ),
    }


def _finding(
    classification: str,
    category: str,
    location: str,
    raw_value: str,
    *,
    surface: str,
    exposure: str,
    evidence: str,
    config: dict | None = None,
    line: int | None = None,
    commit: str | None = None,
    ref: str | None = None,
    reveal: bool = False,
) -> dict:
    cfg = config or {}
    item = {
        "classification": classification,
        "category": category,
        "surface": surface,
        "location": _sanitize_label(location, cfg, reveal=reveal),
        "exposure": exposure,
        "redacted": redact_value(raw_value, category),
        "evidence": evidence,
    }
    if line is not None:
        item["line"] = line
    if commit is not None:
        item["commit"] = commit
    if ref is not None:
        item["ref"] = _sanitize_label(ref, cfg, reveal=reveal)
    if reveal and not (category == "private_term" and _folded(raw_value) in cfg.get("hidden_terms", ())):
        item["value"] = raw_value
    return item


def check_sensitive_filename(
    rel_path: str,
    config: dict,
    *,
    surface: str = "files",
    exposure: str = "current",
    reveal: bool = False,
    commit: str | None = None,
) -> list[dict]:
    """Check a project-relative filename/path for sensitive names, private terms, emails or credentials."""
    findings = []
    name = PurePosixPath(rel_path).name
    lowered = name.casefold()
    suffix = PurePosixPath(rel_path).suffix.casefold()
    if (
        lowered in SENSITIVE_FILENAMES
        or (lowered.startswith(".env.") and suffix not in SAFE_ENV_SUFFIXES)
        or suffix in SENSITIVE_SUFFIXES
    ):
        findings.append(_finding(
            "confirmed", "sensitive_file", rel_path, name,
            surface=surface, exposure=exposure, config=config, commit=commit,
            evidence="Filename matches a credential, key or private environment file convention.",
            reveal=reveal,
        ))
    folded_path = _folded(rel_path)
    for term in config.get("private_terms", []):
        if _term_in(folded_path, _folded(term)):
            findings.append(_finding(
                "confirmed", "private_filename", rel_path, term,
                surface=surface, exposure=exposure, config=config, commit=commit,
                evidence="Path or filename matched a configured local private term.",
                reveal=reveal,
            ))
    allowed_emails = config.get("allowed_emails", set())
    allowed_domains = config.get("allowed_domains", set())
    for match in _EMAIL_RE.finditer(rel_path):
        addr = match.group(1)
        dom = addr.casefold().partition("@")[2]
        if not is_safe_noreply_email(addr, allowed_emails) and not is_synthetic_email(addr) and dom not in allowed_domains:
            findings.append(_finding(
                "confirmed", "personal_email", rel_path, addr,
                surface=surface, exposure=exposure, config=config, commit=commit,
                evidence="Filename or path contains a non-noreply email address.",
                reveal=reveal,
            ))
    for match in _CREDENTIAL_RE.finditer(rel_path):
        findings.append(_finding(
            "confirmed", "credential", rel_path, match.group(0),
            surface=surface, exposure=exposure, config=config, commit=commit,
            evidence="Filename or path contains a credential or token pattern.",
            reveal=reveal,
        ))
    labeled_fn_phones = set()
    for match in _LABELED_PHONE_RE.finditer(rel_path):
        val = match.group(1)
        labeled_fn_phones.add(val)
        findings.append(_finding(
            "confirmed", "phone_number", rel_path, val,
            surface=surface, exposure=exposure, config=config, commit=commit,
            evidence="Filename or path contains a labeled phone number.",
            reveal=reveal,
        ))
    for match in _SUSPECTED_PHONE_RE.finditer(rel_path):
        val = match.group(1)
        if val not in labeled_fn_phones:
            findings.append(_finding(
                "confirmed", "phone_number", rel_path, val,
                surface=surface, exposure=exposure, config=config, commit=commit,
                evidence="Filename or path contains a phone-number pattern.",
                reveal=reveal,
            ))
    for match in _SUSPECTED_SECRET_RE.finditer(rel_path):
        val = match.group(1) or match.group(2) or ""
        if _is_actionable_suspected_secret(val):
            findings.append(_finding(
                "confirmed", "suspected_secret", rel_path, val,
                surface=surface, exposure=exposure, config=config, commit=commit,
                evidence="Filename or path contains a secret-like assignment.",
                reveal=reveal,
            ))
    return findings


def _is_license_location(location: str, surface: str) -> bool:
    """Return True only when scanning an actual license/notice file (never Git refs, messages, config, or comments)."""
    if surface in {"files", "staged"}:
        rel_path = location
    elif surface == "git-history" and location.startswith("git:commit:"):
        rel_path = location.split(":", 3)[3] if location.count(":") >= 3 else ""
    elif surface == "archive" and "!" in location and not location.endswith(":comment"):
        rel_path = location.partition("!")[2]
    else:
        return False
    if not rel_path:
        return False
    return PurePosixPath(rel_path.replace("\\", "/")).name.casefold() in _LICENSE_FILENAMES


_LINE_PATTERNS = (_PRIVATE_KEY_RE, _CREDENTIAL_RE, _LOCAL_PATH_RE, _PRIVATE_URL_RE, _EMAIL_RE, _LABELED_PHONE_RE,
                  _SUSPECTED_PHONE_RE, _LABELED_ADDRESS_RE, _SUSPECTED_ADDRESS_RE, _SUSPECTED_SECRET_RE)

# Text that every match of a pattern must contain. Checking for plain text is many times faster than running
# the pattern, so a pattern runs only when its text is there. The case-insensitive patterns are checked in
# lower case, and only for ASCII text, because other letters can match in ways lower() does not show.
_NEEDS = {
    _CREDENTIAL_RE: ("ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_" + "pat_", "AKIA", "ASIA", "AIza",
                     "glpat-", "npm_", "pypi-", "sk_", "rk_", "sk-", "xox"),
    _EMAIL_RE: ("@",),
    _SUSPECTED_PHONE_RE: ("+", "("),
    _SUSPECTED_ADDRESS_RE: ("St", "Ave", "Road", "Rd", "Boulevard", "Blvd", "Dr", "Lane", "Ln", "Court", "Ct",
                            "Way", "Pl", "Cir"),
}
_NEEDS_IGNORING_CASE = {
    _LOCAL_PATH_RE: ("/ho" + "me/", "users", "/volum" + "es/", "file" + "://"),
    _LABELED_PHONE_RE: ("phone", "tel", "mobile", "cell"),
    _LABELED_ADDRESS_RE: ("address",),
    _SUSPECTED_SECRET_RE: ("api", "token", "secret", "passw", "private"),
}


def _patterns_in(text: str) -> dict:
    """Which line patterns appear anywhere in the text. A match inside one line is always also a match in the
    whole text, so a pattern that is not found here cannot be found in any of its lines."""
    lower = text.lower() if text.isascii() else None
    found = {}
    for pattern in _LINE_PATTERNS:
        needs = _NEEDS.get(pattern)
        if needs is None and lower is not None:
            needs = _NEEDS_IGNORING_CASE.get(pattern)
            haystack = lower
        else:
            haystack = text
        if needs is not None and not any(piece in haystack for piece in needs):
            found[pattern] = False
            continue
        found[pattern] = pattern.search(text) is not None
    return found


def _scan_lines(
    text: str,
    *,
    location: str,
    surface: str,
    exposure: str,
    config: dict,
    reveal: bool = False,
    commit: str | None = None,
    ref: str | None = None,
) -> tuple[list[dict], list[dict], list[dict]]:
    confirmed: list[dict] = []
    suspected: list[dict] = []
    benign: list[dict] = []
    allowed_emails = config.get("allowed_emails", set())
    allowed_domains = config.get("allowed_domains", set())
    private_terms = [(term, _folded(term)) for term in config.get("private_terms", [])]
    is_license_file = _is_license_location(location, surface)
    safe_loc = _sanitize_label(location, config, reveal=reveal)
    # Speed: look line by line only for the patterns that appear somewhere in the text.
    has = _patterns_in(text)
    folded_text = _folded(text) if private_terms else ""
    private_terms = [(raw, key) for raw, key in private_terms if key and key in folded_text]
    if not private_terms and not any(has.values()):
        return confirmed, suspected, benign

    for lineno, line in enumerate(text.splitlines(), 1):
        folded_line = _mask_public(_folded(line)) if private_terms else ""
        for raw_term, key in private_terms:
            if key and key in folded_line:
                confirmed.append(_finding(
                    "confirmed", "private_term", safe_loc, raw_term,
                    surface=surface, exposure=exposure, config=config, line=lineno, commit=commit, ref=ref,
                    evidence="Matched a configured local private term.",
                    reveal=reveal,
                ))

        for match in (_PRIVATE_KEY_RE.finditer(line) if has[_PRIVATE_KEY_RE] else ()):
            confirmed.append(_finding(
                "confirmed", "private_key", safe_loc, match.group(0),
                surface=surface, exposure=exposure, config=config, line=lineno, commit=commit, ref=ref,
                evidence="Private key header detected.",
                reveal=reveal,
            ))

        for match in (_CREDENTIAL_RE.finditer(line) if has[_CREDENTIAL_RE] else ()):
            confirmed.append(_finding(
                "confirmed", "credential", safe_loc, match.group(0),
                surface=surface, exposure=exposure, config=config, line=lineno, commit=commit, ref=ref,
                evidence="High-confidence API token or credential pattern detected.",
                reveal=reveal,
            ))

        for match in (_LOCAL_PATH_RE.finditer(line) if has[_LOCAL_PATH_RE] else ()):
            confirmed.append(_finding(
                "confirmed", "local_path", safe_loc, match.group(0),
                surface=surface, exposure=exposure, config=config, line=lineno, commit=commit, ref=ref,
                evidence="Local filesystem user path or file URI detected.",
                reveal=reveal,
            ))

        for match in (_PRIVATE_URL_RE.finditer(line) if has[_PRIVATE_URL_RE] else ()):
            confirmed.append(_finding(
                "confirmed", "private_url", safe_loc, match.group(0),
                surface=surface, exposure=exposure, config=config, line=lineno, commit=commit, ref=ref,
                evidence="Private cloud document or drive link detected.",
                reveal=reveal,
            ))

        for match in (_EMAIL_RE.finditer(line) if has[_EMAIL_RE] else ()):
            addr = match.group(1)
            domain = addr.casefold().partition("@")[2]
            if is_safe_noreply_email(addr, allowed_emails) or domain in allowed_domains:
                benign.append({
                    "category": "email",
                    "location": safe_loc,
                    "line": lineno,
                    "reason": "safe-noreply-or-allowed",
                    "redacted": redact_value(addr, "email"),
                })
                continue
            if is_synthetic_email(addr):
                benign.append({
                    "category": "email",
                    "location": safe_loc,
                    "line": lineno,
                    "reason": "synthetic-example-domain",
                    "redacted": redact_value(addr, "email"),
                })
                continue
            if is_license_file or _LICENSE_HINT_RE.search(line):
                benign.append({
                    "category": "email",
                    "location": safe_loc,
                    "line": lineno,
                    "reason": "license-or-attribution",
                    "redacted": redact_value(addr, "email"),
                })
                continue
            confirmed.append(_finding(
                "confirmed", "personal_email", safe_loc, addr,
                surface=surface, exposure=exposure, config=config, line=lineno, commit=commit, ref=ref,
                evidence="Non-noreply email address detected outside recognized license attribution.",
                reveal=reveal,
            ))

        labeled_phones = set()
        for match in (_LABELED_PHONE_RE.finditer(line) if has[_LABELED_PHONE_RE] else ()):
            val = match.group(1)
            labeled_phones.add(val)
            confirmed.append(_finding(
                "confirmed", "phone_number", safe_loc, val,
                surface=surface, exposure=exposure, config=config, line=lineno, commit=commit, ref=ref,
                evidence="Labeled phone number detected.",
                reveal=reveal,
            ))
        for match in (_SUSPECTED_PHONE_RE.finditer(line) if has[_SUSPECTED_PHONE_RE] else ()):
            val = match.group(1)
            if val not in labeled_phones:
                suspected.append(_finding(
                    "suspected", "suspected_phone", safe_loc, val,
                    surface=surface, exposure=exposure, config=config, line=lineno, commit=commit, ref=ref,
                    evidence="Phone-like number pattern requires manual confirmation.",
                    reveal=reveal,
                ))

        labeled_addrs = set()
        for match in (_LABELED_ADDRESS_RE.finditer(line) if has[_LABELED_ADDRESS_RE] else ()):
            val = match.group(1)
            labeled_addrs.add(val)
            confirmed.append(_finding(
                "confirmed", "street_address", safe_loc, val,
                surface=surface, exposure=exposure, config=config, line=lineno, commit=commit, ref=ref,
                evidence="Labeled street address detected.",
                reveal=reveal,
            ))
        for match in (_SUSPECTED_ADDRESS_RE.finditer(line) if has[_SUSPECTED_ADDRESS_RE] else ()):
            val = match.group(1)
            if val not in labeled_addrs:
                suspected.append(_finding(
                    "suspected", "suspected_address", safe_loc, val,
                    surface=surface, exposure=exposure, config=config, line=lineno, commit=commit, ref=ref,
                    evidence="Street-address-like pattern requires manual confirmation.",
                    reveal=reveal,
                ))

        for match in (_SUSPECTED_SECRET_RE.finditer(line) if has[_SUSPECTED_SECRET_RE] else ()):
            val = match.group(1) or match.group(2) or ""
            if not _is_actionable_suspected_secret(val):
                continue
            suspected.append(_finding(
                "suspected", "suspected_secret", safe_loc, val,
                surface=surface, exposure=exposure, config=config, line=lineno, commit=commit, ref=ref,
                evidence="Secret-like assignment requires manual confirmation.",
                reveal=reveal,
            ))

    return confirmed, suspected, benign


def scan_text(
    text: str,
    *,
    label: str = "text",
    surface: str = "publication-text",
    exposure: str = "current",
    config: dict | None = None,
    reveal: bool = False,
) -> dict:
    """Scan PR descriptions, issue bodies, review comments, release notes or arbitrary text."""
    cfg = config or {"private_terms": [], "allowed_emails": set(), "allowed_domains": set()}
    confirmed, suspected, benign = _scan_lines(
        text, location=label, surface=surface, exposure=exposure, config=cfg, reveal=reveal
    )
    return {
        "mode": "read-only",
        "surface": surface,
        "confirmed": confirmed,
        "suspected": suspected,
        "benign_count": len(benign),
        "coverage": {"scanned": [_sanitize_label(label, cfg, reveal=reveal)], "skipped": [], "unavailable": []},
    }


def _scrub_private_term_unicode(text: str, term: str) -> str:
    if not term or not term.strip():
        return text
    raw_term = term.strip()
    folded_term = _folded(raw_term)
    if not folded_term or folded_term not in _folded(text):
        return text
    replacement = redact_value(raw_term, "private_term")
    out_lines: list[str] = []
    for line in text.splitlines(keepends=True):
        if folded_term not in _folded(line):
            out_lines.append(line)
            continue
        ending = ""
        if line.endswith("\r\n"):
            body, ending = line[:-2], "\r\n"
        elif line.endswith(("\n", "\r")):
            body, ending = line[:-1], line[-1:]
        else:
            body = line
        rebuilt: list[str] = []
        n = len(body)
        i = 0
        while i < n:
            if unicodedata.combining(body[i]) == 0:
                matched_end = -1
                end = i + 1
                while end <= n:
                    while end < n and unicodedata.combining(body[end]) != 0:
                        end += 1
                    f_sub = _folded(body[i:end])
                    if f_sub == folded_term:
                        matched_end = end
                        break
                    if len(f_sub) > len(folded_term):
                        break
                    end += 1
                if matched_end != -1:
                    rebuilt.append(replacement)
                    i = matched_end
                    continue
            rebuilt.append(body[i])
            i += 1
        candidate_body = "".join(rebuilt)
        if folded_term in _folded(candidate_body):
            tokens = re.split(r"(\s+)", candidate_body)
            for idx, tok in enumerate(tokens):
                if tok and not tok.isspace() and folded_term in _folded(tok):
                    tokens[idx] = replacement
            candidate_body = "".join(tokens)
            if folded_term in _folded(candidate_body):
                candidate_body = replacement
        out_lines.append(candidate_body + ending)
    return "".join(out_lines)


def scrub_text_for_condenser(text: str, *, config: dict | None = None) -> str:
    """Conservatively replace matched sensitive patterns in local output condensation."""
    cfg = config if config is not None else {}
    allowed_emails = cfg.get("allowed_emails", set())
    allowed_domains = cfg.get("allowed_domains", set())
    out = text
    out = _PRIVATE_KEY_BLOCK_RE.sub(lambda m: redact_value(m.group(0), "private_key"), out)
    out = _UNCLOSED_PRIVATE_KEY_RE.sub(lambda m: redact_value(m.group(0), "private_key"), out)
    out = _PRIVATE_KEY_RE.sub(lambda m: redact_value(m.group(0), "private_key"), out)
    out = _PRIVATE_URL_RE.sub(lambda m: redact_value(m.group(0), "private_url"), out)
    out = _LOCAL_PATH_RE.sub(lambda m: redact_value(m.group(0), "local_path"), out)
    out = _CREDENTIAL_RE.sub(lambda m: redact_value(m.group(0), "credential"), out)

    def _scrub_email(match: re.Match) -> str:
        addr = match.group(1)
        dom = addr.casefold().partition("@")[2]
        if is_safe_noreply_email(addr, allowed_emails) or is_synthetic_email(addr) or dom in allowed_domains:
            return match.group(0)
        return match.group(0).replace(addr, redact_value(addr, "personal_email"))

    out = _EMAIL_RE.sub(_scrub_email, out)
    out = _scrub_group1(_LABELED_PHONE_RE, out, "phone_number")
    out = _scrub_group1(_SUSPECTED_PHONE_RE, out, "suspected_phone")
    out = _scrub_group1(_LABELED_ADDRESS_RE, out, "street_address")
    out = _scrub_group1(_SUSPECTED_ADDRESS_RE, out, "suspected_address")
    out = _scrub_suspected_secrets(out)
    out, kept = _protect_public(out)
    for term in cfg.get("private_terms", ()):
        if isinstance(term, str) and term.strip():
            out = _scrub_private_term_unicode(out, term)
    out = _restore_public(out, kept)
    out = _scrub_suspected_secrets(out)
    return out


def _scanner_digest() -> str:
    return hashlib.sha256(Path(__file__).resolve().read_bytes()).hexdigest()


def _cache_entry_key(rel_path: str) -> str:
    return hashlib.sha256(rel_path.encode("utf-8")).hexdigest()


def _config_cache_digest(cfg: dict) -> str:
    payload = json.dumps(
        {
            "terms": sorted(cfg.get("private_terms", ())),
            "allowed_emails": sorted(cfg.get("allowed_emails", ())),
            "allowed_domains": sorted(cfg.get("allowed_domains", ())),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _load_privacy_cache(
    root: Path, p_digest: str, cfg_digest: str, s_digest: str
) -> tuple[dict[str, dict], bool]:
    cache_path = _safe_project_path(root, ".star-code/privacy-cache.json")
    try:
        info = cache_path.lstat()
    except FileNotFoundError:
        return {}, False
    except OSError:
        return {}, True
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        return {}, True
    if os.name != "nt" and (info.st_mode & 0o077) != 0:
        return {}, True
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        with os.fdopen(os.open(cache_path, flags), "rb") as stream:
            finfo = os.fstat(stream.fileno())
            if not stat.S_ISREG(finfo.st_mode) or finfo.st_nlink != 1:
                return {}, True
            if os.name != "nt" and (finfo.st_mode & 0o077) != 0:
                return {}, True
            raw = json.loads(stream.read().decode("utf-8"))
    except (OSError, UnicodeError, ValueError):
        return {}, True
    if (
        not isinstance(raw, dict)
        or raw.get("schema") != 1
        or raw.get("policy_digest") != p_digest
        or raw.get("config_digest") != cfg_digest
        or raw.get("scanner_digest") != s_digest
        or not isinstance(raw.get("entries"), dict)
    ):
        return {}, True
    entries = raw["entries"]
    if not all(isinstance(k, str) and bool(_HEX64_RE.fullmatch(k)) and isinstance(v, dict) for k, v in entries.items()):
        return {}, True
    return entries, False


def _save_privacy_cache(
    root: Path, p_digest: str, cfg_digest: str, s_digest: str, entries: dict[str, dict]
) -> None:
    folder = _safe_project_path(root, ".star-code")
    cache_path = _safe_project_path(root, ".star-code/privacy-cache.json")
    try:
        folder.mkdir(mode=0o700, exist_ok=True)
    except OSError as exc:
        raise ValueError(f"Could not create local privacy cache directory: {_os_error_reason(exc)}") from None
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Refusing symlinked .star-code directory.")
    if cache_path.is_symlink():
        raise ValueError("Refusing symlinked privacy cache file.")
    payload = {
        "schema": 1,
        "policy_digest": p_digest,
        "config_digest": cfg_digest,
        "scanner_digest": s_digest,
        "entries": entries,
    }
    encoded = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=folder, prefix=".privacy-cache-", suffix=".tmp", delete=False
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            if os.name != "nt":
                os.fchmod(tmp_file.fileno(), 0o600)
            tmp_file.write(encoded)
            tmp_file.flush()
        if cache_path.is_symlink():
            tmp_path.unlink(missing_ok=True)
            tmp_path = None
            raise ValueError("Refusing symlinked privacy cache file.")
        for attempt in range(40):
            try:
                os.replace(tmp_path, cache_path)
                break
            except PermissionError:
                # On Windows another scan may hold the cache open for a moment.
                if os.name != "nt" or attempt == 39:
                    raise
                time.sleep(0.025)
        tmp_path = None
    except OSError as exc:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            tmp_path = None
        raise ValueError(f"Could not update local privacy cache: {_os_error_reason(exc)}") from None
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def scan_files(
    project: Path,
    *,
    scope: str = ".",
    config: dict | None = None,
    reveal: bool = False,
    incremental: bool = False,
    bundle: Path | None = None,
    skip_git_ignored: bool = False,
) -> dict:
    """Scan regular project files and filenames inside the approved project boundary.

    With skip_git_ignored, files and folders Git ignores (and doesn't track) are left out, because no commit or
    push publishes them. The publication gate uses that; a plain `privacy scan` reads everything."""
    root = Path(project).absolute()
    target = _safe_project_path(root, scope)
    if not target.is_dir():
        raise ValueError("Scan scope must be an existing directory inside the project.")
    cfg = config if config is not None else load_private_config(root)
    confirmed: list[dict] = []
    suspected: list[dict] = []
    benign: list[dict] = []
    scanned: list[str] = []
    skipped: list[dict] = []

    p_digest = policy_digest(bundle) if incremental else ""
    cfg_digest = _config_cache_digest(cfg) if incremental else ""
    s_digest = _scanner_digest() if incremental else ""
    cache_entries, cache_invalidated = (
        _load_privacy_cache(root, p_digest, cfg_digest, s_digest) if incremental else ({}, False)
    )
    new_cache_entries: dict[str, dict] = {}
    seen_scope_keys: set[str] = set()
    cached_benign_count = 0
    cache_hits = 0
    cache_misses = 0

    ignored = _git_ignored(root) if skip_git_ignored else set()
    ignored_count = 0
    for folder, dirs, filenames in os.walk(target):
        current = Path(folder)
        kept = []
        for name in sorted(dirs):
            child = current / name
            rel_dir = child.relative_to(root).as_posix()
            safe_dir = _sanitize_label(rel_dir, cfg, reveal=reveal)
            if rel_dir + "/" in ignored:
                ignored_count += 1
                continue
            if name in SKIP_DIRS:
                if name not in {".git", ".star-code"}:
                    skipped.append({"path": safe_dir, "reason": "excluded-directory"})
                continue
            if child.is_symlink():
                skipped.append({"path": safe_dir, "reason": "symlink"})
                continue
            kept.append(name)
        dirs[:] = kept

        for filename in sorted(filenames):
            path = current / filename
            if filename == ".git" and not path.is_symlink():
                continue
            rel = path.relative_to(root).as_posix()
            if rel in ignored:
                ignored_count += 1
                continue
            safe_rel = _sanitize_label(rel, cfg, reveal=reveal)
            entry_key = _cache_entry_key(rel) if incremental else ""
            if incremental:
                seen_scope_keys.add(entry_key)
            fn_findings = check_sensitive_filename(rel, cfg, surface="files", exposure="current", reveal=reveal)
            confirmed.extend(fn_findings)
            if path.is_symlink():
                skipped.append({"path": safe_rel, "reason": "symlink"})
                continue
            try:
                info = path.lstat()
            except OSError as exc:
                skipped.append({"path": safe_rel, "reason": f"unreadable: {_os_error_reason(exc)}"})
                continue
            if not stat.S_ISREG(info.st_mode):
                skipped.append({"path": safe_rel, "reason": "non-regular"})
                continue
            if info.st_size > MAX_SCAN_BYTES:
                skipped.append({"path": safe_rel, "reason": f"exceeds-{MAX_SCAN_BYTES}-bytes"})
                continue
            try:
                raw = path.read_bytes()
            except OSError as exc:
                skipped.append({"path": safe_rel, "reason": f"unreadable: {_os_error_reason(exc)}"})
                continue
            if b"\x00" in raw:
                skipped.append({"path": safe_rel, "reason": "binary"})
                continue
            if incremental:
                file_sha = hashlib.sha256(raw).hexdigest()
                cached = cache_entries.get(entry_key)
                if (
                    isinstance(cached, dict)
                    and cached.get("clean") is True
                    and cached.get("size") == info.st_size
                    and cached.get("mtime_ns") == info.st_mtime_ns
                    and cached.get("sha256") == file_sha
                    and isinstance(cached.get("benign_count"), int)
                    and cached["benign_count"] >= 0
                    and not fn_findings
                ):
                    cache_hits += 1
                    cached_benign_count += cached["benign_count"]
                    scanned.append(safe_rel)
                    new_cache_entries[entry_key] = cached
                    continue
                cache_misses += 1
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                skipped.append({"path": safe_rel, "reason": "non-utf8"})
                continue
            scanned.append(safe_rel)
            c, s, b = _scan_lines(text, location=rel, surface="files", exposure="current", config=cfg, reveal=reveal)
            confirmed.extend(c)
            suspected.extend(s)
            benign.extend(b)
            if incremental and not fn_findings and not c and not s:
                new_cache_entries[entry_key] = {
                    "size": info.st_size,
                    "mtime_ns": info.st_mtime_ns,
                    "sha256": file_sha,
                    "benign_count": len(b),
                    "clean": True,
                }

    if ignored_count:
        skipped.append({"path": "git-ignored", "reason": f"{ignored_count} files and folders that Git ignores; no "
                                                          "commit or push publishes them"})
    result = {
        "mode": "read-only" if not incremental else "incremental-local-cache",
        "scan_mode": "incremental" if incremental else "full",
        "surface": "files",
        "confirmed": confirmed,
        "suspected": suspected,
        "benign_count": len(benign) + cached_benign_count,
        "coverage": {"scanned": scanned, "skipped": skipped, "unavailable": []},
    }
    if incremental:
        if target.resolve() != root.resolve():
            final_cache_entries = {
                **{k: v for k, v in cache_entries.items() if k not in seen_scope_keys},
                **new_cache_entries,
            }
        else:
            final_cache_entries = new_cache_entries
        _save_privacy_cache(root, p_digest, cfg_digest, s_digest, final_cache_entries)
        result["cache"] = {
            "hits": cache_hits,
            "misses": cache_misses,
            "invalidated": cache_invalidated,
            "entries": len(final_cache_entries),
            "note": "Non-sensitive file hashes only; privacy gate always runs full live checks before publication.",
        }
    return result


def _run_git(project: Path, args: list[str]) -> tuple[int, str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _GIT_STRIP_ENV}
    env["GIT_CEILING_DIRECTORIES"] = str(project.absolute().parent)
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=project,
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        reason = _os_error_reason(exc) if isinstance(exc, OSError) else type(exc).__name__
        return 127, "", reason


def _git_ignored(project: Path) -> set[str]:
    """Untracked paths Git ignores, relative to the project ("dir/" for a whole folder). Empty when not a repo."""
    if not _is_git_repo(project):
        return set()
    code, out, _ = _run_git(project, ["ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory"])
    return {item for item in out.split("\x00") if item} if code == 0 else set()


def _is_git_repo(project: Path) -> bool:
    code, out, _ = _run_git(project, ["rev-parse", "--show-toplevel"])
    if code != 0 or not out.strip():
        return False
    return Path(out.strip()).resolve() == project.resolve()


def _validate_ref_arg(ref: str, name: str) -> str:
    if not isinstance(ref, str) or not ref.strip() or ref.startswith("-") or "\x00" in ref:
        raise ValueError(f"Invalid Git ref for {name}: must not be empty or start with '-'.")
    return ref


def _parse_unified_added_lines(diff_text: str, cfg: dict, *, reveal: bool) -> tuple[dict[str, list[str]], list[dict]]:
    """Extract added lines per target path from a quotepath=false, noprefix=false unified=0 Git diff."""
    added_lines: dict[str, list[str]] = {}
    binary_skipped: list[dict] = []
    current_file: str | None = None
    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            current_file = None
        elif line.startswith("Binary files ") and line.endswith(" differ"):
            m = re.search(r" and b/(.+) differ$", line)
            bpath = m.group(1) if m else "binary-diff"
            binary_skipped.append({"path": _sanitize_label(bpath, cfg, reveal=reveal), "reason": "binary-diff"})
        elif line.startswith("+++ "):
            target = line[4:]
            if target == "/dev/null":
                current_file = None
            elif target.startswith("b/"):
                current_file = target[2:]
                added_lines.setdefault(current_file, [])
            else:
                current_file = target
                added_lines.setdefault(current_file, [])
        elif line.startswith("+") and not line.startswith("+++") and current_file is not None:
            added_lines.setdefault(current_file, []).append(line[1:])
    return added_lines, binary_skipped


def scan_staged(
    project: Path,
    *,
    config: dict | None = None,
    reveal: bool = False,
) -> dict:
    """Scan staged Git filenames and added diff lines before committing."""
    root = Path(project).absolute()
    cfg = config if config is not None else load_private_config(root)
    confirmed: list[dict] = []
    suspected: list[dict] = []
    benign: list[dict] = []
    scanned: list[str] = []
    skipped: list[dict] = []
    unavailable: list[dict] = []

    if not _is_git_repo(root):
        unavailable.append({"surface": "staged", "reason": "Target directory is not a Git repository or git is unavailable."})
        return {
            "mode": "read-only",
            "surface": "staged",
            "confirmed": confirmed,
            "suspected": suspected,
            "benign_count": 0,
            "coverage": {"scanned": scanned, "skipped": skipped, "unavailable": unavailable},
        }

    code, names_out, err = _run_git(root, ["-c", "core.quotepath=false", "diff", "--cached", "--name-only", "-z"])
    if code != 0:
        unavailable.append({"surface": "staged", "reason": err.strip() or "git diff --cached failed"})
        return {
            "mode": "read-only",
            "surface": "staged",
            "confirmed": confirmed,
            "suspected": suspected,
            "benign_count": 0,
            "coverage": {"scanned": scanned, "skipped": skipped, "unavailable": unavailable},
        }

    staged_files = [item for item in names_out.split("\x00") if item]
    for rel in staged_files:
        scanned.append(_sanitize_label(rel, cfg, reveal=reveal))
        confirmed.extend(check_sensitive_filename(rel, cfg, surface="staged", exposure="current", reveal=reveal))

    code, diff_out, err = _run_git(
        root,
        [
            "-c", "core.quotepath=false",
            "-c", "diff.noprefix=false",
            "-c", "diff.mnemonicPrefix=false",
            "diff", "--cached", "--unified=0", "--no-color", "--no-ext-diff",
        ],
    )
    if code != 0:
        unavailable.append({"surface": "staged-diff", "reason": err.strip() or "git diff --cached failed"})
    else:
        added_lines, bin_skipped = _parse_unified_added_lines(diff_out, cfg, reveal=reveal)
        skipped.extend(bin_skipped)
        for rel, lines in added_lines.items():
            c, s, b = _scan_lines(
                "\n".join(lines), location=rel, surface="staged", exposure="current", config=cfg, reveal=reveal
            )
            confirmed.extend(c)
            suspected.extend(s)
            benign.extend(b)

    return {
        "mode": "read-only",
        "surface": "staged",
        "confirmed": confirmed,
        "suspected": suspected,
        "benign_count": len(benign),
        "coverage": {"scanned": scanned, "skipped": skipped, "unavailable": unavailable},
    }


def _check_identity_field(
    name: str,
    email: str,
    *,
    role: str,
    location: str,
    exposure: str,
    config: dict,
    reveal: bool,
    commit: str | None = None,
    ref: str | None = None,
) -> tuple[list[dict], list[dict]]:
    confirmed: list[dict] = []
    benign: list[dict] = []
    allowed_emails = config.get("allowed_emails", set())
    allowed_domains = config.get("allowed_domains", set())
    private_terms = [(term, _folded(term)) for term in config.get("private_terms", [])]

    if not name.strip() or not email.strip():
        confirmed.append(_finding(
            "confirmed", "git_identity_missing", location, f"{role}:missing",
            surface="git", exposure=exposure, config=config, commit=commit, ref=ref,
            evidence=f"Git {role} name or email is unset or empty.",
            reveal=False,
        ))
        return confirmed, benign

    folded_pair = _mask_public(_folded(f"{name} <{email}>"))
    for raw_term, key in private_terms:
        if key and key in folded_pair:
            confirmed.append(_finding(
                "confirmed", "private_term", location, raw_term,
                surface="git", exposure=exposure, config=config, commit=commit, ref=ref,
                evidence=f"Git {role} identity matched a configured local private term.",
                reveal=reveal,
            ))

    # Catch personal emails or credentials placed inside the Git name field itself.
    for match in _EMAIL_RE.finditer(name):
        addr = match.group(1)
        dom = addr.casefold().partition("@")[2]
        if not is_safe_noreply_email(addr, allowed_emails) and not is_synthetic_email(addr) and dom not in allowed_domains:
            confirmed.append(_finding(
                "confirmed", "git_identity_email", location, addr,
                surface="git", exposure=exposure, config=config, commit=commit, ref=ref,
                evidence=f"Git {role} name contains a non-noreply email address.",
                reveal=reveal,
            ))
    for match in _CREDENTIAL_RE.finditer(name):
        confirmed.append(_finding(
            "confirmed", "credential", location, match.group(0),
            surface="git", exposure=exposure, config=config, commit=commit, ref=ref,
            evidence=f"Git {role} name contains a credential pattern.",
            reveal=reveal,
        ))

    cleaned_email = email.strip().casefold()
    local_part, sep, email_domain = cleaned_email.partition("@")
    if is_safe_noreply_email(email, allowed_emails) or (bool(local_part) and sep == "@" and email_domain in allowed_domains):
        benign.append({
            "category": "git_identity",
            "location": _sanitize_label(location, config, reveal=reveal),
            "reason": "safe-noreply-or-allowed",
            "redacted": redact_value(email, "git_identity"),
        })
    else:
        confirmed.append(_finding(
            "confirmed", "git_identity_email", location, email,
            surface="git", exposure=exposure, config=config, commit=commit, ref=ref,
            evidence=f"Git {role} email is not a privacy-safe noreply or explicitly allowed identity.",
            reveal=reveal,
        ))
    return confirmed, benign


def _append_unique_findings(target: list[dict], items: list[dict], seen: set[tuple]) -> None:
    for item in items:
        key = (item.get("classification"), item.get("category"), item.get("location"), item.get("redacted"))
        if key not in seen:
            seen.add(key)
            target.append(item)


def _pieces(lines: list[str], limit: int):
    """Join lines into texts of at most limit bytes each (a single longer line is its own piece)."""
    piece: list[str] = []
    size = 0
    for line in lines:
        length = len(line.encode("utf-8", errors="replace")) + 1
        if piece and size + length > limit:
            yield "\n".join(piece)
            piece, size = [], 0
        piece.append(line)
        size += length
    if piece:
        yield "\n".join(piece)


def _scan_commit_diffs(
    root: Path,
    rev_args: list[str],
    head_id: str | None,
    cfg: dict,
    *,
    reveal: bool,
) -> tuple[list[dict], list[dict], list[dict], list[dict], list[dict], int]:
    """Scan added/renamed filenames and added diff lines across reachable commits (including merge commits)."""
    confirmed: list[dict] = []
    suspected: list[dict] = []
    benign: list[dict] = []
    skipped: list[dict] = []
    unavailable: list[dict] = []
    commits_scanned = 0

    code, sha_out, err = _run_git(root, ["rev-list", *rev_args])
    if code != 0:
        unavailable.append({"surface": "git-history-diffs", "reason": err.strip() or "git rev-list failed"})
        return confirmed, suspected, benign, skipped, unavailable, 0

    shas = [s.strip() for s in sha_out.splitlines() if s.strip()]
    # Every commit is read on its own. Before 0.4 a 16 MiB budget for the whole history stopped the check in any
    # big project, so the gate held every push there.
    for sha in shas:
        exposure = "current" if head_id and sha == head_id else "historical"
        short_sha = sha[:12]
        code_d, diff_out, err_d = _run_git(
            root,
            [
                "-c", "core.quotepath=false",
                "-c", "diff.noprefix=false",
                "-c", "diff.mnemonicPrefix=false",
                "diff-tree", "-m", "--root", "-r", "-p", "--unified=0", "--no-color", "--no-ext-diff",
                "--diff-filter=AMCR", "--format=", sha,
            ],
        )
        if code_d != 0:
            unavailable.append({"surface": f"git-diff:{short_sha}", "reason": err_d.strip() or "git diff-tree failed"})
            continue
        encoded_len = len(diff_out.encode("utf-8", errors="replace"))
        if encoded_len > MAX_COMMIT_DIFF_BYTES:
            unavailable.append({
                "surface": f"git-diff:{short_sha}",
                "reason": (f"Commit {short_sha} adds about {encoded_len // (1024 * 1024)} MiB of text, more than the "
                           f"{MAX_COMMIT_DIFF_BYTES // (1024 * 1024)} MiB Star Code reads from one commit, so it was "
                           "not checked. It is usually generated or vendored files. Check that commit yourself "
                           f"(git show --stat {short_sha}); the hold stays until it can be checked."),
            })
            continue
        commits_scanned += 1
        code_fn, names_out, _ = _run_git(
            root,
            ["-c", "core.quotepath=false", "diff-tree", "-m", "--root", "-r", "--no-commit-id", "--name-only", "-z", "--diff-filter=AMCR", sha],
        )
        seen_paths = set()
        seen_commit_findings: set[tuple] = set()
        if code_fn == 0:
            for rel in (item for item in names_out.split("\x00") if item):
                if rel in seen_paths:
                    continue
                seen_paths.add(rel)
                _append_unique_findings(
                    confirmed,
                    check_sensitive_filename(rel, cfg, surface="git-history", exposure=exposure, reveal=reveal, commit=sha),
                    seen_commit_findings,
                )
        added_lines, bin_skipped = _parse_unified_added_lines(diff_out, cfg, reveal=reveal)
        seen_bin = set()
        for item in bin_skipped:
            bkey = (item["path"], item["reason"])
            if bkey not in seen_bin:
                seen_bin.add(bkey)
                skipped.append({"path": f"git:{short_sha}:{item['path']}", "reason": item["reason"]})
        for rel, lines in added_lines.items():
            loc = f"git:commit:{short_sha}:{rel}"
            if rel not in seen_paths:
                seen_paths.add(rel)
                _append_unique_findings(
                    confirmed,
                    check_sensitive_filename(rel, cfg, surface="git-history", exposure=exposure, reveal=reveal, commit=sha),
                    seen_commit_findings,
                )
            # A big file is read in pieces of whole lines, so no line in it goes unchecked.
            for piece in _pieces(list(dict.fromkeys(lines)), MAX_SCAN_BYTES):
                c, s, b = _scan_lines(
                    piece, location=loc, surface="git-history", exposure=exposure, config=cfg, reveal=reveal, commit=sha
                )
                _append_unique_findings(confirmed, c, seen_commit_findings)
                _append_unique_findings(suspected, s, seen_commit_findings)
                benign.extend(b)
    return confirmed, suspected, benign, skipped, unavailable, commits_scanned


def check_git_identity(project, *, config: dict | None = None, reveal: bool = False) -> dict:
    """Check only the name and email the next commit would be signed with (Git settings and GIT_* overrides).

    Used before a commit, where the rest of scan_git (refs and history) has nothing new to say yet.
    Returns confirmed, benign and unavailable lists, like the other scans.
    """
    root = Path(project).absolute()
    cfg = config if config is not None else load_private_config(root)
    confirmed: list[dict] = []
    benign: list[dict] = []
    unavailable: list[dict] = []
    if not _is_git_repo(root):
        return {"confirmed": confirmed, "benign": benign, "unavailable": unavailable}
    code_n, name_out, err_n = _run_git(root, ["config", "--get", "user.name"])
    code_e, email_out, err_e = _run_git(root, ["config", "--get", "user.email"])
    if code_n not in (0, 1) or code_e not in (0, 1):
        unavailable.append({"surface": "git-config", "reason": (err_n or err_e).strip() or "git config failed"})
        return {"confirmed": confirmed, "benign": benign, "unavailable": unavailable}
    name = os.environ.get("GIT_AUTHOR_NAME") or name_out.strip()
    email = os.environ.get("GIT_AUTHOR_EMAIL") or email_out.strip()
    c, b = _check_identity_field(name, email, role="config", location="git:config", exposure="current",
                                 config=cfg, reveal=reveal)
    confirmed.extend(c)
    benign.extend(b)
    return {"confirmed": confirmed, "benign": benign, "unavailable": unavailable}


def scan_git(
    project: Path,
    *,
    config: dict | None = None,
    reveal: bool = False,
    base_ref: str | None = None,
    target_ref: str = "HEAD",
    check_history: bool = True,
    unpushed_only: bool = False,
    remote: str | None = None,
    sent_refs_only: bool = False,
    all_refs: bool = False,
) -> dict:
    """Audit Git config/env identity, refs/tags, author & committer metadata, messages, trailers, and reachable history diffs.

    unpushed_only limits the history to commits that no remote branch has yet, which is what a push can still
    keep out. With no remote branches at all, the whole history is checked, as for a first push.

    For one push, remote names where it goes: only commits that remote's branches lack are checked, and a
    remote with no branches here (or "", a destination that is not a known remote) gets the whole history.
    sent_refs_only reads branches, tags and HEAD, which is what a push sends, and leaves out local-only refs
    such as stashes and backups; all_refs (a mirror push) reads every ref.
    """
    root = Path(project).absolute()
    cfg = config if config is not None else load_private_config(root)
    if base_ref is not None:
        _validate_ref_arg(base_ref, "base_ref")
    _validate_ref_arg(target_ref, "target_ref")

    confirmed: list[dict] = []
    suspected: list[dict] = []
    benign: list[dict] = []
    scanned: list[str] = []
    skipped: list[dict] = []
    unavailable: list[dict] = []

    if not _is_git_repo(root):
        unavailable.append({"surface": "git", "reason": "Target directory is not a Git repository or git is unavailable."})
        return {
            "mode": "read-only",
            "surface": "git",
            "confirmed": confirmed,
            "suspected": suspected,
            "benign_count": 0,
            "coverage": {"scanned": scanned, "skipped": skipped, "unavailable": unavailable},
        }

    # 1. Effective Git user.name / user.email configuration + ambient GIT_* identity overrides
    code_n, name_out, err_n = _run_git(root, ["config", "--get", "user.name"])
    code_e, email_out, err_e = _run_git(root, ["config", "--get", "user.email"])
    if code_n not in (0, 1) or code_e not in (0, 1):
        unavailable.append({"surface": "git-config", "reason": (err_n or err_e).strip() or "git config failed"})
    else:
        scanned.append("git:config:user")
        c, b = _check_identity_field(
            name_out.strip(), email_out.strip(), role="config",
            location="git:config", exposure="current", config=cfg, reveal=reveal
        )
        confirmed.extend(c)
        benign.extend(b)

    for role, env_n, env_e in (
        ("env-author", "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL"),
        ("env-committer", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"),
    ):
        if os.environ.get(env_n) or os.environ.get(env_e):
            scanned.append(f"git:{role}")
            c_env, b_env = _check_identity_field(
                os.environ.get(env_n, name_out.strip()),
                os.environ.get(env_e, email_out.strip()),
                role=role, location=f"git:{role}", exposure="current", config=cfg, reveal=reveal,
            )
            confirmed.extend(c_env)
            benign.extend(b_env)

    # 2. Local branches, tags, and annotated taggers/messages
    code_r, refs_out, err_r = _run_git(
        root,
        ["for-each-ref", "--format=%(refname:short)%1f%(objecttype)%1f%(taggername)%1f%(taggeremail)%1f%(contents)%00", "refs/heads", "refs/tags"],
    )
    if code_r != 0:
        unavailable.append({"surface": "git-refs", "reason": err_r.strip() or "git for-each-ref failed"})
    else:
        scanned.append("git:refs")
        for rec in refs_out.split("\x00"):
            rec = rec.lstrip("\n")
            if not rec.strip():
                continue
            parts = rec.split("\x1f", 4)
            ref_name = parts[0]
            obj_type = parts[1] if len(parts) > 1 else ""
            tagger_name = parts[2] if len(parts) > 2 else ""
            tagger_email = (parts[3] if len(parts) > 3 else "").strip().lstrip("<").rstrip(">")
            tag_contents = parts[4] if len(parts) > 4 else ""
            c, s, b = _scan_lines(
                ref_name, location=f"git:ref:{ref_name}", surface="git", exposure="current",
                config=cfg, reveal=reveal, ref=ref_name,
            )
            confirmed.extend(c)
            suspected.extend(s)
            benign.extend(b)
            if obj_type == "tag":
                if tagger_name or tagger_email:
                    c_t, b_t = _check_identity_field(
                        tagger_name, tagger_email, role="tagger",
                        location=f"git:tag:{ref_name}:tagger", exposure="current",
                        config=cfg, reveal=reveal, ref=ref_name,
                    )
                    confirmed.extend(c_t)
                    benign.extend(b_t)
                if tag_contents.strip():
                    c_m, s_m, b_m = _scan_lines(
                        tag_contents, location=f"git:tag:{ref_name}:message", surface="git",
                        exposure="current", config=cfg, reveal=reveal, ref=ref_name,
                    )
                    confirmed.extend(c_m)
                    suspected.extend(s_m)
                    benign.extend(b_m)

    # 3. Commits (author, committer, subject, body, trailers, and historical added diffs/filenames)
    code_head, head_sha, _ = _run_git(root, ["rev-parse", "--verify", "HEAD"])
    head_id = head_sha.strip() if code_head == 0 and head_sha.strip() else None
    code_any, any_sha, _ = _run_git(root, ["rev-list", "--all", "-n", "1"])
    has_commits = bool(head_id) or (code_any == 0 and bool(any_sha.strip()))

    if has_commits:
        if base_ref:
            rev_args = [f"{base_ref}..{target_ref}"]
        elif check_history:
            rev_args = ["--all"]
            if sent_refs_only and not all_refs:
                rev_args = ["--branches", "--tags"] + (["HEAD"] if head_id else [])
            if unpushed_only:
                known = remote is not None and bool(_REMOTE_NAME_RE.fullmatch(remote or ""))
                where = f"refs/remotes/{remote}/" if known else "refs/remotes"
                code_rr, remote_refs, _ = (_run_git(root, ["for-each-ref", "--count=1", "--format=%(refname)", where])
                                           if remote is None or known else (1, "", ""))
                if code_rr == 0 and remote_refs.strip():
                    rev_args = rev_args + ["--not", f"--remotes={remote}" if known else "--remotes"]
                    scanned.append("git:unpushed-only")
        else:
            rev_args = ["-n", "1", target_ref]

        fmt = "%H%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%s%x1f%b"
        code_l, log_out, err_l = _run_git(root, ["log", "-z", f"--format={fmt}", *rev_args])
        if code_l != 0:
            unavailable.append({"surface": "git-history", "reason": err_l.strip() or "git log failed"})
        else:
            records = [rec for rec in log_out.split("\x00") if rec]
            scanned.append(f"git:commits:{len(records)}")
            for rec in records:
                parts = rec.split("\x1f", 6)
                if len(parts) < 7:
                    continue
                sha, an, ae, cn, ce, subject, body = parts
                exposure = "current" if head_id and sha == head_id else "historical"
                short_sha = sha[:12]
                loc = f"git:commit:{short_sha}"

                c_a, b_a = _check_identity_field(
                    an, ae, role="author", location=f"{loc}:author",
                    exposure=exposure, config=cfg, reveal=reveal, commit=sha
                )
                c_c, b_c = _check_identity_field(
                    cn, ce, role="committer", location=f"{loc}:committer",
                    exposure=exposure, config=cfg, reveal=reveal, commit=sha
                )
                confirmed.extend(c_a)
                confirmed.extend(c_c)
                benign.extend(b_a)
                benign.extend(b_c)

                full_msg = subject + ("\n" + body if body else "")
                for trailer in _TRAILER_EMAIL_RE.finditer(full_msg):
                    t_key, t_name, t_email = trailer.group(1), trailer.group(2), trailer.group(3)
                    c_t, b_t = _check_identity_field(
                        t_name, t_email, role=f"trailer:{t_key}", location=f"{loc}:trailer",
                        exposure=exposure, config=cfg, reveal=reveal, commit=sha
                    )
                    confirmed.extend(c_t)
                    benign.extend(b_t)

                def _strip_trailer_angle_email(match: re.Match[str]) -> str:
                    t_key, t_name, t_email = match.group(1), match.group(2), match.group(3)
                    if (
                        "@" in t_email
                        and not _LOCAL_PATH_RE.search(t_email)
                        and not _CREDENTIAL_RE.search(t_email)
                        and not _PRIVATE_URL_RE.search(t_email)
                    ):
                        return f"{t_key}: {t_name}"
                    return match.group(0)

                stripped_msg = _TRAILER_EMAIL_RE.sub(_strip_trailer_angle_email, full_msg)
                c_m, s_m, b_m = _scan_lines(
                    stripped_msg, location=f"{loc}:message", surface="git",
                    exposure=exposure, config=cfg, reveal=reveal, commit=sha
                )
                confirmed.extend(c_m)
                suspected.extend(s_m)
                benign.extend(b_m)

        # Also scan historical committed filenames & added diff lines so deleted files in history are caught!
        if check_history or base_ref:
            c_d, s_d, b_d, sk_d, un_d, diff_count = _scan_commit_diffs(root, rev_args, head_id, cfg, reveal=reveal)
            confirmed.extend(c_d)
            suspected.extend(s_d)
            benign.extend(b_d)
            skipped.extend(sk_d)
            unavailable.extend(un_d)
            scanned.append(f"git:commit-diffs:{diff_count}")
    else:
        scanned.append("git:commits:0")

    return {
        "mode": "read-only",
        "surface": "git",
        "head": head_id,
        "confirmed": confirmed,
        "suspected": suspected,
        "benign_count": len(benign),
        "coverage": {"scanned": scanned, "skipped": skipped, "unavailable": unavailable},
    }


def scan_archive(
    archive_path: Path,
    *,
    config: dict | None = None,
    reveal: bool = False,
) -> dict:
    """Scan ZIP archive comments, member names, member comments and UTF-8 member contents with streaming ZIP-bomb caps."""
    path = Path(archive_path)
    cfg = config or {"private_terms": [], "allowed_emails": set(), "allowed_domains": set()}
    safe_archive_name = _sanitize_label(path.name, cfg, reveal=reveal)
    confirmed: list[dict] = []
    suspected: list[dict] = []
    benign: list[dict] = []
    scanned: list[str] = []
    skipped: list[dict] = []
    unavailable: list[dict] = []

    if path.is_symlink() or not path.is_file():
        unavailable.append({"surface": "archive", "reason": f"Archive is missing or linked: {safe_archive_name}"})
        return {
            "mode": "read-only",
            "surface": "archive",
            "confirmed": confirmed,
            "suspected": suspected,
            "benign_count": 0,
            "coverage": {"scanned": scanned, "skipped": skipped, "unavailable": unavailable},
        }

    try:
        with zipfile.ZipFile(path, "r") as zf:
            if zf.comment:
                text = zf.comment.decode("utf-8", errors="replace")
                c, s, b = _scan_lines(text, location=f"{safe_archive_name}:comment", surface="archive",
                                      exposure="current", config=cfg, reveal=reveal)
                confirmed.extend(c)
                suspected.extend(s)
                benign.extend(b)
            infos = zf.infolist()
            if len(infos) > MAX_ARCHIVE_MEMBERS:
                unavailable.append({
                    "surface": "archive",
                    "reason": f"Archive {safe_archive_name} exceeds maximum member limit ({MAX_ARCHIVE_MEMBERS}).",
                })
                return {
                    "mode": "read-only",
                    "surface": "archive",
                    "confirmed": confirmed,
                    "suspected": suspected,
                    "benign_count": len(benign),
                    "coverage": {"scanned": scanned, "skipped": skipped, "unavailable": unavailable},
                }
            total_uncompressed = 0
            for info in infos:
                member_loc = f"{safe_archive_name}!{info.filename}"
                safe_member_loc = _sanitize_label(member_loc, cfg, reveal=reveal)
                confirmed.extend(check_sensitive_filename(info.filename, cfg, surface="archive", exposure="current", reveal=reveal))
                if info.comment:
                    ctext = info.comment.decode("utf-8", errors="replace")
                    c, s, b = _scan_lines(ctext, location=f"{safe_member_loc}:comment", surface="archive",
                                          exposure="current", config=cfg, reveal=reveal)
                    confirmed.extend(c)
                    suspected.extend(s)
                    benign.extend(b)
                if info.is_dir():
                    continue
                # Stream bounded bytes rather than trusting spoofable ZIP header file_size.
                try:
                    with zf.open(info, "r") as member_stream:
                        raw = member_stream.read(MAX_SCAN_BYTES + 1)
                except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error):
                    unavailable.append({
                        "surface": f"archive:{_sanitize_label(path.name, cfg, reveal=reveal)}:{_sanitize_label(info.filename, cfg, reveal=reveal)}",
                        "reason": "encrypted-or-unreadable-archive-member",
                    })
                    continue
                total_uncompressed += len(raw)
                if total_uncompressed > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
                    unavailable.append({
                        "surface": "archive",
                        "reason": f"Archive {safe_archive_name} exceeded cumulative uncompressed scan cap ({MAX_ARCHIVE_UNCOMPRESSED_BYTES} bytes).",
                    })
                    break
                if len(raw) > MAX_SCAN_BYTES:
                    skipped.append({"path": safe_member_loc, "reason": f"exceeds-{MAX_SCAN_BYTES}-bytes"})
                    continue
                if b"\x00" in raw:
                    skipped.append({"path": safe_member_loc, "reason": "binary"})
                    continue
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    skipped.append({"path": safe_member_loc, "reason": "non-utf8"})
                    continue
                scanned.append(safe_member_loc)
                c, s, b = _scan_lines(text, location=safe_member_loc, surface="archive",
                                      exposure="current", config=cfg, reveal=reveal)
                confirmed.extend(c)
                suspected.extend(s)
                benign.extend(b)
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error) as exc:
        reason = _os_error_reason(exc) if isinstance(exc, OSError) else "corrupt-or-unreadable-archive"
        unavailable.append({"surface": "archive", "reason": f"Could not inspect archive {safe_archive_name}: {reason}"})

    return {
        "mode": "read-only",
        "surface": "archive",
        "confirmed": confirmed,
        "suspected": suspected,
        "benign_count": len(benign),
        "coverage": {"scanned": scanned, "skipped": skipped, "unavailable": unavailable},
    }


def _disclosure_covers(finding: dict, destination: str | None, disclosures: list[dict] | tuple[dict, ...]) -> bool:
    """Require an exact destination, category, redacted fingerprint, and (if specified) location match."""
    if not destination or not disclosures:
        return False
    for entry in disclosures:
        if (
            entry.get("status", "active") == "active"
            and entry.get("destination") == destination
            and entry.get("category") == finding.get("category")
            and entry.get("redacted")
            and entry.get("redacted") == finding.get("redacted")
            and (not entry.get("location") or entry.get("location") == finding.get("location"))
        ):
            return True
    return False


def gate_publication(
    project: Path,
    *,
    scope: str = ".",
    revision: str | None = None,
    destination: str | None = None,
    check_files: bool = True,
    check_staged: bool = False,
    check_git: bool = True,
    check_history: bool = True,
    require_git: bool = False,
    base_ref: str | None = None,
    target_ref: str = "HEAD",
    text_inputs: tuple[tuple[str, str], ...] | list[tuple[str, str]] = (),
    archive_paths: tuple[Path, ...] | list[Path] = (),
    extra_terms: tuple[str, ...] | list[str] = (),
    reveal: bool = False,
    disclosures: tuple[dict, ...] | list[dict] = (),
    unpushed_only: bool = False,
    remote: str | None = None,
    sent_refs_only: bool = False,
    all_refs: bool = False,
) -> dict:
    """Run the fail-closed local privacy publication gate for the exact target revision/artifacts."""
    root = Path(project).absolute()
    cfg = load_private_config(root, extra_terms=extra_terms)
    confirmed: list[dict] = []
    suspected: list[dict] = []
    approved_disclosures: list[dict] = []
    benign_count = 0
    scanned: list[str] = []
    skipped: list[dict] = []
    unavailable: list[dict] = []
    detected_rev = revision

    def merge(report: dict) -> None:
        nonlocal benign_count
        for item in report["confirmed"]:
            if _disclosure_covers(item, destination, disclosures):
                approved_disclosures.append({**item, "approved_destination": destination})
            else:
                confirmed.append(item)
        suspected.extend(report["suspected"])
        benign_count += report.get("benign_count", 0)
        cov = report["coverage"]
        scanned.extend(cov["scanned"])
        skipped.extend(cov["skipped"])
        unavailable.extend(cov["unavailable"])

    if check_files:
        merge(scan_files(root, scope=scope, config=cfg, reveal=reveal, skip_git_ignored=True))

    has_git_dir = (root / ".git").exists()
    if check_staged:
        if has_git_dir or require_git:
            merge(scan_staged(root, config=cfg, reveal=reveal))
        else:
            unavailable.append({"surface": "staged", "reason": "No Git repository found for staged check."})

    if check_git:
        if has_git_dir or require_git:
            git_rep = scan_git(
                root, config=cfg, reveal=reveal,
                base_ref=base_ref, target_ref=target_ref, check_history=check_history,
                unpushed_only=unpushed_only, remote=remote, sent_refs_only=sent_refs_only, all_refs=all_refs,
            )
            if detected_rev is None and git_rep.get("head"):
                detected_rev = git_rep["head"]
            merge(git_rep)
        else:
            skipped.append({"path": ".git", "reason": "not-a-git-repository"})

    for label, body in text_inputs:
        merge(scan_text(body, label=label, surface="publication-text", exposure="current", config=cfg, reveal=reveal))

    for archive in archive_paths:
        merge(scan_archive(Path(archive), config=cfg, reveal=reveal))

    if confirmed:
        decision = "blocked-incident"
        ok = False
        incident_required = True
        next_steps = [
            "Pause ongoing work and outward publication for this project immediately.",
            "Record a redacted incident via `workflow privacy-incident` without storing raw sensitive values.",
            "Notify the owner privately in plain English with affected paths/refs/commits, current vs historical status, and remediation options.",
            "Do not silently delete files or rewrite Git history; wait for explicit owner direction and re-verify before resuming.",
        ]
    elif unavailable:
        decision = "held"
        ok = False
        incident_required = False
        next_steps = [
            "Hold the affected outward publication until unavailable privacy checks can run.",
            "Inspect coverage.unavailable, resolve the missing tool or input, and re-run `privacy gate`.",
        ]
    elif suspected:
        decision = "held-review"
        ok = False
        incident_required = False
        next_steps = [
            "Investigate suspected matches locally and privately without declaring a project-wide breach.",
            "Confirm whether each match is benign or a real personal detail before proceeding with outward publication.",
        ]
    else:
        decision = "allowed"
        ok = True
        incident_required = False
        next_steps = [
            "All executed local privacy checks passed for the stated scope; verify any skipped surfaces before publishing.",
        ]

    return {
        "mode": "read-only",
        "decision": decision,
        "ok": ok,
        "incident_required": incident_required,
        "repository": _sanitize_label(root.name, cfg, reveal=reveal),
        "scope": _sanitize_label(scope, cfg, reveal=reveal),
        "revision": detected_rev or "working-tree",
        "destination": destination,
        "policy_digest": policy_digest(),
        "private_config_loaded": cfg["loaded"],
        "config_warnings": cfg["warnings"],
        "summary": {
            "confirmed": len(confirmed),
            "suspected": len(suspected),
            "approved_disclosures": len(approved_disclosures),
            "benign": benign_count,
            "scanned": len(scanned),
            "skipped": len(skipped),
            "unavailable": len(unavailable),
        },
        "confirmed": confirmed,
        "suspected": suspected,
        "approved_disclosures": approved_disclosures,
        "coverage": {
            "scanned": scanned,
            "skipped": skipped,
            "unavailable": unavailable,
        },
        "limitations": list(DEFAULT_LIMITATIONS),
        "host_data_note": HOST_DATA_NOTE,
        "recommended_next_steps": next_steps,
    }
