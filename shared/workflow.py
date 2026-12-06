"""Project-local, transactional workflow records. No operation executes project code."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile

if __package__:
    from . import authority, evidence, privacy
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import authority
    import evidence
    import privacy


APPLICATION_ID = 1396918086
FORMAT = 1
with Path(__file__).with_name("commands.json").open(encoding="utf-8") as source:
    REGISTRY = json.load(source)
VERSION = REGISTRY["version"]
FOUNDATIONS = list(REGISTRY.get("foundations", ["code-privacy", "code-bounds", "plain-english"]))
SKILLS = set(REGISTRY["commands"].values()) - {"quality", "status", "starcode-pass"}
READ_COMMANDS = {"admit", "status", "handoff", "handoff-summary", "morning", "passes"}


def _text(payload, key):
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be nonempty text.")
    return value


def _new_state(payload):
    keys = ("run_id", "target", "revision", "source_owner")
    state = {key: _text(payload, key) for key in keys}
    digest = payload.get("policy_digest")
    if digest is not None:
        digest = _text(payload, "policy_digest")
    else:
        digest = privacy.policy_digest()
    state.update(
        schema_version=FORMAT,
        sequence=0,
        approval=None,
        tasks={},
        requirements={},
        coverage=[],
        findings={},
        signoff=None,
        privacy={
            "policy_digest": digest,
            "workers": {},
            "incident": None,
            "incidents": [],
            "disclosures": [],
        },
        maps={
            "enabled": True,
            "writer": None,
        },
    )
    return state


def _state_path(project, creating):
    root = Path(project).absolute()
    if ".." in root.parts or any(node.is_symlink() for node in (root, *root.parents)):
        raise ValueError("Choose the physical project path without parent steps or linked directories.")
    if not root.is_dir():
        raise ValueError("Select an existing project directory.")
    folder = root / ".star-code"
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise ValueError("The workflow directory must be a real project-local directory.")
    path = folder / "workflow.sqlite3"
    for suffix in ("-journal", "-wal", "-shm"):
        candidate = path.with_name(path.name + suffix)
        if candidate.is_symlink() or candidate.exists():
            raise ValueError("The workflow has a sidecar. Wait for any current writer, then inspect it before retrying.")
    if path.is_symlink():
        raise ValueError("The workflow record cannot be linked.")
    if path.exists():
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("The workflow record must use an ordinary, unshared file.")
        if creating:
            raise ValueError("A workflow record already exists. Inspect it with status.")
    elif not creating:
        raise ValueError("No workflow record exists in this project.")
    return path


def _dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _summary(state):
    authority.ensure_state_defaults(state)
    return {key: state[key] for key in (
        "schema_version", "run_id", "target", "revision", "source_owner", "sequence",
        "approval", "tasks", "requirements", "coverage", "findings", "signoff",
        "privacy", "maps",
    )}


def _handoff(state, payload):
    skill = _text(payload, "skill")
    if skill not in SKILLS:
        raise ValueError("Select one of the eleven packaged skills.")
    next_owner = _text(payload, "next_owner")
    return {**_summary(state), "skill": skill, "skill_version": VERSION,
            "maturity": "beta", "next_owner": next_owner,
            "foundations": list(FOUNDATIONS)}


def _handoff_summary(state, payload):
    """Return a compact, scoped, sanitized context slice for one assigned task/worker."""
    authority.ensure_state_defaults(state)
    task_id = _text(payload, "task")
    task = state["tasks"].get(task_id)
    if not isinstance(task, dict):
        raise ValueError(f"Task {task_id!r} has no recorded assignment.")
    owner = task.get("owner")
    policy_digest = state["privacy"].get("policy_digest")
    worker_ack = state["privacy"]["workers"].get(owner)
    privacy_ready = isinstance(worker_ack, dict) and worker_ack.get("policy_digest") == policy_digest
    active_incidents = authority._active_incidents(state)
    open_causes = sorted(
        cause for cause, item in state["findings"].items()
        if isinstance(item, dict) and item.get("status") not in {"verified", "rejected"}
    )
    approval = state["approval"] or {}
    if not state["approval"]:
        grant_status = "no-grant"
    else:
        grant_status = approval.get("status", "unknown")
        if grant_status == "active":
            try:
                authority._expire(approval)
            except ValueError:
                grant_status = "expired"
    task_status = task.get("status")
    if active_incidents:
        effective_status = "privacy-paused"
    elif grant_status == "revoked":
        effective_status = "grant-revoked"
    elif grant_status == "paused":
        effective_status = "grant-paused"
    elif grant_status == "expired":
        effective_status = "grant-expired"
    elif grant_status == "no-grant" or task_id not in (approval.get("tasks") or []):
        effective_status = "grant-missing"
    else:
        effective_status = task_status
    return {
        "mode": "read-only",
        "task": task_id,
        "owner": owner,
        "revision": state["revision"],
        "roots": list(task.get("roots") or []),
        "exclude": list(approval.get("exclude") or []),
        "actions": list(task.get("actions") or []),
        "sensitive": list(approval.get("sensitive") or []),
        "depends": list(task.get("depends") or []),
        "status": effective_status,
        "task_status": task_status,
        "grant_status": grant_status,
        "privacy_policy_digest": policy_digest,
        "worker_privacy_initialized": privacy_ready,
        "active_privacy_incident": bool(active_incidents),
        "maps_enabled": state["maps"]["enabled"],
        "open_finding_causes": open_causes,
        "conditions": list(approval.get("conditions") or []),
        "unattended": bool(approval.get("unattended")),
    }


def _passes(state):
    authority.ensure_state_defaults(state)
    return {
        "mode": "read-only",
        "revision": state["revision"],
        "passes": list(state.get("passes") or []),
    }


def _morning(state):
    authority.ensure_state_defaults(state)
    approval = state["approval"] or {}
    finished = [key for key, task in state["tasks"].items() if task["status"] == "complete"]
    remaining = []
    for task_id in approval.get("tasks", []):
        if task_id in finished:
            continue
        task = state["tasks"].get(task_id, {})
        waiting = [key for key in task.get("depends", []) if key not in finished]
        remaining.append({"task": task_id, "owner": task.get("owner"),
                          "status": task.get("status", "awaiting assignment"),
                          "waiting_for": waiting})
    active_incidents = authority._active_incidents(state)
    incident = active_incidents[0] if active_incidents else None
    incident_active = bool(active_incidents)
    scope_status = "privacy-paused" if incident_active else approval.get("status", "no recorded grant")
    if scope_status == "active":
        try:
            authority._expire(approval)
        except ValueError:
            scope_status = "expired"
    next_step = {
        "privacy-paused": (
            f"PRIVACY INCIDENT PAUSE ACTIVE ({len(active_incidents)} active): All ongoing work is paused. "
            "Review the redacted incident summaries, direct safe remediation, and explicitly decide when to resume."
        ),
        "complete": "All tasks in the grant are finished.",
        "paused": "Work is paused. Resume only on the owner's instruction.",
        "revoked": "The grant was revoked. End the affected work.",
        "expired": "The grant expired. End the affected work.",
        "no recorded grant": "Record the owner's task and scope before acting.",
    }.get(scope_status, "Check current scope and dependencies before starting the next assigned task.")
    return {
        "message": (
            "Privacy incident pause active — review before resuming."
            if incident_active
            else "Good morning. Here's what we did."
        ),
        "revision": state["revision"],
        "privacy_incident": incident,
        "privacy_incidents": active_incidents,
        "completed_tasks": finished,
        "remaining_tasks": remaining,
        "checks": state["coverage"],
        "findings": state["findings"],
        "review": state["signoff"],
        "scope_status": scope_status,
        "maps_enabled": state["maps"]["enabled"],
        "next": next_step,
    }


def _create(path, state):
    created_folder = False
    try:
        try:
            path.parent.mkdir(mode=0o700)
            created_folder = True
        except FileExistsError:
            pass
        with tempfile.TemporaryDirectory(prefix=".workflow-", dir=path.parent) as workspace:
            staged = Path(workspace) / "workflow.sqlite3"
            with closing(sqlite3.connect(str(staged))) as conn, conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(f"PRAGMA application_id = {APPLICATION_ID}")
                conn.execute("CREATE TABLE workflow (id INTEGER PRIMARY KEY CHECK (id = 1), body TEXT NOT NULL)")
                conn.execute("CREATE TABLE journal (sequence INTEGER PRIMARY KEY, recorded_at TEXT DEFAULT CURRENT_TIMESTAMP, event TEXT NOT NULL)")
                conn.execute("INSERT INTO workflow VALUES (1, ?)", (_dump(state),))
            os.chmod(staged, 0o600)
            _state_path(path.parent.parent, True)
            try:
                os.link(staged, path)
            except FileExistsError as exc:
                raise ValueError("A workflow record already exists. Inspect it with status.") from exc
    except BaseException:
        if created_folder and not list(path.parent.iterdir()):
            path.parent.rmdir()
        raise
    return _summary(state)


def run(project, command, payload=None):
    """Apply one recorded event atomically, or read one consistent project snapshot."""
    if command not in READ_COMMANDS | {"init", "apply"}:
        raise ValueError(f"Unknown workflow command {command!r}.")
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise ValueError("Input must be a JSON object.")
    if command == "init":
        state = _new_state(payload)
        return _create(_state_path(project, True), state)
    path = _state_path(project, False)
    mode = "rw" if command == "apply" else "ro"
    with closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True)) as conn, conn:
        if conn.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise ValueError("The selected file is not a Star Code workflow record.")
        if command == "apply":
            conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT body FROM workflow WHERE id = 1").fetchone()
        if row is None:
            raise ValueError("The existing workflow record has no current state.")
        state = json.loads(row[0])
        if state.get("schema_version") != FORMAT:
            raise ValueError("This version cannot interpret the stored workflow.")
        authority.ensure_state_defaults(state)
        if command == "status":
            return _summary(state)
        if command == "handoff":
            return _handoff(state, payload)
        if command == "handoff-summary":
            return _handoff_summary(state, payload)
        if command == "morning":
            return _morning(state)
        if command == "passes":
            return _passes(state)
        if command == "admit":
            return authority.admit(state, payload)
        sequence = payload.get("expected_sequence")
        if type(sequence) is not int or sequence != state["sequence"]:
            raise ValueError("Stale or absent expected_sequence. Read status and reconcile the event.")
        event = dict(payload)
        del event["expected_sequence"]
        kind = event.get("kind")
        if not isinstance(kind, str):
            raise ValueError("A workflow event needs a kind.")
        if kind in authority.EVENTS:
            try:
                private_terms = tuple(privacy.load_private_config(Path(project)).get("private_terms", ()))
            except OSError as exc:
                raise ValueError(f"Could not read .star-code/privacy.json: {privacy._os_error_reason(exc)}") from exc
            result = authority.apply(state, event, private_terms=private_terms)
        elif kind in evidence.OPERATIONS:
            if authority._active_incident(state):
                raise ValueError(
                    "Project is paused due to an active Code Privacy incident. "
                    "Evidence operations (including revision and signoff) are held until owner-directed resolution."
                )
            result = evidence.apply(state, event)
        else:
            raise ValueError("Unknown workflow event.")
        state["sequence"] += 1
        conn.execute("UPDATE workflow SET body = ? WHERE id = 1", (_dump(state),))
        conn.execute("INSERT INTO journal (sequence, event) VALUES (?, ?)", (state["sequence"], _dump(payload)))
        return {"sequence": state["sequence"], "result": result}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=("init", "apply", "admit", "status", "handoff", "handoff-summary", "morning", "passes"),
    )
    parser.add_argument("--project", type=Path, default=Path.cwd(),
                        help="selected project directory (default: current directory)")
    args = parser.parse_args(argv)
    try:
        payload = {} if args.command in {"status", "morning", "passes"} else json.load(sys.stdin)
        result = run(args.project, args.command, payload)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 3 if args.command == "admit" and result["decision"] == "held" else 0
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as exc:
        print(f"Workflow: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
