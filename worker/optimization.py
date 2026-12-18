"""Read-only, deterministic optimization suggestions from measured worker resources."""
import math
import shutil
import time

# No arbitrary rules, executable strings, configurable thresholds or remote actions.
RULES = ("cpu_pressure", "memory_pressure", "disk_pressure")
LOW_SPACE_PCT = 10


def _int_between(value, low, high):
    return type(value) is int and low <= value <= high


def _available_pct(available, total):
    ratio = (100 * available) / total
    rounded = round(ratio, 2)
    # Keep display rounding except when it would create a false warning.
    # Integer comparison also handles ratios too close for a float to distinguish.
    if rounded <= LOW_SPACE_PCT and 100 * available > LOW_SPACE_PCT * total:
        return max(ratio, math.nextafter(float(LOW_SPACE_PCT), math.inf))
    return rounded


def audit_resources(workspace, telemetry, enabled_rules=None):
    if enabled_rules is None:
        enabled_rules = list(RULES)
    if (not isinstance(enabled_rules, list) or len(enabled_rules) > len(RULES)
            or any(not isinstance(rule, str) or rule not in RULES for rule in enabled_rules)
            or len(set(enabled_rules)) != len(enabled_rules)):
        raise ValueError("Unknown or duplicate optimization rule")
    metrics = {}
    cpu = telemetry.get("cpu_pct")
    if _int_between(cpu, 0, 100):
        metrics["cpu_pct"] = cpu
    total, available = telemetry.get("memory_mb"), telemetry.get("available_mb")
    if type(total) is int and total > 0 and _int_between(available, 0, total):
        metrics["host_memory_available_pct"] = _available_pct(available, total)
    try:
        disk = shutil.disk_usage(workspace)
        if disk.total > 0 and 0 <= disk.free <= disk.total:
            metrics["workspace_disk_free_pct"] = _available_pct(disk.free, disk.total)
            metrics["workspace_disk_free_bytes"] = disk.free
    except OSError:
        pass  # absent, never replaced with a healthy-looking zero
    definitions = {
        "cpu_pressure": ("cpu_pct", lambda v: v >= 90, 90, ">=",
                         "CPU-Stichprobe hoch. Parallelität nach längerer Messung prüfen."),
        "memory_pressure": ("host_memory_available_pct", lambda v: v <= LOW_SPACE_PCT, LOW_SPACE_PCT, "<=",
                            "Wenig verfügbarer Host-RAM. Speicherlimits und gleichzeitige Aufträge prüfen."),
        "disk_pressure": ("workspace_disk_free_pct", lambda v: v <= LOW_SPACE_PCT, LOW_SPACE_PCT, "<=",
                          "Wenig freier Platz im Workspace-Dateisystem. Belegung prüfen; nichts automatisch löschen."),
    }
    evaluations = []
    for rule in enabled_rules:
        field, triggered, threshold, comparison, proposal = definitions[rule]
        value = metrics.get(field)
        item = {"rule": rule, "metric": field, "threshold": threshold, "comparison": comparison,
                "value": value, "status": "unavailable" if value is None else
                ("review_required" if triggered(value) else "not_triggered")}
        if item["status"] == "review_required":
            item["proposal"] = proposal
        evaluations.append(item)
    return {
        "report_kind": "optimization_audit",
        "measured_at": int(time.time()),
        "mode": "read_only",
        "metrics": metrics,
        "evaluations": evaluations,
        "changes_applied": [],
        "limitations": [
            "CPU: einzelne kurze Stichprobe, kein Langzeittrend.",
            "RAM: Host-Messung, kein Container- oder Job-Limit.",
            "Speicherplatz: Dateisystem des Workspace, keine Dateianalyse.",
            "Schwellen sind heuristische Hinweise, keine automatische Freigabe."
        ],
    }
