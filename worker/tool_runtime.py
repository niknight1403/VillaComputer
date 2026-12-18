"""Run the vendored VillaForge tool smithy inside the authorized workspace.

The smithy (niknight1403/villaforge-werkzeug-schmiede, MIT, pinned in
tools/schmiede/vendored.json) is a byte-identical copy and is used as a tool,
not reimplemented. This module only adds what a job engine needs: workspace
confinement, a bounded subprocess, a clean environment and honest statuses.

Nothing here generates or installs a tool, and no tool is reported as working
unless it actually returned a result.
"""
import json
import os
import re
import shutil
import subprocess

# A packaged worker (worker.pyz) has no tools/ directory next to it, so the
# location can be given explicitly. When the smithy is genuinely absent the
# runner reports that instead of pretending the tool ran.
TOOL_DIR = os.environ.get("VC_SCHMIEDE_DIR") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "schmiede")
TOOL_SCRIPT = os.path.join(TOOL_DIR, "src", "toolsmith.js")
TIMEOUT_SECONDS = 30
MAX_OUTPUT_BYTES = 1024 * 1024
TOOL_ID_PATTERN = re.compile(r"[a-z][a-z0-9-]{0,31}\Z")

OK = "OK"
RUNTIME_MISSING = "RUNTIME_MISSING"
UNKNOWN_TOOL = "UNKNOWN_TOOL"
OUTSIDE_WORKSPACE = "OUTSIDE_WORKSPACE"
NOT_A_DIRECTORY = "NOT_A_DIRECTORY"
TIMEOUT = "TIMEOUT"
FAILED = "FAILED"


def node_runtime():
    """Path of the node binary, or None. The smithy needs no other runtime."""
    return shutil.which("node")


def _clean_environment():
    """A child never inherits worker credentials or configuration."""
    keep = ("PATH", "LANG", "LC_ALL", "HOME", "TMPDIR")
    return {k: v for k, v in os.environ.items() if k in keep}


def _invoke(args):
    """Run the smithy once. Returns (returncode, stdout, stderr)."""
    completed = subprocess.run(
        args,
        cwd=TOOL_DIR,
        env=_clean_environment(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=TIMEOUT_SECONDS,
        check=False,
    )
    return completed.returncode, completed.stdout[:MAX_OUTPUT_BYTES], completed.stderr[:2048]


def _parse(stdout):
    try:
        return json.loads(stdout.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


def catalog():
    """The tool catalog as the smithy itself reports it."""
    node = node_runtime()
    if node is None:
        return {"status": RUNTIME_MISSING, "detail": "node is not installed on this worker"}
    if not os.path.isfile(TOOL_SCRIPT):
        return {"status": FAILED, "detail": "the vendored tool smithy is missing"}
    code, out, _ = _invoke([node, TOOL_SCRIPT, "catalog"])
    data = _parse(out)
    if code != 0 or not isinstance(data, dict) or not isinstance(data.get("tools"), list):
        return {"status": FAILED, "detail": "the tool smithy did not return a catalog"}
    tools = [t for t in data["tools"] if isinstance(t, dict) and isinstance(t.get("id"), str)]
    return {
        "status": OK,
        "version": data.get("version"),
        "tools": [
            {
                "id": t["id"],
                "description": t.get("description"),
                "read_only": t.get("readOnly") is True,
                "runtime": "node",
            }
            for t in tools
        ],
    }


def run_tool(tool_id, project=".", base=None):
    """Run one catalog tool against a directory inside the authorized workspace.

    The project path is resolved against the workspace root and refused if it
    leaves it, so a job cannot point the tool at an arbitrary directory.
    """
    if not isinstance(tool_id, str) or not TOOL_ID_PATTERN.match(tool_id):
        return {"status": UNKNOWN_TOOL, "detail": "invalid tool id"}
    node = node_runtime()
    if node is None:
        return {"status": RUNTIME_MISSING, "detail": "node is not installed on this worker"}
    if not os.path.isfile(TOOL_SCRIPT):
        return {"status": FAILED, "detail": "the vendored tool smithy is missing"}

    root = os.path.realpath(base or os.environ.get("VC_WORKSPACE") or os.getcwd())
    if not isinstance(project, str) or project == "":
        project = "."
    target = os.path.realpath(project if os.path.isabs(project) else os.path.join(root, project))
    try:
        inside = os.path.commonpath([root, target]) == root
    except ValueError:
        inside = False
    if not inside:
        return {"status": OUTSIDE_WORKSPACE, "detail": "project path is outside the authorized workspace"}
    if not os.path.isdir(target):
        return {"status": NOT_A_DIRECTORY, "detail": "project path is not a directory"}

    known = catalog()
    if known.get("status") != OK:
        return known
    if tool_id not in [t["id"] for t in known["tools"]]:
        return {"status": UNKNOWN_TOOL, "detail": "the tool smithy does not offer this tool"}

    try:
        code, out, _ = _invoke([node, TOOL_SCRIPT, tool_id, target])
    except subprocess.TimeoutExpired:
        return {"status": TIMEOUT, "detail": "the tool exceeded its time limit"}
    data = _parse(out)
    if not isinstance(data, dict) or data.get("tool") != tool_id:
        return {"status": FAILED, "detail": "the tool returned no result"}
    # The smithy signals a negative finding with ok=false and exit code 1; that
    # is a real result, not a failure of the run, so it is passed through.
    return {"status": OK, "tool": tool_id, "tool_version": known.get("version"), "result": data}
