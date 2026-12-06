"""Local efficiency utilities and read-only /starcode-pass assessment for Star Code v0.4 (Experimental).

Runs strictly offline using Python's standard library with zero telemetry, zero network calls,
and zero writes during read-only inspection.
"""

from __future__ import annotations

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess

from shared import privacy

SKIP_DIRS = frozenset({
    ".git",
    ".star-code",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    "build",
    "target",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
})

LANGUAGE_BY_SUFFIX = {
    ".py": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".jsx": "JavaScript",
    ".rs": "Rust",
    ".go": "Go",
    ".c": "C",
    ".h": "C/C++",
    ".cpp": "C++",
    ".hpp": "C++",
    ".java": "Java",
    ".kt": "Kotlin",
    ".swift": "Swift",
    ".cs": "C#",
    ".rb": "Ruby",
    ".php": "PHP",
    ".sh": "Shell",
    ".html": "HTML",
    ".css": "CSS",
    ".md": "Markdown",
    ".json": "JSON",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".toml": "TOML",
}

MANIFEST_FILES = frozenset({
    "pyproject.toml",
    "requirements.txt",
    "setup.py",
    "package.json",
    "tsconfig.json",
    "Cargo.toml",
    "go.mod",
    "CMakeLists.txt",
    "meson.build",
    "Makefile",
    "Package.swift",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "Gemfile",
    "composer.json",
    "plugin.json",
})

MAP_PATH_TOKEN_RE = re.compile(
    r"`([A-Za-z0-9._-]+/[A-Za-z0-9._/*-]*|"
    r"[A-Za-z0-9._-]+\.(?:py|md|txt|json|js|mjs|cjs|ts|tsx|jsx|html|css|yml|yaml|toml|sh|rs|go|c|h|cpp|hpp|java|kt|swift|cs|rb|php))`"
)

CRITICAL_LINE_RE = re.compile(
    r"(?:"
    r"\b[A-Z][A-Za-z0-9_]*(?:Error|Exception)\b|"
    r"(?i:"
    r"\berror\b|\bfail(?:ed|ure|ing)?\b|\bwarn(?:ing)?\b|\btraceback\b|\bexception\b|"
    r"\bassertionerror\b|\bfatal\b|segmentation\s+fault|"
    r"exited\s+with\s+(?:code|status)\s*[1-9]\d*|\bexit(?:\s+code)?\s*[:=]?\s*\d+|\breturn\s*code\b|"
    r"\bcannot\b|permission\s+denied|\baborted\b|\bkilled\b|"
    r"\bconfirmed\b|\bsuspected\b|\bblocked\b|\bheld\b|\bdenied\b|\brefus(?:ed|ing)?\b|"
    r"\bincident\b|\bprivacy\b|\bnot\b|\bnever\b|\bonly\b|"
    r"\bran\s+\d+\s+tests?\b|\b\d+\s+passed\b|\b\d+\s+failed\b|\bok\s*\("
    r"))"
)
PASS_NOISE_RE = re.compile(r"^\s*(?:test_[\w.]+\s+\([^)]+\)\s+\.\.\.\s+ok|ok\s+\d+|PASS\b|\[[\d/]+\]\s+)", re.I)

PASS_MODES = ("quick", "comprehensive", "followup")
QUICK_FILE_CAP = 60
AUTO_INVENTORY_OBSERVATIONS = frozenset({
    "privacy-incident-active",
    "missing-api-map",
    "missing-code-map",
    "no-test-suite-detected",
})
_METRIC_FINDING_RE = re.compile(r"^([a-z0-9-]+):(\d+)$")


def _digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_rel(root: Path, rel: str) -> Path:
    path = Path(rel)
    if path.anchor or ".." in path.parts:
        raise ValueError(f"Path escapes approved scope: {rel!r}")
    cur = root
    for part in path.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f"Refusing symlinked path component: {rel!r}")
    return cur


def _git_revision(project: Path) -> str:
    resolved_project = Path(project).resolve()
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_") or k == "GIT_EXEC_PATH"
    }
    env["GIT_CEILING_DIRECTORIES"] = str(resolved_project.parent)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        top_proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=resolved_project,
            env=env,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if top_proc.returncode != 0 or not top_proc.stdout.strip():
            return "untracked"
        if Path(top_proc.stdout.strip()).resolve() != resolved_project:
            return "untracked"
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=resolved_project,
            env=env,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return "untracked"
    if proc.returncode == 0 and proc.stdout.strip():
        return proc.stdout.strip()
    return "untracked"


def _read_profile_readonly(project: Path) -> dict:
    db = project / ".star-code" / "profile.sqlite3"
    if not db.exists() or db.is_symlink() or not db.is_file():
        return {}
    try:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            if conn.execute("PRAGMA application_id").fetchone()[0] != 0x53545046:
                return {}
            return dict(conn.execute("SELECT field, value FROM choices"))
    except (OSError, sqlite3.Error, ValueError):
        return {}


def _read_workflow_state_readonly(project: Path) -> dict | None:
    db = project / ".star-code" / "workflow.sqlite3"
    if not db.exists() or db.is_symlink() or not db.is_file():
        return None
    try:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            row = conn.execute("SELECT body FROM workflow WHERE id = 1").fetchone()
            if row and isinstance(row[0], str):
                data = json.loads(row[0])
                if isinstance(data, dict):
                    return data
    except (OSError, sqlite3.Error, ValueError):
        return None
    return None


def _maps_enabled(profile: dict, wf_state: dict | None) -> bool:
    if profile.get("maps") == "off":
        return False
    if isinstance(wf_state, dict):
        maps_cfg = wf_state.get("maps")
        if isinstance(maps_cfg, dict) and maps_cfg.get("enabled") is False:
            return False
    return True


def _file_meta(scope: Path, name: str) -> dict:
    path = scope / name
    if path.is_symlink():
        return {"exists": False, "symlink_rejected": True}
    if not path.is_file():
        return {"exists": False}
    raw = path.read_bytes()
    return {
        "exists": True,
        "bytes": len(raw),
        "sha256": _digest_bytes(raw),
    }


def context_digest(project: Path, scope: Path, bundle: Path) -> dict:
    """Return a compact, verified, read-only session context digest."""
    project = Path(project).resolve()
    scope = Path(scope).resolve()
    bundle = Path(bundle).resolve()

    registry = json.loads((bundle / "shared" / "commands.json").read_text(encoding="utf-8"))
    profile = _read_profile_readonly(project)
    wf_state = _read_workflow_state_readonly(project)
    maps_enabled = _maps_enabled(profile, wf_state)

    active_incident = False
    recorded_passes = 0
    if isinstance(wf_state, dict):
        priv_state = wf_state.get("privacy") or {}
        incidents = priv_state.get("incidents") or []
        active_incident = any(
            isinstance(item, dict) and item.get("status") == "active" for item in incidents
        ) or (
            isinstance(priv_state.get("incident"), dict)
            and priv_state["incident"].get("status") == "active"
        )
        recorded_passes = len(wf_state.get("passes") or [])

    try:
        rel_scope = scope.relative_to(project).as_posix()
    except ValueError:
        rel_scope = "."

    payload = {
        "mode": "read-only",
        "version": registry.get("version", "unknown"),
        "foundations": list(registry.get("foundations", ("code-privacy", "code-bounds", "plain-english"))),
        "policy_digest": privacy.policy_digest(bundle),
        "scope": rel_scope,
        "revision": _git_revision(project),
        "profile_present": bool(profile),
        "workflow_present": wf_state is not None,
        "active_privacy_incident": active_incident,
        "recorded_passes": recorded_passes,
        "maps": {
            "enabled": maps_enabled,
            "api_map": _file_meta(scope, "API_MAP.md") if maps_enabled else {"skipped": "opted-out"},
            "code_map": _file_meta(scope, "CODE_MAP.md") if maps_enabled else {"skipped": "opted-out"},
        },
    }
    normalized = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload["session_digest"] = _digest_bytes(normalized)
    return payload


def map_index(
    project: Path,
    scope: Path,
    *,
    query: str | None = None,
    verify_paths: bool = True,
) -> dict:
    """Read-only navigation lookup across API_MAP.md and CODE_MAP.md with live path verification."""
    project = Path(project).resolve()
    scope = Path(scope).resolve()
    cfg = privacy.load_private_config(project)
    profile = _read_profile_readonly(project)
    wf_state = _read_workflow_state_readonly(project)
    if not _maps_enabled(profile, wf_state):
        return {
            "mode": "read-only",
            "status": "opted-out",
            "maps_enabled": False,
            "message": "Default API_MAP.md and CODE_MAP.md navigation is disabled for this project (--maps off).",
            "entries": [],
            "stale_paths": [],
        }

    safe_query = privacy._sanitize_label(query, cfg, reveal=False) if query else None
    folded_q = safe_query.strip().casefold() if safe_query else None
    files_checked: list[str] = []
    entries: list[dict] = []
    verified_paths: set[str] = set()
    stale_paths: set[str] = set()

    for map_name in ("API_MAP.md", "CODE_MAP.md"):
        map_path = scope / map_name
        if map_path.is_symlink() or not map_path.is_file():
            continue
        files_checked.append(map_name)
        current_heading = map_name
        lines = map_path.read_text(encoding="utf-8", errors="replace").splitlines()
        for lineno, line in enumerate(lines, 1):
            heading_match = re.match(r"^(#{1,4})\s+(.+?)\s*$", line)
            if heading_match:
                current_heading = heading_match.group(2)

            line_tokens: list[str] = []
            line_verified: list[str] = []
            line_stale: list[str] = []
            for raw_tok in MAP_PATH_TOKEN_RE.findall(line):
                if raw_tok.startswith(("http://", "https://")) or "*" in raw_tok or raw_tok.endswith("/"):
                    continue
                raw_parts = [p for p in re.split(r"[\\/]+", raw_tok) if p]
                if not raw_parts:
                    continue
                if ".star-code" in raw_parts or ".git" in raw_parts:
                    continue
                if ".." in raw_parts or raw_tok.startswith(("/", "\\")) or ":" in raw_parts[0]:
                    safe_bad = privacy._sanitize_label(raw_tok, cfg, reveal=False)
                    line_tokens.append(safe_bad)
                    line_stale.append(safe_bad)
                    stale_paths.add(safe_bad)
                    continue
                norm_parts = [p for p in raw_parts if p != "."]
                if not norm_parts:
                    continue
                norm_tok = "/".join(norm_parts)
                safe_tok = privacy._sanitize_label(norm_tok, cfg, reveal=False)
                if "/" not in norm_tok:
                    try:
                        top_candidate = _safe_rel(scope, norm_tok)
                    except ValueError:
                        line_tokens.append(safe_tok)
                        line_stale.append(safe_tok)
                        stale_paths.add(safe_tok)
                        continue
                    if not top_candidate.is_file():
                        continue
                    line_tokens.append(safe_tok)
                    if verify_paths:
                        line_verified.append(safe_tok)
                        verified_paths.add(safe_tok)
                    continue

                line_tokens.append(safe_tok)
                try:
                    candidate = _safe_rel(scope, norm_tok)
                except ValueError:
                    line_stale.append(safe_tok)
                    stale_paths.add(safe_tok)
                    continue
                if verify_paths:
                    if candidate.exists():
                        line_verified.append(safe_tok)
                        verified_paths.add(safe_tok)
                    else:
                        line_stale.append(safe_tok)
                        stale_paths.add(safe_tok)

            safe_heading = privacy._sanitize_label(current_heading, cfg, reveal=False)
            safe_text = privacy._sanitize_label(line.strip(), cfg, reveal=False)[:220]
            if folded_q:
                haystack = f"{safe_heading}\n{safe_text}".casefold()
                if folded_q not in haystack:
                    continue
            elif not heading_match and not line_tokens:
                continue
            entries.append({
                "map": map_name,
                "line": lineno,
                "section": safe_heading,
                "text": safe_text,
                "verified_paths": sorted(set(line_verified)),
                "stale_paths": sorted(set(line_stale)),
            })

    return {
        "mode": "read-only",
        "status": "ok" if files_checked else "no-maps",
        "maps_enabled": True,
        "maps_checked": files_checked,
        "query": safe_query,
        "entry_count": len(entries),
        "verified_path_count": len(verified_paths),
        "stale_paths": sorted(stale_paths),
        "entries": entries[:120],
        "truncated": len(entries) > 120,
        "note": "Map entries are a navigation index only; verify actual source files before editing.",
    }


def condense_output(
    text: str,
    *,
    max_lines: int = 60,
    redact: bool = False,
    config: dict | None = None,
) -> dict:
    """Locally and reversibly condense noisy logs while preserving errors, warnings, exit codes, and counts."""
    if max_lines < 5:
        raise ValueError("max_lines must be at least 5.")

    original_bytes = len(text.encode("utf-8"))
    working = text
    redacted_count = 0
    if redact:
        scan = privacy.scan_text(working, label="condense", config=config, reveal=False)
        redacted_count = len(scan["confirmed"]) + len(scan["suspected"])
        scrubbed = privacy.scrub_text_for_condenser(working, config=config)
        if scrubbed != working:
            working = scrubbed
            redacted_count = max(redacted_count, 1)
        verify_scan = privacy.scan_text(working, label="condense", config=config, reveal=False)
        if verify_scan["confirmed"] or verify_scan["suspected"]:
            raise ValueError("Condenser redaction check failed: residual sensitive pattern remained after scrubbing.")

    working_bytes = len(working.encode("utf-8"))
    raw_lines = working.splitlines()
    original_lines = len(raw_lines)

    # Pass 1: Collapse consecutive identical lines and consecutive passing-test noise.
    # Each entry stores (rendered_line, is_critical, raw_line_span, omitted_within_entry).
    collapsed: list[tuple[str, bool, int, int]] = []
    idx = 0
    while idx < original_lines:
        line = raw_lines[idx]
        is_critical = bool(CRITICAL_LINE_RE.search(line))
        if not is_critical:
            run_end = idx + 1
            while run_end < original_lines and raw_lines[run_end] == line:
                run_end += 1
            span = run_end - idx
            if span >= 2:
                marker = f"{line}  [repeated {span}x]"
                if len(marker.encode("utf-8")) < span * (len(line.encode("utf-8")) + 1):
                    collapsed.append((marker, False, span, span - 1))
                    idx = run_end
                    continue
            if PASS_NOISE_RE.match(line):
                noise_end = idx + 1
                while (
                    noise_end < original_lines
                    and not CRITICAL_LINE_RE.search(raw_lines[noise_end])
                    and PASS_NOISE_RE.match(raw_lines[noise_end])
                ):
                    noise_end += 1
                noise_span = noise_end - idx
                if noise_span >= 3:
                    collapsed.append((f"[... {noise_span} passing/progress lines omitted ...]", False, noise_span, noise_span))
                    idx = noise_end
                    continue
        collapsed.append((line, is_critical, 1, 0))
        idx += 1

    # Pass 2: Enforce max_lines while ALWAYS retaining every critical line verbatim.
    critical_indices = [i for i, (_, crit, _, _) in enumerate(collapsed) if crit]
    if len(collapsed) <= max_lines:
        selected = [line for line, _, _, _ in collapsed]
        omitted_total = sum(omitted_in for _, _, _, omitted_in in collapsed)
    else:
        kept_idx: set[int] = set(critical_indices)
        budget = max(0, max_lines - len(kept_idx) - 1)
        head_budget = budget // 2
        tail_budget = budget - head_budget
        for i in range(len(collapsed)):
            if head_budget <= 0:
                break
            if i not in kept_idx:
                kept_idx.add(i)
                head_budget -= 1
        for i in range(len(collapsed) - 1, -1, -1):
            if tail_budget <= 0:
                break
            if i not in kept_idx:
                kept_idx.add(i)
                tail_budget -= 1

        selected = []
        omitted_total = 0
        sorted_kept = sorted(kept_idx)
        if not sorted_kept:
            gap = sum(raw_span for _, _, raw_span, _ in collapsed)
            if gap > 0:
                omitted_total += gap
                selected.append(f"[... {gap} non-critical lines condensed; original output preserved by caller ...]")
        else:
            first_kept = sorted_kept[0]
            if first_kept > 0:
                lead_gap = sum(collapsed[j][2] for j in range(0, first_kept))
                omitted_total += lead_gap
                selected.append(f"[... {lead_gap} non-critical lines condensed; original output preserved by caller ...]")
            last_kept = -1
            for i in sorted_kept:
                if last_kept != -1 and i > last_kept + 1:
                    mid_gap = sum(collapsed[j][2] for j in range(last_kept + 1, i))
                    omitted_total += mid_gap
                    selected.append(f"[... {mid_gap} non-critical lines condensed; original output preserved by caller ...]")
                selected.append(collapsed[i][0])
                omitted_total += collapsed[i][3]
                last_kept = i
            if last_kept < len(collapsed) - 1:
                tail_gap = sum(collapsed[j][2] for j in range(last_kept + 1, len(collapsed)))
                omitted_total += tail_gap
                selected.append(f"[... {tail_gap} non-critical lines condensed; original output preserved by caller ...]")

    condensed_text = "\n".join(selected) + ("\n" if selected else "")
    condensed_bytes = len(condensed_text.encode("utf-8"))
    if condensed_bytes >= working_bytes:
        condensed_text = working
        condensed_bytes = working_bytes
        condensed_lines = original_lines
        omitted_total = 0
    else:
        condensed_lines = len(selected)

    return {
        "mode": "local-reversible",
        "original_lines": original_lines,
        "condensed_lines": condensed_lines,
        "original_bytes": original_bytes,
        "condensed_bytes": condensed_bytes,
        "preserved_critical_lines": len(critical_indices),
        "omitted_non_critical_lines": omitted_total,
        "redacted_matches": redacted_count,
        "condensed": condensed_text,
        "reversible_note": "Original output was not modified or transmitted externally; keep full raw logs when debugging.",
    }


def _split_metric_findings(items: set[str]) -> tuple[dict[str, tuple[int, str]], set[str]]:
    metrics: dict[str, tuple[int, str]] = {}
    plain: set[str] = set()
    for item in items:
        m = _METRIC_FINDING_RE.match(item)
        if m:
            prefix, count_s = m.group(1), m.group(2)
            count = int(count_s)
            prev = metrics.get(prefix)
            if prev is None or count > prev[0]:
                metrics[prefix] = (count, item)
        else:
            plain.add(item)
    return metrics, plain


def compare_passes(
    previous: dict,
    current: dict,
    *,
    workflow_findings: dict | None = None,
) -> dict:
    """Compare two pass finding snapshots into resolved, unchanged, new, and regressed buckets."""
    prev_open_raw = set(previous.get("open_findings") or [])
    prev_resolved_raw = set(previous.get("resolved_findings") or [])
    curr_open_raw = set(current.get("open_findings") or [])
    wf_findings = workflow_findings if isinstance(workflow_findings, dict) else {}

    prev_open_metrics, prev_open = _split_metric_findings(prev_open_raw)
    prev_res_metrics, prev_resolved = _split_metric_findings(prev_resolved_raw)
    curr_open_metrics, curr_open = _split_metric_findings(curr_open_raw)

    resolved: set[str] = set()
    unchanged: set[str] = set()
    regressed: set[str] = set()
    new_findings: set[str] = set()
    unverified_custom: set[str] = set()

    # 1. Numeric metric observations (e.g. stale-map-paths:N).
    all_metric_keys = set(prev_open_metrics) | set(prev_res_metrics) | set(curr_open_metrics)
    for key in all_metric_keys:
        p_open = prev_open_metrics.get(key)
        p_res = prev_res_metrics.get(key)
        c_open = curr_open_metrics.get(key)
        n_curr = c_open[0] if c_open is not None else 0
        if p_open is not None:
            n_prev, prev_label = p_open
            if n_curr == 0:
                resolved.add(prev_label)
            elif n_curr > n_prev:
                regressed.add(c_open[1])
            else:
                unchanged.add(c_open[1])
        elif p_res is not None:
            if n_curr > 0:
                regressed.add(c_open[1])
        elif c_open is not None and n_curr > 0:
            new_findings.add(c_open[1])

    # 2. Plain findings (distinguishing auto-detected inventory observations from custom finding IDs).
    for fid in prev_open:
        if fid in curr_open:
            unchanged.add(fid)
        elif fid in AUTO_INVENTORY_OBSERVATIONS:
            resolved.add(fid)
        else:
            wf_item = wf_findings.get(fid)
            if isinstance(wf_item, dict) and wf_item.get("status") == "verified":
                resolved.add(fid)
            else:
                unchanged.add(fid)
                unverified_custom.add(fid)

    for fid in prev_resolved - prev_open:
        if fid in curr_open:
            regressed.add(fid)
        elif fid not in AUTO_INVENTORY_OBSERVATIONS:
            wf_item = wf_findings.get(fid)
            if isinstance(wf_item, dict) and wf_item.get("status") == "open":
                regressed.add(fid)

    for fid in curr_open - prev_open - prev_resolved:
        new_findings.add(fid)

    return {
        "previous_pass_id": previous.get("pass_id"),
        "previous_revision": previous.get("baseline_revision"),
        "current_revision": current.get("baseline_revision"),
        "resolved": sorted(resolved),
        "unchanged": sorted(unchanged),
        "new": sorted(new_findings),
        "regressed": sorted(regressed),
        "unverified_custom_findings": sorted(unverified_custom),
    }


def starcode_pass_inventory(
    project: Path,
    scope: Path,
    *,
    mode: str = "quick",
    bundle: Path,
    previous_pass_id: str | None = None,
) -> dict:
    """Run a strictly read-only /starcode-pass inventory and assessment summary."""
    if mode not in PASS_MODES:
        raise ValueError(f"Unsupported /starcode-pass mode {mode!r}; choose from {', '.join(PASS_MODES)}.")

    project = Path(project).resolve()
    scope = Path(scope).resolve()
    bundle = Path(bundle).resolve()

    digest_info = context_digest(project, scope, bundle)
    maps_info = map_index(project, scope, verify_paths=True)
    wf_state = _read_workflow_state_readonly(project)

    total_files = 0
    inspected_files = 0
    skipped_dirs: set[str] = set()
    symlink_skipped = 0
    languages: dict[str, int] = {}
    manifests: list[str] = []
    has_tests = False
    has_ci = False
    sample_paths: list[str] = []

    for current, dirs, files in os.walk(scope):
        cur_path = Path(current)
        kept_dirs: list[str] = []
        for d in sorted(dirs):
            full = cur_path / d
            if full.is_symlink():
                symlink_skipped += 1
                continue
            if d in SKIP_DIRS:
                skipped_dirs.add(d)
                continue
            if d == ".github":
                has_ci = True
            if d.lower() in {"test", "tests", "__tests__", "spec"}:
                has_tests = True
            kept_dirs.append(d)
        dirs[:] = kept_dirs

        for filename in sorted(files):
            if filename == ".git":
                continue
            full = cur_path / filename
            if full.is_symlink():
                symlink_skipped += 1
                continue
            rel = full.relative_to(scope).as_posix()
            total_files += 1
            if mode != "quick" or inspected_files < QUICK_FILE_CAP:
                inspected_files += 1
                if len(sample_paths) < 25:
                    sample_paths.append(rel)
                if filename in MANIFEST_FILES:
                    manifests.append(rel)
                if filename.startswith("test_") or filename.endswith(("_test.py", ".test.js", ".test.ts", ".spec.ts")):
                    has_tests = True
                lang = LANGUAGE_BY_SUFFIX.get(full.suffix.lower())
                if lang:
                    languages[lang] = languages.get(lang, 0) + 1

    # Derive grounded open observations strictly from inspected local facts.
    observations: list[str] = []
    recommended_skills: list[str] = []
    if digest_info["active_privacy_incident"]:
        observations.append("privacy-incident-active")
        recommended_skills.append("code-privacy")
    if digest_info["maps"]["enabled"]:
        if not digest_info["maps"]["api_map"].get("exists"):
            observations.append("missing-api-map")
            recommended_skills.append("code-structure")
        if not digest_info["maps"]["code_map"].get("exists"):
            observations.append("missing-code-map")
            recommended_skills.append("code-structure")
        if maps_info.get("stale_paths"):
            observations.append(f"stale-map-paths:{len(maps_info['stale_paths'])}")
            recommended_skills.append("code-structure")
    if not has_tests:
        observations.append("no-test-suite-detected")
        recommended_skills.append("code-tester")
    if not recommended_skills:
        recommended_skills = ["code-structure", "clean-code", "code-tester"]
    else:
        recommended_skills = list(dict.fromkeys(recommended_skills))

    coverage_limits = [
        "Initial /starcode-pass inventory is strictly read-only and executes no project tests or build commands.",
        "Binary files and excluded dependency/build folders are not parsed.",
    ]
    if mode == "quick" and total_files > inspected_files:
        coverage_limits.append(
            f"Quick mode sampled {inspected_files} of {total_files} files; use --mode comprehensive for full file inventory."
        )
    if symlink_skipped:
        coverage_limits.append(f"Skipped {symlink_skipped} symlinked entries to preserve scope boundaries.")

    comparison = None
    if mode == "followup":
        passes = (wf_state or {}).get("passes") or []
        prev = None
        if previous_pass_id:
            prev = next((p for p in passes if p.get("pass_id") == previous_pass_id), None)
            if prev is None:
                raise ValueError(f"Previous pass {previous_pass_id!r} was not found in .star-code/workflow.sqlite3.")
        elif passes:
            prev = passes[-1]
        if prev is None:
            coverage_limits.append("No previous pass record exists in .star-code/workflow.sqlite3 to compare against.")
        else:
            comparison = compare_passes(
                prev,
                {
                    "baseline_revision": digest_info["revision"],
                    "open_findings": observations,
                },
                workflow_findings=(wf_state or {}).get("findings") if isinstance(wf_state, dict) else None,
            )
            if comparison["unverified_custom_findings"]:
                coverage_limits.append(
                    "Custom non-inventory findings remain in 'unchanged' until marked status='verified' in .star-code/workflow.sqlite3."
                )

    return {
        "command": "starcode-pass",
        "mode": mode,
        "read_only": True,
        "writes_performed": 0,
        "baseline_revision": digest_info["revision"],
        "scope": digest_info["scope"],
        "policy_digest": digest_info["policy_digest"],
        "active_privacy_incident": digest_info["active_privacy_incident"],
        "foundations": digest_info["foundations"],
        "inventory": {
            "total_files": total_files,
            "inspected_files": inspected_files,
            "skipped_dirs": sorted(skipped_dirs),
            "symlink_skipped": symlink_skipped,
            "languages": dict(sorted(languages.items(), key=lambda kv: (-kv[1], kv[0]))),
            "manifests": sorted(manifests),
            "has_tests": has_tests,
            "has_ci": has_ci,
            "maps_enabled": digest_info["maps"]["enabled"],
            "stale_map_paths": maps_info.get("stale_paths", []),
            "sample_paths": sample_paths,
        },
        "observations": observations,
        "recommended_specialists": recommended_skills,
        "comparison": comparison,
        "coverage_limits": coverage_limits,
        "roadmap_offer": (
            "Optional staged improvement roadmap available on request. "
            "No edits, installs, commits, pushes, or publications occur without explicit owner approval."
        ),
        "next_step": (
            "Resolve the active Code Privacy incident before starting implementation work."
            if digest_info["active_privacy_incident"]
            else "Review the findings and coverage limits, then ask for an optional staged roadmap or targeted specialist checks."
        ),
    }
