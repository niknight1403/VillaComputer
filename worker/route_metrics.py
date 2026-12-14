"""Bounded in-process observations of actual completion attempts.

No probing, provider calls, prompt storage, secret storage or pricing decisions.
Timing includes the full completion and is not time-to-first-token. Sample mix
can differ in prompt/output size, so ranking is a heuristic, not a benchmark.
"""
from collections import deque
from statistics import median
import math

WINDOW = 16
MIN_SAMPLES = 3


class RouteMetrics:
    def __init__(self):
        self._windows = {}

    def record(self, model, streaming, tools, seconds, ok):
        if not math.isfinite(seconds) or seconds < 0:
            return
        key = (model, streaming, tools)
        # Configured gateway supports at most eight free models plus one
        # exact credit model, with four request classes.
        if key not in self._windows:
            if len(self._windows) >= 36:
                return
            self._windows[key] = deque(maxlen=WINDOW)
        self._windows[key].append((bool(ok), round(seconds * 1000)))

    def _stats(self, key):
        samples = self._windows.get(key, ())
        successes = [ms for ok, ms in samples if ok]
        return {
            "samples": len(samples),
            "successes": len(successes),
            "failures": len(samples) - len(successes),
            "median_success_ms": round(median(successes)) if successes else None,
        }

    def rank(self, candidates, streaming, tools):
        original = list(candidates)
        stats = {model: self._stats((model, streaming, tools)) for model in original}
        # Never deprioritize an unmeasured route based on invented speed.
        # Maintain configured order until all candidates have enough observations.
        if any(s["samples"] < MIN_SAMPLES for s in stats.values()):
            return original
        def score(model):
            s = stats[model]
            return (s["failures"] / s["samples"],
                    s["median_success_ms"] if s["median_success_ms"] is not None else math.inf)
        return sorted(original, key=score)

    def snapshot(self):
        return [
            {"model": model, "streaming": streaming, "tools": tools,
             **self._stats((model, streaming, tools))}
            for model, streaming, tools in sorted(self._windows)
        ]
