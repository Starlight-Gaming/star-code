"""Revision-bound evidence and review records for the project coordinator."""

import json
from copy import deepcopy
from pathlib import Path

if __package__:
    from .authority import _overlap as overlaps, _path as validate_path
else:
    from authority import _overlap as overlaps, _path as validate_path


with Path(__file__).with_name("evidence.schema.json").open(encoding="utf-8") as stream:
    _schema = json.load(stream)
    DEFINITIONS = _schema["$defs"]
    FORMATS = {s["properties"]["kind"]["const"]: s for s in _schema["oneOf"]}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_field(name, value, rule):
    if "$ref" in rule:
        rule = DEFINITIONS[rule["$ref"].rsplit("/", 1)[-1]]
    if "const" in rule:
        require(value == rule["const"], f"Unexpected {name}.")
        return
    kind = rule["type"]
    if kind == "array":
        require(isinstance(value, list), f"{name} must be a list.")
        for item in value:
            validate_field(name, item, rule["items"])
        require(len(value) >= rule.get("minItems", 0), f"{name} needs more entries.")
        require(len(set(value)) == len(value), f"{name} contains a duplicate.")
    elif kind == "string":
        require(isinstance(value, str) and value.strip(), f"{name} needs text.")
        if "enum" in rule:
            require(value in rule["enum"], f"Unsupported {name}.")
    elif kind == "integer":
        require(type(value) is int, f"{name} must be an integer.")
    elif kind == "boolean":
        require(type(value) is bool, f"{name} must be true or false.")


def validate(event):
    require(isinstance(event, dict), "An evidence event must be an object.")
    kind = event.get("kind")
    require(isinstance(kind, str) and kind in FORMATS, "Unknown evidence event kind.")
    form = FORMATS[kind]
    missing = set(form["required"]) - event.keys()
    extra = event.keys() - form["properties"].keys()
    require(not missing, "Missing evidence fields: " + ", ".join(sorted(missing)))
    require(not extra, "Unknown evidence fields: " + ", ".join(sorted(extra)))
    for name, value in event.items():
        validate_field(name, value, form["properties"][name])
    for field in ("paths", "changed_paths"):
        for path in event.get(field, []):
            validate_path(path)
    if "artifact" in event:
        validate_path(event["artifact"])


def relevant_checks(state, criterion):
    return [row for row in state["coverage"] if row["criterion"] == criterion
            and row["valid_through"] == state["revision"]]


def passing_check(state, criterion):
    method = state["requirements"][criterion]["method"]
    rows = relevant_checks(state, criterion)
    direct = [r for r in rows if r["source"] == method]
    if not direct or direct[-1]["outcome"] != "passed":
        return None
    answered = {key for row in direct if row["outcome"] == "passed"
                for key in row.get("resolves", [])}
    outstanding = [r for r in rows if r["source"] != method and r["outcome"] == "failed"
                   and r["id"] not in answered]
    return None if outstanding else direct[-1]


def criterion(state, event):
    key = event["id"]
    require(key not in state["requirements"], f"Criterion {key} already exists.")
    state["requirements"][key] = event


def check(state, event):
    key = event["criterion"]
    require(key in state["requirements"], "Unknown acceptance criterion.")
    require(all(row["id"] != event["id"] for row in state["coverage"]), "Check ID already used.")
    if "exit_code" in event:
        require(event["source"] == "executed", "Exit codes belong to executed checks.")
        require(event["outcome"] not in ("skipped", "blocked"), "An unrun check has no exit code.")
        require(event["outcome"] != "passed" or event["exit_code"] == 0,
                "A nonzero exit code cannot pass.")
    if "resolves" in event:
        require(event["source"] == state["requirements"][key]["method"]
                and event["outcome"] == "passed",
                "Resolve conflicting evidence with a passing check of the required kind.")
        conflicts = {row["id"] for row in relevant_checks(state, key)
                     if row["source"] != event["source"] and row["outcome"] == "failed"}
        require(set(event["resolves"]) <= conflicts, "A cited conflict does not match this criterion.")
    observed = event["outcome"] not in {"blocked", "skipped"}
    state["coverage"].append(dict(event, execution_observed=observed and event["source"] == "executed",
                                  valid_through=state["revision"]))
    if passing_check(state, key) is None:
        for entry in state["findings"].values():
            if entry["criterion"] == key and entry["status"] == "verified":
                reopen(state, entry, state["revision"], "New evidence requires verification.")


def finding(state, event):
    cause = event["cause"]
    require(event["criterion"] in state["requirements"], "Unknown finding criterion.")
    for entry in state["findings"].values():
        require(all(row["report"] != event["report"] for row in entry["reports"]),
                "Report ID already used.")
    entry = state["findings"].get(cause)
    if entry is None:
        entry = {"owner": event["owner"], "status": "open", "criterion": event["criterion"],
                 "reports": [], "history": []}
        state["findings"][cause] = entry
    require(entry["owner"] == event["owner"], "Preserve the existing finding owner.")
    require(entry["criterion"] == event["criterion"], "Preserve the closure criterion.")
    entry["reports"].append(event)
    if entry["status"] in ("rejected", "verified", "fixed-pending-verification", "deferred"):
        entry["status"] = "open"
        entry["history"].append({"revision": event["revision"], "status": "open",
                                 "reason": "A new observation requires review.", "report": event["report"]})


def disposition(state, event):
    entry = state["findings"].get(event["cause"])
    require(entry is not None, "Unknown finding.")
    status = event["status"]
    if status == "verified":
        require(entry["status"] == "fixed-pending-verification",
                "Record the fix as pending before verifying it.")
        proof = passing_check(state, entry["criterion"])
        require(proof is not None and proof["id"] == event.get("check")
                and proof["revision"] == state["revision"],
                "Closure requires the current successful matching check on this revision.")
        require(proof in state["coverage"][entry["pending_after"]:], "Check must follow the fix.")
        reviewer = event["reviewer"].strip().casefold()
        implementers = {state["source_owner"].strip().casefold(), entry["fix_owner"].strip().casefold()}
        require(proof["observer"].strip().casefold() == reviewer and reviewer not in implementers,
                "The independent verifier must have observed the check.")
    else:
        require("check" not in event, "Only a verified closure cites a check.")
    if status == "fixed-pending-verification":
        entry["pending_after"] = len(state["coverage"])
        entry["fix_owner"] = event["reviewer"]
        entry["fix_revision"] = state["revision"]
    entry["status"] = status
    entry["history"].append(event)


def reopen(state, entry, source, reason):
    entry["status"] = "fixed-pending-verification"
    entry["pending_after"] = len(state["coverage"])
    entry["history"].append({"revision": source, "status": entry["status"], "reason": reason})


def revision(state, event):
    current, new = state["revision"], event["next_revision"]
    revisions = state.setdefault("revisions", [current])
    require(new not in revisions, "Each source snapshot needs a distinct identity.")
    unchanged = set()
    if event.get("complete_changes") and event["changed_paths"]:
        for key, definition in state["requirements"].items():
            paths = definition["paths"]
            if paths and not any(overlaps(p, c) for p in paths for c in event["changed_paths"]):
                unchanged.add(key)
    for row in state["coverage"]:
        if row["valid_through"] == current and row["criterion"] in unchanged:
            row["valid_through"] = new
    for entry in state["findings"].values():
        observed_paths = {p for report in entry["reports"] for p in report["paths"]}
        affected = any(overlaps(p, c) for p in observed_paths for c in event["changed_paths"])
        if entry["status"] == "verified" and (entry["criterion"] not in unchanged or affected):
            reopen(state, entry, new, "The change requires current evidence.")
    revisions.append(new)
    state["revision"] = new
    state["source_owner"] = event["source_owner"]


def signoff(state, event):
    require(state["requirements"] and set(event["reviewed"]) == state["requirements"].keys(),
            "Review every recorded acceptance criterion.")
    implementers = {state["source_owner"].strip().casefold()}
    implementers.update(f["fix_owner"].strip().casefold() for f in state["findings"].values()
                        if f.get("fix_revision") == state["revision"])
    require(event["reviewer"].strip().casefold() not in implementers,
            "Independent sign-off requires a different reviewer.")
    require(all(f["status"] in ("verified", "rejected", "deferred") for f in state["findings"].values()),
            "Open findings still require a decision.")
    deferred = {}
    for cause, entry in sorted(state["findings"].items()):
        if entry["status"] == "deferred":
            latest = next((row for row in reversed(entry["history"]) if row.get("status") == "deferred"), {})
            deferred[cause] = {
                "owner": entry["owner"],
                "criterion": entry["criterion"],
                "reason": latest.get("reason", ""),
                "reviewer": latest.get("reviewer", ""),
                "revision": latest.get("revision", ""),
            }
    support = {}
    for key in event["reviewed"]:
        row = passing_check(state, key)
        require(row is not None, f"Criterion {key} still needs qualifying evidence.")
        support[key] = {"check": row["id"], "observed_revision": row["revision"]}
    require(any(v["observed_revision"] == state["revision"] for v in support.values()),
            "Sign-off needs at least one check of the final candidate.")
    if event.get("require_recheck"):
        has_recheck = any(
            row["revision"] == state["revision"]
            and row["source"] == "executed"
            and row["outcome"] == "passed"
            and ("recheck" in row["id"].casefold() or "recheck" in row["criterion"].casefold()
                 or "recheck" in row["procedure"].casefold())
            for row in state["coverage"]
        )
        require(has_recheck, "Sign-off with require_recheck needs a passing executed recheck on the current revision.")
    verdict = dict(event, support=support)
    if deferred:
        verdict["deferred_findings"] = deferred
    state["signoff"] = verdict


OPERATIONS = {"criterion": criterion, "check": check, "finding": finding,
              "disposition": disposition, "revision": revision, "signoff": signoff}


def apply(state, event):
    """Apply one observation inside the caller's transaction. Invalid input raises ValueError."""
    validate(event)
    require(event["revision"] == state["revision"], "The event describes a stale revision.")
    kind = event["kind"]
    OPERATIONS[kind](state, deepcopy(event))
    if kind != "signoff":
        state["signoff"] = None
    return {"kind": kind, "revision": state["revision"]}
