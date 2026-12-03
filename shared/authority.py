"""Advisory scope decisions over trusted, project-local coordinator records."""

from datetime import datetime, timezone
import re
from unicodedata import normalize

ROUTINE = frozenset({"read", "write", "test", "cleanup", "compress"})
SENSITIVE = frozenset({"install", "remove", "delete", "commit", "push", "publish", "merge",
                       "rewrite-history", "external-write", "device", "system-change"})
ACTIONS = ROUTINE | SENSITIVE
MUTATING = ACTIONS - {"read"}
EVENTS = frozenset({"grant", "pause", "resume", "revoke", "task", "finish"})
_DEVICE_NAMES = {"con", "prn", "aux", "nul", "conin$", "conout$"} | {
    f"{prefix}{number}" for prefix in ("com", "lpt") for number in "123456789¹²³"
}


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} requires a nonempty string.")
    return value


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


def _grant(state, event):
    _only(event, "kind target revision generation tasks roots actions instruction decision source exclude conditions until unattended sensitive rules")
    previous = state["approval"]
    _current_generation(event.get("generation", 0), previous["generation"] if previous else 0)
    decision = _documented_decision(event)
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
        "instruction": _text(event.get("instruction"), "instruction"),
        "source": "owner", "decision": decision, "status": "active",
        "tasks": tasks, "actions": actions, "roots": roots,
        "rules": _rules(event, tasks, roots, actions),
        "exclude": _paths(event, "exclude"), "sensitive": sensitive,
        "conditions": _strings(event, "conditions"), "until": until, "unattended": unattended,
    }
    _check_owners(approval, state["tasks"])
    state["approval"] = approval
    return {"generation": approval["generation"], "status": "active"}


def _transition(state, event):
    _only(event, "kind generation source decision task")
    decision = _documented_decision(event)
    approval = state["approval"]
    action = event["kind"]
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
    approval = state["approval"]
    task_id = _text(event.get("id"), "id")
    owner = _text(event.get("owner"), "owner")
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


def apply(state, event):
    """Record an observed decision or assignment. The caller commits atomically."""
    if not isinstance(event, dict):
        raise ValueError("Supply a JSON object.")
    kind = _text(event.get("kind"), "kind")
    if kind == "grant":
        return _grant(state, event)
    if kind not in EVENTS:
        raise ValueError("Unknown authority event.")
    approval = state["approval"]
    if not approval:
        raise ValueError("Record the owner's finite grant first.")
    _current_generation(event.get("generation"), approval["generation"])
    if kind in {"pause", "resume", "revoke"}:
        return _transition(state, event)
    if approval["status"] != "active":
        raise ValueError("The grant is inactive.")
    _expire(approval)
    if kind == "task":
        return _assign(state, event)
    _only(event, "kind generation revision task owner")
    if event.get("revision") != state["revision"]:
        raise ValueError("Completion must identify the current revision.")
    task = _task_ready(state, event.get("task"), event.get("owner"))
    task["status"] = "complete"
    if all(state["tasks"].get(key, {}).get("status") == "complete" for key in approval["tasks"]):
        approval["status"] = "complete"
        approval["generation"] += 1
    return {"generation": approval["generation"], "task": event["task"], "status": "complete"}


def admit(state, request):
    """Evaluate one proposed action against current observations without executing it."""
    try:
        _only(request, "run_id target revision generation instruction task owner action path controls contained unattended supervised sensitive satisfied")
        approval = state["approval"]
        if not approval or approval["status"] != "active":
            raise ValueError("There is no active grant.")
        if any(request.get(key) != state[key] for key in ("run_id", "target", "revision")):
            raise ValueError("The receipt refers to another run, project or source revision.")
        _current_generation(request.get("generation"), approval["generation"])
        if request.get("instruction") != approval["instruction"]:
            raise ValueError("Refresh the actual-read instruction receipt.")
        _expire(approval)
        task = _task_ready(state, request.get("task"), request.get("owner"))
        path, action = _path(request.get("path")), _text(request.get("action"), "action")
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
    return {"decision": "allowed", "reason": "The named owner has current coverage for this action."}
