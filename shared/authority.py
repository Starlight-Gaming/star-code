"""Advisory scope, privacy handshake, and incident-pause decisions over project-local coordinator records."""

from datetime import datetime, timezone
import re
from unicodedata import normalize

try:
    from . import privacy as _privacy
except ImportError:
    import privacy as _privacy

ROUTINE = frozenset({"read", "write", "test", "cleanup", "compress"})
SENSITIVE = frozenset({"install", "remove", "delete", "commit", "push", "publish", "merge",
                       "rewrite-history", "external-write", "device", "system-change"})
ACTIONS = ROUTINE | SENSITIVE
MUTATING = ACTIONS - {"read"}
EVENTS = frozenset({
    "grant", "pause", "resume", "revoke", "task", "finish",
    "privacy-init", "privacy-incident", "privacy-resolve",
    "privacy-disclosure", "privacy-disclosure-revoke",
    "map-config", "pass-record",
})
_DEVICE_NAMES = {"con", "prn", "aux", "nul", "conin$", "conout$"} | {
    f"{prefix}{number}" for prefix in ("com", "lpt") for number in "123456789¹²³"
}
_EXPOSURE_KINDS = frozenset({"current", "historical", "both"})
_REDACTED_TAG_RE = re.compile(r"^\[REDACTED:[a-z0-9_]+:[a-f0-9]{8}\]$")


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} requires a nonempty string.")
    return value


def _safe_journal_text(value, field, private_terms=()):
    text = _text(value, field)
    if _privacy.contains_raw_sensitive(text, private_terms=private_terms):
        raise ValueError(
            f"{field} appears to contain raw personal data, credentials, private URLs, local paths or configured private terms. "
            "Store only redacted summaries in the workflow journal."
        )
    return text


def _strings(data, field, required=False):
    values = data.get(field, [])
    if not isinstance(values, list) or (required and not values):
        raise ValueError(f"{field} requires a list{' with at least one entry' if required else ''}.")
    for value in values:
        _text(value, field)
    if len(set(values)) != len(values):
        raise ValueError(f"{field} contains a duplicate.")
    return list(values)


def _boolean(data, field):
    value = data.get(field, False)
    if not isinstance(value, bool):
        raise ValueError(f"{field} requires true or false.")
    return value


def _paths(data, field, required=False):
    return [_path(value) for value in _strings(data, field, required)]


def _path(value):
    value = _text(value, "path")
    if value == ".":
        return value
    for part in value.split("/"):
        if (not part or part in {".", ".."} or part.endswith((".", " "))
                or any(ord(c) < 32 or c in '\\:*?"<>|' for c in part)
                or part.partition(".")[0].casefold() in _DEVICE_NAMES):
            raise ValueError("Use a canonical, project-relative path.")
    return value


def _within(path, root):
    return root == "." or path == root or path.startswith(root + "/")


def _overlap(a, b):
    # Use conservative identity for exclusions and ownership across filesystems.
    a, b = (normalize("NFC", p).casefold() for p in (a, b))
    return _within(a, b) or _within(b, a)


def _utc(value):
    value = _text(value, "until")
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|\+00:00)", value):
        raise ValueError("until requires an ISO 8601 UTC date and time.")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError as exc:
        raise ValueError("until requires an ISO 8601 UTC date and time.") from exc
    if parsed.tzinfo is None or parsed.utcoffset().total_seconds() != 0:
        raise ValueError("until requires a UTC offset.")
    return parsed


def _documented_decision(event):
    if event.get("source") != "owner":
        raise ValueError("Record the decision from the owner conversation.")
    return _text(event.get("decision"), "decision")


def _current_generation(value, expected):
    if type(value) is not int or value != expected:
        raise ValueError("Refresh the current approval receipt.")


def _only(data, fields):
    if not isinstance(data, dict):
        raise ValueError("Supply a JSON object.")
    if set(data).difference(fields.split()):
        raise ValueError("The record contains an unrecognized field.")


def ensure_state_defaults(state):
    """Populate v0.3 privacy and default-on map fields cleanly on older v1 workflow records."""
    if "privacy" not in state or not isinstance(state["privacy"], dict):
        state["privacy"] = {
            "policy_digest": _privacy.policy_digest(),
            "workers": {},
            "incident": None,
            "incidents": [],
            "disclosures": [],
        }
    else:
        priv = state["privacy"]
        priv.setdefault("policy_digest", _privacy.policy_digest())
        priv.setdefault("workers", {})
        priv.setdefault("incident", None)
        if "incidents" not in priv or not isinstance(priv["incidents"], list):
            priv["incidents"] = [priv["incident"]] if isinstance(priv["incident"], dict) else []
        priv.setdefault("disclosures", [])
    if "maps" not in state or not isinstance(state["maps"], dict):
        state["maps"] = {"enabled": True, "writer": None}
    else:
        state["maps"].setdefault("enabled", True)
        state["maps"].setdefault("writer", None)
    if not isinstance(state.get("passes"), list):
        state["passes"] = []
    return state


def _active_incidents(state):
    ensure_state_defaults(state)
    return [inc for inc in state["privacy"]["incidents"] if isinstance(inc, dict) and inc.get("status") == "active"]


def _active_incident(state):
    active = _active_incidents(state)
    return active[0] if active else None


def _sync_primary_incident(state):
    active = _active_incidents(state)
    if active:
        state["privacy"]["incident"] = active[0]
    elif state["privacy"]["incidents"]:
        state["privacy"]["incident"] = state["privacy"]["incidents"][-1]
    else:
        state["privacy"]["incident"] = None


def _require_privacy_ack(state, owner):
    ensure_state_defaults(state)
    digest = state["privacy"].get("policy_digest")
    if not digest:
        raise ValueError("Initialize Code Privacy policy before assigning or admitting workers.")
    record = state["privacy"]["workers"].get(owner)
    if not isinstance(record, dict) or record.get("policy_digest") != digest:
        raise ValueError(
            f"Worker {owner!r} lacks a verified Code Privacy initialization for the active policy digest. "
            "Acknowledge Code Privacy via privacy-init before receiving project data or work."
        )


def _write_roots(approval, task_id, task):
    if task["status"] not in {"active", "paused"}:
        return set()
    rules = approval.get("rules") or [approval]
    paths = set()
    for rule in rules:
        if task_id not in rule["tasks"] or not MUTATING.intersection(task["actions"], rule["actions"]):
            continue
        for assigned in task["roots"]:
            for granted in rule["roots"]:
                if _within(assigned, granted):
                    paths.add(assigned)
                elif _within(granted, assigned):
                    paths.add(granted)
    return paths


def _check_owners(approval, assignments):
    reserved = []
    for key in approval["tasks"]:
        if key not in assignments:
            continue
        task = assignments[key]
        for path in _write_roots(approval, key, task):
            if any(owner != task["owner"] and _overlap(path, other) for owner, other in reserved):
                raise ValueError("Another owner already holds an overlapping write area.")
            reserved.append((task["owner"], path))


def _rules(event, tasks, roots, actions):
    if "rules" not in event:
        return []
    rules = event["rules"]
    if not isinstance(rules, list) or not rules:
        raise ValueError("Supply at least one scoped rule when rules are present.")
    result = []
    for rule in rules:
        _only(rule, "tasks roots actions")
        scoped_tasks = _strings(rule, "tasks", True)
        scoped_actions = _strings(rule, "actions", True)
        scoped_roots = _paths(rule, "roots", True)
        if not set(scoped_tasks) <= set(tasks) or not set(scoped_actions) <= set(actions):
            raise ValueError("Scoped rules must fit the named tasks and actions of this grant.")
        if any(not any(_within(path, root) for root in roots) for path in scoped_roots):
            raise ValueError("Scoped rules must fit the granted roots.")
        result.append({"tasks": scoped_tasks, "roots": scoped_roots, "actions": scoped_actions})
    return result


def _rule_covers(approval, task_id, path, action):
    rules = approval.get("rules", [])
    return not rules or any(
        task_id in rule["tasks"] and action in rule["actions"]
        and any(_within(path, root) for root in rule["roots"]) for rule in rules
    )


def _privacy_init(state, event, private_terms=()):
    _only(event, "kind owner policy_digest revision update_policy")
    ensure_state_defaults(state)
    owner = _safe_journal_text(event.get("owner"), "owner", private_terms)
    digest = _text(event.get("policy_digest"), "policy_digest")
    update_policy = _boolean(event, "update_policy")
    priv = state["privacy"]
    current_digest = priv.get("policy_digest")
    policy_changed = False
    if update_policy:
        if digest != current_digest:
            priv["policy_digest"] = digest
            priv["workers"] = {}
            policy_changed = True
            if state["approval"]:
                state["approval"]["generation"] += 1
    else:
        if current_digest and digest != current_digest:
            raise ValueError(
                "Privacy policy digest does not match the active project policy. "
                "Reload Code Privacy or pass update_policy=true to update the project policy."
            )
        priv["policy_digest"] = digest
    rev = _safe_journal_text(event.get("revision") or state["revision"], "revision", private_terms)
    priv["workers"][owner] = {
        "policy_digest": priv["policy_digest"],
        "revision": rev,
        "acknowledged_at": datetime.now(timezone.utc).isoformat(),
    }
    return {
        "owner": owner,
        "policy_digest": priv["policy_digest"],
        "policy_changed": policy_changed,
        "generation": state["approval"]["generation"] if state["approval"] else 0,
    }


def _privacy_incident(state, event, private_terms=()):
    _only(event, "kind category scope exposure summary revision commit ref reporter")
    ensure_state_defaults(state)
    category = _safe_journal_text(event.get("category"), "category", private_terms)
    scope = _safe_journal_text(event.get("scope"), "scope", private_terms)
    exposure = _text(event.get("exposure"), "exposure")
    if exposure not in _EXPOSURE_KINDS:
        raise ValueError("exposure must be current, historical or both.")
    summary = _safe_journal_text(event.get("summary"), "summary", private_terms)
    reporter = _safe_journal_text(event.get("reporter", "coordinator"), "reporter", private_terms)
    rev = _safe_journal_text(event.get("revision") or state["revision"], "revision", private_terms)
    commit = event.get("commit")
    if commit is not None:
        _safe_journal_text(commit, "commit", private_terms)
    ref = event.get("ref")
    if ref is not None:
        _safe_journal_text(ref, "ref", private_terms)

    active = _active_incidents(state)
    duplicate = next(
        (
            inc for inc in active
            if inc["category"] == category and inc["scope"] == scope
            and inc.get("commit") == commit and inc.get("ref") == ref
        ),
        None,
    )
    if duplicate is not None:
        return {
            "incident_id": duplicate["id"],
            "status": "active",
            "project_paused": True,
            "generation": state["approval"]["generation"] if state["approval"] else 0,
            "notify_owner": False,
            "active_count": len(active),
            "summary": duplicate["summary"],
        }

    prev_status = None
    gen = 0
    if state["approval"]:
        approval = state["approval"]
        prev_status = (
            active[0].get("previous_approval_status")
            if active
            else approval["status"]
        )
        if approval["status"] == "active":
            approval["status"] = "paused"
            approval["last_decision"] = "Paused project-wide by confirmed Code Privacy incident."
        approval["generation"] += 1
        gen = approval["generation"]

    incident = {
        "id": f"privacy-incident-{state['sequence'] + 1}",
        "status": "active",
        "category": category,
        "scope": scope,
        "exposure": exposure,
        "summary": summary,
        "revision": rev,
        "commit": commit,
        "ref": ref,
        "reporter": reporter,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "previous_approval_status": prev_status,
        "owner_notified_once": True,
        "resolution": None,
    }
    state["privacy"]["incidents"].append(incident)
    _sync_primary_incident(state)
    return {
        "incident_id": incident["id"],
        "status": "active",
        "project_paused": True,
        "generation": gen,
        "notify_owner": True,
        "active_count": len(_active_incidents(state)),
        "summary": summary,
    }


def _privacy_resolve(state, event, private_terms=()):
    _only(event, "kind source decision remediation verified_check resume incident_id all_incidents")
    ensure_state_defaults(state)
    active = _active_incidents(state)
    if not active:
        raise ValueError("No active Code Privacy incident exists to resolve.")
    decision = _safe_journal_text(_documented_decision(event), "decision", private_terms)
    remediation = _safe_journal_text(event.get("remediation"), "remediation", private_terms)
    verified_check = event.get("verified_check")
    if verified_check is not None:
        _safe_journal_text(verified_check, "verified_check", private_terms)
    resume = _boolean(event, "resume")
    all_incidents = _boolean(event, "all_incidents")
    target_id = event.get("incident_id")
    if target_id is not None:
        target_id = _text(target_id, "incident_id")

    if all_incidents:
        targets = list(active)
    elif target_id is not None:
        targets = [inc for inc in active if inc["id"] == target_id]
        if not targets:
            raise ValueError(f"No active privacy incident matches incident_id {target_id!r}.")
    elif len(active) == 1:
        targets = list(active)
    else:
        ids = ", ".join(inc["id"] for inc in active)
        raise ValueError(
            f"Multiple active privacy incidents exist ({ids}). "
            "Specify incident_id to resolve one, or pass all_incidents=true after verifying all of them."
        )

    resolution = {
        "source": "owner",
        "decision": decision,
        "remediation": remediation,
        "verified_check": verified_check,
        "resumed": False,
        "resolved_at": datetime.now(timezone.utc).isoformat(),
    }
    prev_status = targets[0].get("previous_approval_status")
    for inc in targets:
        inc["status"] = "resolved"
        inc["resolution"] = dict(resolution)

    remaining_active = _active_incidents(state)
    _sync_primary_incident(state)

    gen = 0
    scope_status = "no recorded grant"
    resumed = False
    if state["approval"]:
        approval = state["approval"]
        if resume and not remaining_active and prev_status == "active" and approval["status"] == "paused":
            approval["status"] = "active"
            approval["last_decision"] = decision
            resumed = True
            for inc in targets:
                inc["resolution"]["resumed"] = True
        approval["generation"] += 1
        gen = approval["generation"]
        scope_status = approval["status"]

    return {
        "incident_id": targets[0]["id"],
        "resolved_ids": [inc["id"] for inc in targets],
        "remaining_active": [inc["id"] for inc in remaining_active],
        "status": "resolved" if not remaining_active else "partially-resolved",
        "resumed": resumed,
        "scope_status": "privacy-paused" if remaining_active else scope_status,
        "generation": gen,
    }


def _privacy_disclosure(state, event, private_terms=()):
    _only(event, "kind source decision destination category redacted location note")
    ensure_state_defaults(state)
    decision = _safe_journal_text(_documented_decision(event), "decision", private_terms)
    destination = _safe_journal_text(event.get("destination"), "destination", private_terms)
    category = _safe_journal_text(event.get("category"), "category", private_terms)
    redacted = _text(event.get("redacted"), "redacted")
    if not _REDACTED_TAG_RE.fullmatch(redacted):
        raise ValueError(
            "redacted must be an exact redacted fingerprint tag such as [REDACTED:personal_email:a1b2c3d4] "
            "from `privacy gate` so unrelated items in the same category are never approved."
        )
    location = event.get("location")
    if location is not None:
        location = _safe_journal_text(location, "location", private_terms)
    note = event.get("note")
    if note is not None:
        _safe_journal_text(note, "note", private_terms)
    record = {
        "source": "owner",
        "decision": decision,
        "destination": destination,
        "category": category,
        "redacted": redacted,
        "location": location,
        "note": note,
        "status": "active",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    state["privacy"]["disclosures"].append(record)
    return {
        "destination": destination,
        "category": category,
        "redacted": redacted,
        "location": location,
        "status": "active",
    }


def _privacy_disclosure_revoke(state, event, private_terms=()):
    _only(event, "kind source decision destination redacted")
    ensure_state_defaults(state)
    decision = _safe_journal_text(_documented_decision(event), "decision", private_terms)
    destination = _safe_journal_text(event.get("destination"), "destination", private_terms)
    redacted = _text(event.get("redacted"), "redacted")
    revoked = 0
    for entry in state["privacy"]["disclosures"]:
        if (
            entry.get("status") == "active"
            and entry.get("destination") == destination
            and entry.get("redacted") == redacted
        ):
            entry["status"] = "revoked"
            entry["revoked_decision"] = decision
            entry["revoked_at"] = datetime.now(timezone.utc).isoformat()
            revoked += 1
    if not revoked:
        raise ValueError("No active privacy disclosure matches that destination and redacted fingerprint.")
    return {"destination": destination, "redacted": redacted, "revoked": revoked, "status": "revoked"}


def _map_config(state, event, private_terms=()):
    _only(event, "kind enabled writer source decision")
    ensure_state_defaults(state)
    if "enabled" in event:
        enabled = _boolean(event, "enabled")
        decision = _safe_journal_text(_documented_decision(event), "decision", private_terms)
        state["maps"]["enabled"] = enabled
        state["maps"]["last_decision"] = decision
    if "writer" in event:
        writer = event["writer"]
        if writer is not None:
            writer = _safe_journal_text(writer, "writer", private_terms)
        state["maps"]["writer"] = writer
    if "enabled" not in event and "writer" not in event:
        raise ValueError("map-config requires enabled and/or writer.")
    return dict(state["maps"])


def _grant(state, event, private_terms=()):
    _only(event, "kind target revision generation tasks roots actions instruction decision source exclude conditions until unattended sensitive rules")
    if _active_incident(state):
        raise ValueError("Cannot issue a new grant while a Code Privacy incident is active.")
    previous = state["approval"]
    _current_generation(event.get("generation", 0), previous["generation"] if previous else 0)
    decision = _safe_journal_text(_documented_decision(event), "decision", private_terms)
    if event.get("target") != state["target"] or event.get("revision") != state["revision"]:
        raise ValueError("The decision refers to another target or revision.")
    actions = _strings(event, "actions", True)
    sensitive = _strings(event, "sensitive")
    if not set(actions) <= ACTIONS or not set(sensitive) <= set(actions):
        raise ValueError("Select recognized actions and explicitly covered sensitive steps.")
    if not (SENSITIVE & set(actions)) <= set(sensitive):
        raise ValueError("Sensitive actions require explicit supervised coverage.")
    tasks = _strings(event, "tasks", True)
    if any(state["tasks"].get(task, {}).get("status") == "complete" for task in tasks):
        raise ValueError("Completed tasks require new task identifiers for new work.")
    until = event.get("until")
    unattended = _boolean(event, "unattended")
    if unattended and not until:
        raise ValueError("Unattended coverage needs an explicit duration, either a UTC end time or tasks-complete.")
    if until is not None and until != "tasks-complete" and _utc(until) <= datetime.now(timezone.utc):
        raise ValueError("The grant has already expired.")
    roots = _paths(event, "roots", True)
    approval = {
        "schema_version": 1, "run_id": state["run_id"], "target": state["target"],
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "revision": state["revision"], "generation": (previous["generation"] if previous else 0) + 1,
        "instruction": _safe_journal_text(event.get("instruction"), "instruction", private_terms),
        "source": "owner", "decision": decision, "status": "active",
        "tasks": tasks, "actions": actions, "roots": roots,
        "rules": _rules(event, tasks, roots, actions),
        "exclude": _paths(event, "exclude"), "sensitive": sensitive,
        "conditions": [_safe_journal_text(c, "conditions", private_terms) for c in _strings(event, "conditions")],
        "until": until, "unattended": unattended,
    }
    _check_owners(approval, state["tasks"])
    state["approval"] = approval
    return {"generation": approval["generation"], "status": "active"}


def _transition(state, event, private_terms=()):
    _only(event, "kind generation source decision task")
    decision = _safe_journal_text(_documented_decision(event), "decision", private_terms)
    approval = state["approval"]
    action = event["kind"]
    if action == "resume" and _active_incident(state):
        raise ValueError("Resolve the active Code Privacy incident via privacy-resolve before resuming.")
    task_id = event.get("task")
    item = approval
    if task_id is not None:
        if task_id not in approval["tasks"] or task_id not in state["tasks"]:
            raise ValueError("The task is outside the current grant.")
        item = state["tasks"][task_id]
    allowed = {"pause": {"active"}, "resume": {"paused"}, "revoke": {"active", "paused"}}
    if item["status"] not in allowed[action]:
        raise ValueError("That transition is unavailable from the current status.")
    if action == "resume" and approval["status"] in {"revoked", "complete"}:
        raise ValueError("The grant has ended.")
    item["status"] = {"pause": "paused", "resume": "active", "revoke": "revoked"}[action]
    item["last_decision"] = decision
    approval["generation"] += 1
    return {"generation": approval["generation"], "status": item["status"]}


def _assign(state, event):
    _only(event, "kind generation id owner roots actions depends")
    if _active_incident(state):
        raise ValueError("Cannot assign tasks while a Code Privacy incident is active.")
    approval = state["approval"]
    task_id = _text(event.get("id"), "id")
    owner = _text(event.get("owner"), "owner")
    _require_privacy_ack(state, owner)
    if task_id not in approval["tasks"] or task_id in state["tasks"]:
        raise ValueError("Assign an available task explicitly named in the grant.")
    roots, actions = _paths(event, "roots", True), _strings(event, "actions", True)
    if not set(actions) <= set(approval["actions"]):
        raise ValueError("The assignment exceeds the granted actions.")
    if any(not any(_within(root, parent) for parent in approval["roots"]) for root in roots):
        raise ValueError("The assignment exceeds the granted paths.")
    if approval.get("rules"):
        relevant = [rule for rule in approval["rules"] if task_id in rule["tasks"]]
        for action in actions:
            if not any(action in rule["actions"] and any(
                _within(a, b) or _within(b, a) for a in roots for b in rule["roots"]
            ) for rule in relevant):
                raise ValueError("The task has no allowed path for a requested action.")
    depends = _strings(event, "depends")
    if not all(task in state["tasks"] for task in depends):
        raise ValueError("Declare existing prerequisites first.")
    task = {"owner": owner, "roots": roots, "actions": actions, "depends": depends, "status": "active"}
    _check_owners(approval, {**state["tasks"], task_id: task})
    state["tasks"][task_id] = task
    return {"task": task_id, "status": task["status"]}


def _expire(approval):
    until = approval["until"]
    if until is not None and until != "tasks-complete" and _utc(until) <= datetime.now(timezone.utc):
        raise ValueError("The grant has expired.")


def _task_ready(state, task_id, owner):
    if task_id not in state["approval"]["tasks"] or task_id not in state["tasks"]:
        raise ValueError("The named task lacks a current assignment.")
    task = state["tasks"][task_id]
    if task["status"] != "active" or task["owner"] != owner:
        raise ValueError("The assignment is inactive or belongs to another owner.")
    if any(state["tasks"][dep]["status"] != "complete" for dep in task["depends"]):
        raise ValueError("A prerequisite still needs work.")
    return task


def _pass_record(state, event, private_terms=()):
    _only(
        event,
        "kind pass_id mode owner baseline_revision scope coverage open_findings "
        "resolved_findings roadmap_offered verification_status",
    )
    ensure_state_defaults(state)
    if _active_incident(state):
        raise ValueError(
            "Project is paused due to an active Code Privacy incident. "
            "Cannot record a new /starcode-pass entry until owner-directed resolution."
        )
    owner = _safe_journal_text(event.get("owner"), "owner", private_terms)
    _require_privacy_ack(state, owner)
    pass_id = _safe_journal_text(event.get("pass_id"), "pass_id", private_terms)
    if any(p.get("pass_id") == pass_id for p in state["passes"]):
        raise ValueError(f"Pass record {pass_id!r} already exists in this workflow journal.")
    mode = _text(event.get("mode"), "mode")
    if mode not in {"quick", "comprehensive", "followup"}:
        raise ValueError("Pass mode must be quick, comprehensive, or followup.")
    baseline_revision = _safe_journal_text(event.get("baseline_revision"), "baseline_revision", private_terms)
    scope = _path(event.get("scope", "."))
    if scope != ".":
        _safe_journal_text(scope, "scope", private_terms)
    coverage = _safe_journal_text(event.get("coverage"), "coverage", private_terms)
    open_findings = list(dict.fromkeys(
        _safe_journal_text(item, "open_findings", private_terms) for item in _strings(event, "open_findings")
    ))
    resolved_findings = list(dict.fromkeys(
        _safe_journal_text(item, "resolved_findings", private_terms) for item in _strings(event, "resolved_findings")
    ))
    overlap = sorted(set(open_findings) & set(resolved_findings))
    if overlap:
        raise ValueError(
            f"Finding IDs cannot appear in both open_findings and resolved_findings: {', '.join(overlap)}"
        )
    roadmap_offered = _boolean(event, "roadmap_offered")
    verification_status = _safe_journal_text(
        event.get("verification_status", "read-only-assessment"),
        "verification_status",
        private_terms,
    )
    record = {
        "pass_id": pass_id,
        "mode": mode,
        "owner": owner,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "baseline_revision": baseline_revision,
        "scope": scope,
        "coverage": coverage,
        "open_findings": open_findings,
        "resolved_findings": resolved_findings,
        "roadmap_offered": roadmap_offered,
        "verification_status": verification_status,
    }
    state["passes"].append(record)
    return {"pass_id": pass_id, "mode": mode, "recorded_passes": len(state["passes"])}


def apply(state, event, *, private_terms=()):
    """Record an observed decision or assignment. The caller commits atomically."""
    if not isinstance(event, dict):
        raise ValueError("Supply a JSON object.")
    ensure_state_defaults(state)
    kind = _text(event.get("kind"), "kind")
    if kind == "privacy-init":
        return _privacy_init(state, event, private_terms)
    if kind == "privacy-incident":
        return _privacy_incident(state, event, private_terms)
    if kind == "privacy-resolve":
        return _privacy_resolve(state, event, private_terms)
    if kind == "privacy-disclosure":
        return _privacy_disclosure(state, event, private_terms)
    if kind == "privacy-disclosure-revoke":
        return _privacy_disclosure_revoke(state, event, private_terms)
    if kind == "map-config":
        return _map_config(state, event, private_terms)
    if kind == "pass-record":
        return _pass_record(state, event, private_terms)
    if kind == "grant":
        return _grant(state, event, private_terms)
    if kind not in EVENTS:
        raise ValueError("Unknown authority event.")
    approval = state["approval"]
    if not approval:
        raise ValueError("Record the owner's finite grant first.")
    _current_generation(event.get("generation"), approval["generation"])
    if kind in {"pause", "resume", "revoke"}:
        return _transition(state, event, private_terms)
    if _active_incident(state):
        raise ValueError("Project is paused due to an active Code Privacy incident.")
    if approval["status"] != "active":
        raise ValueError("The grant is inactive.")
    _expire(approval)
    if kind == "task":
        return _assign(state, event)
    _only(event, "kind generation revision task owner")
    if event.get("revision") != state["revision"]:
        raise ValueError("Completion must identify the current revision.")
    owner = _text(event.get("owner"), "owner")
    _require_privacy_ack(state, owner)
    task = _task_ready(state, event.get("task"), owner)
    task["status"] = "complete"
    if all(state["tasks"].get(key, {}).get("status") == "complete" for key in approval["tasks"]):
        approval["status"] = "complete"
        approval["generation"] += 1
    return {"generation": approval["generation"], "task": event["task"], "status": "complete"}


def admit(state, request):
    """Evaluate one proposed action against current observations without executing it."""
    try:
        ensure_state_defaults(state)
        _only(
            request,
            "run_id target revision generation instruction task owner action path "
            "controls contained unattended supervised sensitive satisfied incident_assessment",
        )
        if any(request.get(key) != state[key] for key in ("run_id", "target", "revision")):
            raise ValueError("The receipt refers to another run, project or source revision.")
        owner = _text(request.get("owner"), "owner")
        _require_privacy_ack(state, owner)
        path, action = _path(request.get("path")), _text(request.get("action"), "action")
        incident_assessment = _boolean(request, "incident_assessment")
        inc = _active_incident(state)
        if inc:
            if not incident_assessment or action != "read" or _boolean(request, "unattended") or not _boolean(request, "supervised"):
                raise ValueError(
                    f"Project is paused due to active Code Privacy incident {inc['id']}. "
                    "Only supervised read-only incident assessment (supervised=true, action=read) is permitted "
                    "until owner-directed remediation and resume."
                )
            if not _boolean(request, "controls") or not _boolean(request, "contained"):
                raise ValueError("Confirm current host permissions and containment for incident assessment.")
            if _overlap(path, ".star-code/privacy.json"):
                raise ValueError("Incident assessment cannot read .star-code/privacy.json.")
            approval = state["approval"]
            if not approval:
                raise ValueError("There is no active grant.")
            if approval["status"] == "revoked":
                raise ValueError("The grant was revoked. End all affected work.")
            if approval["status"] not in {"active", "paused"}:
                raise ValueError("There is no active grant.")
            _current_generation(request.get("generation"), approval["generation"])
            if request.get("instruction") != approval["instruction"]:
                raise ValueError("Refresh the actual-read instruction receipt.")
            _expire(approval)
            if "read" not in approval["actions"]:
                raise ValueError("The action exceeds the assignment or owner grant.")
            if not any(_within(path, root) for root in approval["roots"]):
                raise ValueError("Incident assessment path exceeds the granted roots.")
            if any(_overlap(path, excluded) for excluded in approval["exclude"]):
                raise ValueError("The requested resource overlaps an excluded path.")
            if not set(approval["conditions"]) <= set(_strings(request, "satisfied")):
                raise ValueError("A recorded approval condition remains unmet.")
            return {"decision": "allowed", "reason": "Supervised read-only incident assessment permitted during active Code Privacy pause."}

        approval = state["approval"]
        if not approval or approval["status"] != "active":
            raise ValueError("There is no active grant.")
        _current_generation(request.get("generation"), approval["generation"])
        if request.get("instruction") != approval["instruction"]:
            raise ValueError("Refresh the actual-read instruction receipt.")
        _expire(approval)
        task = _task_ready(state, request.get("task"), owner)
        if action not in task["actions"] or action not in approval["actions"]:
            raise ValueError("The action exceeds the assignment or owner grant.")
        for roots in (task["roots"], approval["roots"]):
            if not any(_within(path, root) for root in roots):
                raise ValueError("The path exceeds the assignment or owner grant.")
        if not _rule_covers(approval, request["task"], path, action):
            raise ValueError("The action is outside the task's scoped rules for this path.")
        if any(_overlap(path, excluded) for excluded in approval["exclude"]):
            raise ValueError("The requested resource overlaps an excluded path.")
        if not _boolean(request, "controls") or not _boolean(request, "contained"):
            raise ValueError("Confirm current host permissions and containment for every effect.")
        if not set(approval["conditions"]) <= set(_strings(request, "satisfied")):
            raise ValueError("A recorded approval condition remains unmet.")
        unattended = _boolean(request, "unattended")
        if unattended and not approval["unattended"]:
            raise ValueError("Unattended work was not included in this grant.")
        if _boolean(request, "sensitive") or action in SENSITIVE or action in approval["sensitive"]:
            if action not in approval["sensitive"] or unattended or not _boolean(request, "supervised"):
                raise ValueError("Sensitive work needs explicit coverage and current owner supervision.")
    except (TypeError, ValueError) as exc:
        return {"decision": "held", "reason": str(exc)}
    return {"decision": "allowed", "reason": "The named owner has current coverage and verified Code Privacy acknowledgment for this action."}
