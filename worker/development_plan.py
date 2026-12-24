"""Local, durable, read-only development coordinator (Python 3.10+).

A successful task means its fixed audit actually ran, not that a project is
production ready. No arbitrary commands, checkout, model or external APIs.
The DB path and workspace are chosen by the local operator, never by a job.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import multiprocessing
import math
import os
import re
import secrets
import signal
import sqlite3
import stat
import time
from dataclasses import dataclass
from typing import Optional

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
MAX_TASKS = 100
MAX_PARALLEL = 20
MAX_JSON_BYTES = 16384
MAX_MANIFEST = 4 * 1024 * 1024
ACTIVE = ("QUEUED", "RUNNING")
TERMINAL = ("SUCCEEDED", "FAILED", "BLOCKED", "CANCELLED")

# Fixed capabilities, not twenty fictitious running agents. Unimplemented
# capabilities can be represented in a plan, but are never leased to workers.
ROLES = {
    "repository-analyst": ("Repository Analyst", "file_analysis"),
    "software-architect": ("Software Architect", "architecture_change"),
    "task-planner": ("Task Planner", "plan_generation"),
    "innovation-agent": ("Innovation Agent", "project_hygiene"),
    "frontend-developer": ("Frontend Developer", "frontend_change"),
    "backend-developer": ("Backend Developer", "backend_change"),
    "android-developer": ("Android Developer", "android_change"),
    "database-engineer": ("Database Engineer", "database_change"),
    "tool-hunter": ("Tool Hunter", "tool_discovery"),
    "plugin-engineer": ("Plugin Engineer", "plugin_integration"),
    "build-engineer": ("Build Engineer", "build"),
    "cloud-runner-engineer": ("Cloud Runner Engineer", "optimization_audit"),
    "test-engineer": ("Test Engineer", "manifest_json_check"),
    "security-engineer": ("Security Engineer", "security_scan"),
    "debugging-agent": ("Debugging Agent", "repair"),
    "performance-engineer": ("Performance Engineer", "optimization_audit"),
    "github-manager": ("GitHub Manager", "github_write"),
    "release-engineer": ("Release Engineer", "release"),
    "documentation-agent": ("Documentation Agent", "project_hygiene"),
    "quality-supervisor": ("Quality Supervisor", "manifest_json_check"),
}
SUPPORTED_ACTIONS = frozenset({"file_analysis", "project_hygiene", "optimization_audit", "manifest_json_check", "tool_discovery"})
ERRORS = frozenset({"TASK_TIMEOUT", "TASK_IO_ERROR", "WORKER_FAILURE", "LEASE_EXPIRED", "CHECK_FAILED",
                    "CHECK_INCOMPLETE", "TASK_CANCELLED", "WORKER_EXITED", "WORKER_START_FAILED"})


def role_registry():
    return [{"id": key, "title": value[0], "capability": value[1],
             "state": "IMPLEMENTED" if value[1] in SUPPORTED_ACTIONS else "NOT_IMPLEMENTED"}
            for key, value in ROLES.items()]


def _identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("Invalid identifier")
    return value


def _number(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("Invalid task limit")
    return value


def _encoded(value):
    raw = json.dumps(value, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    if len(raw.encode("utf-8")) > MAX_JSON_BYTES:
        raise ValueError("Result too large")
    return raw


def _checkpoint(action, value):
    if action != "file_analysis" or not isinstance(value, dict) or set(value) != {"next_index", "totals", "inventory_sha256"}:
        raise ValueError("Invalid checkpoint")
    _number(value["next_index"], 1, 200000)
    if not isinstance(value["inventory_sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", value["inventory_sha256"]):
        raise ValueError("Invalid checkpoint")
    totals = value["totals"]
    if not isinstance(totals, dict) or set(totals) != {"files", "dirs", "bytes", "truncated"}:
        raise ValueError("Invalid checkpoint")
    _number(totals["files"], 0, 200000)
    _number(totals["dirs"], 0, 200000)
    _number(totals["bytes"], 0, 2**63 - 1)
    if type(totals["truncated"]) is not bool or not value["next_index"] <= totals["files"] + totals["dirs"] <= 200000:
        raise ValueError("Invalid checkpoint")
    return _encoded(value)


def default_audit_tasks():
    return [task_spec("inventory", "repository-analyst", timeout_seconds=60),
            task_spec("resources", "performance-engineer"),
            task_spec("manifests", "test-engineer", depends_on=["inventory"]),
            task_spec("tools", "tool-hunter", depends_on=["inventory"], timeout_seconds=30),
            task_spec("suggestions", "innovation-agent", depends_on=["inventory"])]


def task_spec(task_id, role, *, depends_on=None, max_attempts=2, timeout_seconds=30, priority=50):
    return {"id": task_id, "role": role, "depends_on": depends_on or [], "max_attempts": max_attempts,
            "timeout_seconds": timeout_seconds, "priority": priority}


def _specs(tasks):
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= MAX_TASKS:
        raise ValueError("Invalid task count")
    normalized = {}
    fields = {"id", "role", "depends_on", "max_attempts", "timeout_seconds", "priority"}
    for spec in tasks:
        if not isinstance(spec, dict) or set(spec) != fields:
            raise ValueError("Invalid task specification")
        task_id = _identifier(spec["id"])
        role = spec["role"]
        if not isinstance(role, str) or role not in ROLES or task_id in normalized:
            raise ValueError("Unknown role or duplicate task")
        deps = spec["depends_on"]
        if not isinstance(deps, list) or len(deps) > MAX_TASKS:
            raise ValueError("Invalid dependencies")
        deps = [_identifier(dep) for dep in deps]
        if len(set(deps)) != len(deps) or task_id in deps:
            raise ValueError("Invalid dependencies")
        normalized[task_id] = (role, deps, _number(spec["max_attempts"], 1, 3),
                               _number(spec["timeout_seconds"], 1, 120), _number(spec["priority"], 0, 100))
    visited, visiting = set(), set()
    def visit(task_id):
        if task_id in visiting or task_id not in normalized:
            raise ValueError("Cyclic or missing dependency")
        if task_id in visited:
            return
        visiting.add(task_id)
        for dep in normalized[task_id][1]:
            visit(dep)
        visiting.remove(task_id)
        visited.add(task_id)
    for task_id in normalized:
        visit(task_id)
    return normalized


SCHEMA = """
CREATE TABLE IF NOT EXISTS vc_development_control(
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), stopped INTEGER NOT NULL CHECK(stopped IN(0,1)),
    root TEXT NOT NULL, parallelism INTEGER NOT NULL CHECK(parallelism BETWEEN 1 AND 20));
CREATE TABLE IF NOT EXISTS vc_development_plan(
    id TEXT PRIMARY KEY, project TEXT NOT NULL, created REAL NOT NULL, paused INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS vc_development_task(
    plan_id TEXT NOT NULL REFERENCES vc_development_plan(id), id TEXT NOT NULL, role TEXT NOT NULL, action TEXT NOT NULL,
    priority INTEGER NOT NULL, timeout INTEGER NOT NULL, max_attempts INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK(status IN('QUEUED','RUNNING','SUCCEEDED','FAILED','BLOCKED','CANCELLED')),
    ready_at REAL NOT NULL, owner TEXT, lease TEXT, expires REAL, checkpoint TEXT, result TEXT, error TEXT,
    PRIMARY KEY(plan_id,id));
CREATE TABLE IF NOT EXISTS vc_development_dependency(
    plan_id TEXT NOT NULL, task_id TEXT NOT NULL, requires TEXT NOT NULL,
    FOREIGN KEY(plan_id,task_id) REFERENCES vc_development_task(plan_id,id),
    FOREIGN KEY(plan_id,requires) REFERENCES vc_development_task(plan_id,id), PRIMARY KEY(plan_id,task_id,requires));
CREATE TABLE IF NOT EXISTS vc_development_event(
    seq INTEGER PRIMARY KEY AUTOINCREMENT, plan_id TEXT, task_id TEXT, event TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS vc_development_ready ON vc_development_task(status,ready_at,priority);
"""


@dataclass(frozen=True)
class Lease:
    plan_id: str
    task_id: str
    action: str
    project: str
    worker_id: str
    token: str
    attempts: int
    timeout_seconds: int
    checkpoint: Optional[dict]


class PlanStore:
    def __init__(self, path, workspace_root, *, max_parallelism=4):
        self.path = os.fspath(path)
        self.root = os.path.realpath(workspace_root)
        if not os.path.isdir(self.root) or self.path == ":memory:":
            raise ValueError("A persistent database and an existing authorized workspace are required")
        _number(max_parallelism, 1, MAX_PARALLEL)
        # Use a private operator-owned file. SQLite journal files inherit its mode.
        if os.name != "posix":
            raise ValueError("A POSIX private database is required")
        mode = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(self.path, mode, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise ValueError("Development database must be a private regular file")
        finally:
            os.close(fd)
        with contextlib.closing(self._connect()) as conn:
            conn.executescript(SCHEMA)
        with self._tx() as conn:
            conn.execute("INSERT OR IGNORE INTO vc_development_control VALUES(1,0,?,?)", (self.root, max_parallelism))
            row = conn.execute("SELECT root,parallelism FROM vc_development_control").fetchone()
            if row["root"] != self.root or row["parallelism"] != max_parallelism:
                raise ValueError("Database workspace or parallelism does not match the operator configuration")

    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextlib.contextmanager
    def _tx(self):
        with contextlib.closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise

    @staticmethod
    def _event(conn, now, event, plan_id=None, task_id=None):
        conn.execute("INSERT INTO vc_development_event(plan_id,task_id,event,at) VALUES(?,?,?,?)",
                     (plan_id, task_id, event, now))

    @staticmethod
    def _plan(conn, plan_id):
        row = conn.execute("SELECT * FROM vc_development_plan WHERE id=?", (_identifier(plan_id),)).fetchone()
        if row is None:
            raise KeyError("Unknown plan")
        return row

    def create_plan(self, plan_id, project=".", tasks=None):
        _identifier(plan_id)
        if not isinstance(project, str) or not project or len(project) > 1024 or os.path.isabs(project):
            raise ValueError("Project must be a relative path inside the authorized workspace")
        target = os.path.realpath(os.path.join(self.root, project))
        if os.path.commonpath([self.root, target]) != self.root or not os.path.isdir(target):
            raise ValueError("Project outside workspace or not a directory")
        project = os.path.relpath(target, self.root)
        specs = _specs(default_audit_tasks() if tasks is None else tasks)
        now = time.time()
        with self._tx() as conn:
            conn.execute("INSERT INTO vc_development_plan(id,project,created) VALUES(?,?,?)", (plan_id, project, now))
            for task_id, (role, deps, retries, timeout, priority) in specs.items():
                action = ROLES[role][1]
                supported = action in SUPPORTED_ACTIONS
                status = "QUEUED" if supported else "BLOCKED"
                error = None if supported else "CAPABILITY_NOT_IMPLEMENTED"
                conn.execute("""INSERT INTO vc_development_task
                             (plan_id,id,role,action,priority,timeout,max_attempts,status,ready_at,error)
                             VALUES(?,?,?,?,?,?,?,?,?,?)""",
                             (plan_id, task_id, role, action, priority, timeout, retries, status, now, error))
                self._event(conn, now, status, plan_id, task_id)
            for task_id, (_, deps, *_) in specs.items():
                conn.executemany("INSERT INTO vc_development_dependency VALUES(?,?,?)",
                                 [(plan_id, task_id, dep) for dep in deps])
            self._propagate(conn, now)
            self._event(conn, now, "PLAN_CREATED", plan_id)
        return self.status(plan_id)

    def _transition(self, conn, row, now, status, code=None, retry=False):
        # Every retry consumes a finite attempt; avoid tight retry loops.
        pending = retry and row["attempts"] < row["max_attempts"]
        next_status = "QUEUED" if pending else status
        ready = now + min(30, 2**row["attempts"]) if pending else now
        conn.execute("""UPDATE vc_development_task SET status=?,error=?,ready_at=?,owner=NULL,lease=NULL,expires=NULL
                     WHERE plan_id=? AND id=?""", (next_status, code, ready, row["plan_id"], row["id"]))
        self._event(conn, now, "RETRY_SCHEDULED" if pending else next_status, row["plan_id"], row["id"])

    def _propagate(self, conn, now):
        for _ in range(MAX_TASKS):
            rows = conn.execute("""SELECT DISTINCT t.* FROM vc_development_task t
                JOIN vc_development_dependency d ON d.plan_id=t.plan_id AND d.task_id=t.id
                JOIN vc_development_task p ON p.plan_id=d.plan_id AND p.id=d.requires
                WHERE t.status='QUEUED' AND p.status IN('BLOCKED','FAILED','CANCELLED')""").fetchall()
            if not rows:
                break
            for row in rows:
                self._transition(conn, row, now, "BLOCKED", "DEPENDENCY_NOT_SUCCEEDED")

    def _expire(self, conn, now):
        for row in conn.execute("SELECT * FROM vc_development_task WHERE status='RUNNING' AND expires<=?", (now,)).fetchall():
            self._transition(conn, row, now, "FAILED", "LEASE_EXPIRED", retry=True)
        self._propagate(conn, now)

    def claim(self, plan_id, worker_id, *, max_timeout=120):
        _identifier(worker_id)
        _number(max_timeout, 1, 120)
        now = time.time()
        with self._tx() as conn:
            plan = self._plan(conn, plan_id)
            self._expire(conn, now)
            control = conn.execute("SELECT * FROM vc_development_control").fetchone()
            if control["stopped"] or plan["paused"]:
                return None
            running = conn.execute("SELECT COUNT(*) FROM vc_development_task WHERE status='RUNNING'").fetchone()[0]
            if running >= control["parallelism"]:
                return None
            row = conn.execute("""SELECT t.* FROM vc_development_task t
                WHERE t.plan_id=? AND t.status='QUEUED' AND t.ready_at<=?
                  AND t.attempts<t.max_attempts AND t.timeout<=? AND NOT EXISTS(
                    SELECT 1 FROM vc_development_dependency d JOIN vc_development_task p
                      ON p.plan_id=d.plan_id AND p.id=d.requires WHERE d.plan_id=t.plan_id AND d.task_id=t.id
                      AND p.status!='SUCCEEDED')
                ORDER BY t.priority DESC,t.id LIMIT 1""", (plan_id, now, max_timeout)).fetchone()
            if row is None:
                return None
            token = secrets.token_hex(24)
            conn.execute("""UPDATE vc_development_task SET status='RUNNING',owner=?,lease=?,expires=?,attempts=attempts+1
                         WHERE plan_id=? AND id=?""", (worker_id, token, now + row["timeout"] + 5, plan_id, row["id"]))
            self._event(conn, now, "CLAIMED", plan_id, row["id"])
            checkpoint = json.loads(row["checkpoint"]) if row["checkpoint"] else None
            return Lease(plan_id, row["id"], row["action"], plan["project"], worker_id, token,
                         row["attempts"] + 1, row["timeout"], checkpoint)

    @staticmethod
    def _owned(conn, lease, now):
        if not isinstance(lease, Lease):
            raise ValueError("Missing lease")
        row = conn.execute("""SELECT t.* FROM vc_development_task t JOIN vc_development_plan p ON p.id=t.plan_id
                          JOIN vc_development_control c ON c.singleton=1
                          WHERE t.plan_id=? AND t.id=? AND t.status='RUNNING' AND t.owner=? AND t.lease=?
                          AND t.expires>? AND c.stopped=0 AND p.paused=0""",
                           (lease.plan_id, lease.task_id, lease.worker_id, lease.token, now)).fetchone()
        if row is None:
            raise PermissionError("Lease no longer active")
        return row

    def lease_active(self, lease):
        with contextlib.closing(self._connect()) as conn:
            try:
                self._owned(conn, lease, time.time())
                return True
            except PermissionError:
                return False

    def checkpoint(self, lease, value):
        with self._tx() as conn:
            row = self._owned(conn, lease, time.time())
            data = _checkpoint(row["action"], value)
            previous = json.loads(row["checkpoint"]) if row["checkpoint"] else None
            if previous and previous["inventory_sha256"] == value["inventory_sha256"] and value["next_index"] < previous["next_index"]:
                raise ValueError("Checkpoint moved backwards")
            conn.execute("UPDATE vc_development_task SET checkpoint=? WHERE plan_id=? AND id=?",
                         (data, lease.plan_id, lease.task_id))

    def _record_result(self, lease, result, passed):
        now = time.time()
        with self._tx() as conn:
            row = self._owned(conn, lease, now)
            data = _encoded(result)
            conn.execute("UPDATE vc_development_task SET result=? WHERE plan_id=? AND id=?", (data, lease.plan_id, lease.task_id))
            self._transition(conn, row, now, "SUCCEEDED" if passed else "FAILED",
                             None if passed else ("CHECK_INCOMPLETE" if result.get("skipped") or result.get("truncated")
                                                  or result.get("scan_truncated") else "CHECK_FAILED"))
            self._propagate(conn, now)

    def fail(self, lease, code, *, retry=False):
        if code not in ERRORS:
            raise ValueError("Invalid fixed failure code")
        now = time.time()
        with self._tx() as conn:
            row = self._owned(conn, lease, now)
            self._transition(conn, row, now, "FAILED", code, retry=retry)
            self._propagate(conn, now)

    def set_stop(self, stopped, plan_id=None):
        """Stop admission and revoke active leases. Resume retains checkpoint and finite budget."""
        if type(stopped) is not bool:
            raise ValueError("Invalid switch")
        now = time.time()
        with self._tx() as conn:
            if plan_id is None:
                conn.execute("UPDATE vc_development_control SET stopped=? WHERE singleton=1", (int(stopped),))
                rows = conn.execute("SELECT * FROM vc_development_task WHERE status='RUNNING'").fetchall()
            else:
                self._plan(conn, plan_id)
                conn.execute("UPDATE vc_development_plan SET paused=? WHERE id=?", (int(stopped), plan_id))
                rows = conn.execute("SELECT * FROM vc_development_task WHERE status='RUNNING' AND plan_id=?", (plan_id,)).fetchall()
            if stopped:
                for row in rows:
                    self._transition(conn, row, now, "CANCELLED", "TASK_CANCELLED", retry=True)
                self._propagate(conn, now)
            self._event(conn, now, "STOP" if stopped else "RESUME", plan_id)

    def status(self, plan_id):
        with self._tx() as conn:
            plan = self._plan(conn, plan_id)
            self._expire(conn, time.time())
            control = conn.execute("SELECT stopped,parallelism FROM vc_development_control").fetchone()
            rows = conn.execute("""SELECT id,role,action,status,owner,priority,timeout,max_attempts,attempts,checkpoint,result,error
                                FROM vc_development_task WHERE plan_id=? ORDER BY id""", (plan_id,)).fetchall()
            items = []
            for row in rows:
                item = dict(row)
                item["checkpoint"] = json.loads(row["checkpoint"]) if row["checkpoint"] else None
                item["result"] = json.loads(row["result"]) if row["result"] else None
                item["depends_on"] = [x[0] for x in conn.execute("SELECT requires FROM vc_development_dependency WHERE plan_id=? AND task_id=? ORDER BY requires", (plan_id,row["id"]))]
                items.append(item)
            events = [dict(x) for x in conn.execute("SELECT seq,task_id,event,at FROM vc_development_event WHERE plan_id=? OR plan_id IS NULL ORDER BY seq DESC LIMIT 100", (plan_id,))]
            return {"id": plan_id, "paused": bool(plan["paused"]), "global_stop": bool(control["stopped"]),
                    "parallelism": control["parallelism"], "tasks": items, "events": events,
                    "all_tasks_succeeded": all(t["status"] == "SUCCEEDED" for t in items),
                    "release_ready": False, "mode": "read_only_audit"}

    def run_cycle(self, plan_id, worker_id, max_steps=MAX_PARALLEL, wall_seconds=120):
        """Drain ready tasks up to a finite budget; never busy-poll delayed retries.

        Admission reserves each task's complete deadline and a cleanup margin.
        SQLite contention/OS scheduling can add bounded operational overhead.
        """
        _number(max_steps, 1, MAX_PARALLEL)
        _number(wall_seconds, 5, 600)
        started = time.monotonic()
        deadline = started + wall_seconds
        results = []
        reason = "step_limit"
        for _ in range(max_steps):
            remaining = min(120, int(deadline - time.monotonic()) - 2)
            if remaining < 1:
                reason = "wall_budget"
                break
            result = self.run_once(plan_id, worker_id, max_timeout=remaining)
            if result in ("idle", "stopped"):
                reason = "stopped" if result == "stopped" else "no_ready_task_within_budget"
                break
            results.append(result)
        return {"executed_steps": len(results), "results": results, "stop_reason": reason,
                "wall_seconds": round(time.monotonic()-started, 3), "plan": self.status(plan_id)}

    def run_once(self, plan_id, worker_id, *, max_timeout=120):
        lease = self.claim(plan_id, worker_id, max_timeout=max_timeout)
        if lease is None:
            return "idle"
        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe(duplex=False)
        process = ctx.Process(target=_execute, args=(self.root, lease, child))
        started = False
        try:
            process.start()
            started = True
            child.close()
            deadline = time.monotonic() + lease.timeout_seconds
            while self.lease_active(lease):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self.fail(lease, "TASK_TIMEOUT", retry=True)
                    return "failed"
                if parent.poll(min(0.1, remaining)):
                    message = parent.recv()
                    if message[0] == "checkpoint":
                        self.checkpoint(lease, message[1])
                    elif message[0] == "result":
                        result, passed = message[1:]
                        self._record_result(lease, result, passed)
                        return "completed" if passed else "failed"
                    elif message[0] == "error":
                        self.fail(lease, message[1], retry=message[1] == "TASK_IO_ERROR")
                        return "failed"
                    else:
                        self.fail(lease, "WORKER_FAILURE")
                        return "failed"
                elif not process.is_alive():
                    self.fail(lease, "WORKER_EXITED", retry=True)
                    return "failed"
            return "stopped"
        except PermissionError:
            if not self.lease_active(lease):
                return "stopped"
            self.fail(lease, "WORKER_FAILURE")
            return "failed"
        except (OSError, EOFError, ValueError):
            try:
                self.fail(lease, "WORKER_EXITED" if started else "WORKER_START_FAILED", retry=True)
            except PermissionError:
                return "stopped"
            return "failed"
        finally:
            child.close()
            parent.close()
            if started:
                process.join(timeout=0.25)
                if process.is_alive():
                    # SIGTERM lets a fixed tool probe clean up its child process
                    # group in a finally clause before the hard-kill fallback.
                    process.terminate()
                    process.join(timeout=1)
                if process.is_alive():
                    process.kill()
                    process.join(timeout=1)
                if not process.is_alive():
                    process.close()


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Invalid JSON constant")


def _finite_float(value):
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("Nonfinite JSON number")
    return parsed


def _manifest_json_check(target):
    checked, failed = [], []
    for name in ("package.json", "app.json", "package-lock.json"):
        try:
            fd = os.open(os.path.join(target, name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            continue
        except OSError:
            failed.append(name)
            continue
        checked.append(name)
        try:
            with os.fdopen(fd, "rb") as handle:
                st = os.fstat(handle.fileno())
                if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_MANIFEST:
                    raise ValueError("Invalid manifest")
                data = handle.read(MAX_MANIFEST + 1)
                if len(data) > MAX_MANIFEST or not isinstance(json.loads(data, object_pairs_hook=_strict_object,
                                     parse_constant=_reject_constant, parse_float=_finite_float), dict):
                    raise ValueError("Invalid manifest")
        except (OSError, ValueError, UnicodeError, RecursionError):
            failed.append(name)
    return {"checked": checked, "failed": failed, "skipped": not checked and not failed}


def _execute(root, lease, pipe):
    """Child has no database handle and executes only audited local Python functions."""
    def stop_child(*_):
        raise SystemExit(1)
    signal.signal(signal.SIGTERM, stop_child)
    try:
        # Lazy import avoids circular import when worker.py integrates planner.
        if __package__:
            from .worker import analyze_files, resolve_target, telemetry
            from .optimization import audit_resources
        else:
            from worker import analyze_files, resolve_target, telemetry
            from optimization import audit_resources
        target, _ = resolve_target(lease.project, root)
        if lease.action == "file_analysis":
            last = [time.monotonic()]
            def checkpoint(seq, data):
                if time.monotonic() - last[0] >= 0.5 or seq % 100 == 0:
                    pipe.send(("checkpoint", data))
                    last[0] = time.monotonic()
            result = analyze_files(lease.project, base=root, resume_from=lease.checkpoint, on_checkpoint=checkpoint)
            result.pop("root", None)  # No project path in task reports.
            passed = not result["truncated"]
        elif lease.action == "optimization_audit":
            result = audit_resources(target, telemetry())
            passed = bool(result["metrics"])
        elif lease.action == "manifest_json_check":
            result = _manifest_json_check(target)
            passed = not result["failed"] and not result["skipped"]
        elif lease.action == "tool_discovery":
            if __package__:
                from .tool_forge import audit_toolchain
            else:
                from tool_forge import audit_toolchain
            result = audit_toolchain(lease.project, root)
            # Missing or quarantined tools remain visible findings. The discovery
            # ran, but no install/build/ready toolchain is implied.
            passed = result["status"] == "OK" and not result["scan_truncated"]
        elif lease.action == "project_hygiene":
            audit = analyze_files(lease.project, base=root)
            project = audit["project"]
            suggestions = []
            if not project["has_readme"]:
                suggestions.append("ADD_README")
            if not project["has_gitignore"]:
                suggestions.append("REVIEW_GITIGNORE")
            if project["multiple_node_lockfiles"]:
                suggestions.append("REVIEW_MULTIPLE_LOCKFILES")
            result = {"suggestions": suggestions, "based_on": "fixed_project_inventory", "changes_applied": []}
            passed = not audit["truncated"]
        else:
            pipe.send(("error", "WORKER_FAILURE"))
            return
        pipe.send(("result", result, passed))
    except OSError:
        pipe.send(("error", "TASK_IO_ERROR"))
    except Exception:
        # Never retain raw exceptions, environment values, or file contents.
        pipe.send(("error", "WORKER_FAILURE"))
    finally:
        pipe.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--parallelism", type=int, default=4)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("plan")
    create.add_argument("--project", default=".")
    commands.add_parser("roles")
    run = commands.add_parser("run")
    run.add_argument("plan")
    run.add_argument("--worker", default="local-worker")
    cycle = commands.add_parser("cycle")
    cycle.add_argument("plan")
    cycle.add_argument("--worker", default="local-worker")
    cycle.add_argument("--max-steps", type=int, default=20)
    cycle.add_argument("--wall-seconds", type=int, default=120)
    status = commands.add_parser("status")
    status.add_argument("plan")
    for command in ("stop", "resume"):
        switch = commands.add_parser(command)
        switch.add_argument("--plan")
    args = parser.parse_args(argv)
    try:
        engine = PlanStore(args.db, args.workspace, max_parallelism=args.parallelism)
        if args.command == "create":
            result = engine.create_plan(args.plan, args.project)
        elif args.command == "roles":
            result = role_registry()
        elif args.command == "run":
            result = {"run": engine.run_once(args.plan, args.worker)}
        elif args.command == "cycle":
            result = engine.run_cycle(args.plan, args.worker, args.max_steps, args.wall_seconds)
        elif args.command == "status":
            result = engine.status(args.plan)
        else:
            engine.set_stop(args.command == "stop", args.plan)
            result = {"stopped": args.command == "stop"}
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    except (OSError, ValueError, KeyError, sqlite3.Error, PermissionError):
        parser.exit(1, "Development plan operation refused or failed. Check local configuration.\n")


if __name__ == "__main__":
    raise SystemExit(main())
