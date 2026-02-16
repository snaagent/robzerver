"""Rule engine for threshold-based alerts and blackbox triggers.

Evaluates simple conditions against current metrics and topic stats.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

logger = logging.getLogger(__name__)


@dataclass
class Rule:
    name: str
    condition: str
    action: str = "trigger_blackbox"  # "trigger_blackbox", "alert"
    severity: str = "warning"
    cooldown: float = 60.0  # seconds between re-triggers


@dataclass
class RuleResult:
    rule: Rule
    triggered: bool
    value: float | None = None
    message: str = ""


class RuleEngine:
    """Evaluates rules against current system state.

    Condition syntax:
        system.<metric> <op> <value>
        topic.frequency('<topic_name>') <op> <value>
        topic.last_seen('<topic_name>') > <seconds_ago>
    """

    def __init__(self, rules: list[Rule] | None = None):
        self._rules = rules or []
        self._last_triggered: dict[str, float] = {}  # rule_name -> timestamp
        self._trigger_callbacks: list[Callable] = []
        self._alert_callbacks: list[Callable] = []

    def add_rule(self, rule: Rule) -> None:
        self._rules.append(rule)

    def on_trigger(self, callback: Callable) -> None:
        """callback(rule_name, severity, description)."""
        self._trigger_callbacks.append(callback)

    def on_alert(self, callback: Callable) -> None:
        """callback(rule_name, severity, message)."""
        self._alert_callbacks.append(callback)

    def evaluate(
        self,
        system_metrics: dict[str, float],
        topic_stats: list[dict],
    ) -> list[RuleResult]:
        """Evaluate all rules against current state. Returns results."""
        now = time.time()
        results: list[RuleResult] = []

        # Build lookup for topic stats
        topic_freq: dict[str, float] = {}
        topic_last_seen: dict[str, float] = {}
        for ts in topic_stats:
            topic_freq[ts["name"]] = ts.get("frequency", 0.0)
            topic_last_seen[ts["name"]] = ts.get("last_received", 0.0)

        for rule in self._rules:
            # Check cooldown
            last = self._last_triggered.get(rule.name, 0.0)
            if now - last < rule.cooldown:
                results.append(RuleResult(rule=rule, triggered=False, message="cooldown"))
                continue

            try:
                triggered, value, msg = self._eval_condition(
                    rule.condition, system_metrics, topic_freq, topic_last_seen, now
                )
            except Exception as e:
                logger.error(f"Rule '{rule.name}' evaluation error: {e}")
                results.append(RuleResult(rule=rule, triggered=False, message=f"error: {e}"))
                continue

            result = RuleResult(rule=rule, triggered=triggered, value=value, message=msg)
            results.append(result)

            if triggered:
                self._last_triggered[rule.name] = now
                description = f"Rule '{rule.name}' triggered: {msg}"
                logger.warning(description)

                if rule.action == "trigger_blackbox":
                    for cb in self._trigger_callbacks:
                        cb(rule.name, rule.severity, description)
                for cb in self._alert_callbacks:
                    cb(rule.name, rule.severity, description)

        return results

    def _eval_condition(
        self,
        condition: str,
        system_metrics: dict[str, float],
        topic_freq: dict[str, float],
        topic_last_seen: dict[str, float],
        now: float,
    ) -> tuple[bool, float | None, str]:
        """Evaluate a single condition string.

        Returns (triggered, value, description).
        """
        condition = condition.strip()

        # Pattern: system.<metric> <op> <value>
        m = re.match(r"system\.(\w+)\s*([><=!]+)\s*([\d.]+)", condition)
        if m:
            metric_name, op, threshold_str = m.groups()
            threshold = float(threshold_str)
            value = system_metrics.get(metric_name, 0.0)
            triggered = _compare(value, op, threshold)
            return triggered, value, f"system.{metric_name}={value:.1f} {op} {threshold}"

        # Pattern: topic.frequency('<name>') <op> <value>
        m = re.match(r"topic\.frequency\(['\"](.+?)['\"]\)\s*([><=!]+)\s*([\d.]+)", condition)
        if m:
            topic_name, op, threshold_str = m.groups()
            threshold = float(threshold_str)
            value = topic_freq.get(topic_name, 0.0)
            triggered = _compare(value, op, threshold)
            return triggered, value, f"topic.frequency('{topic_name}')={value:.1f} {op} {threshold}"

        # Pattern: topic.last_seen('<name>') > <seconds>
        m = re.match(r"topic\.last_seen\(['\"](.+?)['\"]\)\s*>\s*([\d.]+)", condition)
        if m:
            topic_name, threshold_str = m.groups()
            threshold = float(threshold_str)
            last = topic_last_seen.get(topic_name, 0.0)
            age = now - last if last > 0 else float("inf")
            triggered = age > threshold
            return triggered, age, f"topic.last_seen('{topic_name}') age={age:.1f}s > {threshold}s"

        raise ValueError(f"Cannot parse condition: {condition}")


def _compare(value: float, op: str, threshold: float) -> bool:
    """Evaluate a comparison."""
    if op == ">":
        return value > threshold
    elif op == ">=":
        return value >= threshold
    elif op == "<":
        return value < threshold
    elif op == "<=":
        return value <= threshold
    elif op in ("==", "="):
        return abs(value - threshold) < 1e-9
    elif op in ("!=", "<>"):
        return abs(value - threshold) >= 1e-9
    else:
        raise ValueError(f"Unknown operator: {op}")
