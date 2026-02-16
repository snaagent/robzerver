"""ROS2 topic collector with auto-discovery.

Works gracefully when rclpy is not available (e.g., development/testing without ROS2).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from typing import Any, Callable

logger = logging.getLogger(__name__)

# Try to import ROS2
try:
    import rclpy
    from rclpy.node import Node
    from rclpy.qos import (
        QoSProfile,
        QoSReliabilityPolicy,
        QoSHistoryPolicy,
        QoSDurabilityPolicy,
    )
    from rosidl_runtime_py.utilities import get_message

    ROS2_AVAILABLE = True
except ImportError:
    ROS2_AVAILABLE = False
    logger.info("ROS2 (rclpy) not available. Running in system-only mode.")


class TopicInfo:
    """Tracks per-topic statistics."""

    def __init__(self, name: str, msg_type: str):
        self.name = name
        self.msg_type = msg_type
        self.message_count: int = 0
        self.last_received: float = 0.0
        self._timestamps: list[float] = []
        self._window_size = 50  # last N messages for frequency calc

    @property
    def frequency(self) -> float:
        if len(self._timestamps) < 2:
            return 0.0
        dt = self._timestamps[-1] - self._timestamps[0]
        if dt <= 0:
            return 0.0
        return (len(self._timestamps) - 1) / dt

    def record_message(self, timestamp: float) -> None:
        self.message_count += 1
        self.last_received = timestamp
        self._timestamps.append(timestamp)
        if len(self._timestamps) > self._window_size:
            self._timestamps = self._timestamps[-self._window_size:]


class ROS2Collector:
    """Collects data from ROS2 topics.

    If ROS2 is not available, operates in stub mode providing no data.
    """

    def __init__(
        self,
        auto_discover: bool = True,
        topics: list[str] | None = None,
        diagnostics_topic: str = "/diagnostics",
    ):
        self.auto_discover = auto_discover
        self._configured_topics = topics or []
        self._diagnostics_topic = diagnostics_topic
        self._topic_info: dict[str, TopicInfo] = {}
        self._running = False
        self._node: Any = None

        # Callbacks
        self._metric_callbacks: list = []
        self._event_callbacks: list = []
        self._message_callbacks: list = []  # for blackbox: (topic, timestamp, raw_data)

    @property
    def available(self) -> bool:
        return ROS2_AVAILABLE

    def on_metric(self, callback: Callable) -> None:
        self._metric_callbacks.append(callback)

    def on_event(self, callback: Callable) -> None:
        self._event_callbacks.append(callback)

    def on_message(self, callback: Callable) -> None:
        """Register callback for raw messages: callback(topic, timestamp, data)."""
        self._message_callbacks.append(callback)

    def get_topic_stats(self) -> list[dict]:
        """Return current topic statistics."""
        return [
            {
                "name": info.name,
                "msg_type": info.msg_type,
                "frequency": round(info.frequency, 2),
                "message_count": info.message_count,
                "last_received": info.last_received,
            }
            for info in self._topic_info.values()
        ]

    async def run(self) -> None:
        """Run the ROS2 collector. No-op if ROS2 not available."""
        if not ROS2_AVAILABLE:
            logger.warning("ROS2 not available. ROS2 collector is disabled.")
            # Stay alive but do nothing
            self._running = True
            while self._running:
                await asyncio.sleep(5.0)
            return

        self._running = True
        try:
            rclpy.init()
            self._node = rclpy.create_node("robzerver_collector")
            logger.info("ROS2 node 'robzerver_collector' started.")

            # Initial discovery
            await self._discover_and_subscribe()

            # Main loop: periodic re-discovery + spin
            while self._running:
                rclpy.spin_once(self._node, timeout_sec=0.1)

                if self.auto_discover:
                    await self._discover_and_subscribe()

                # Emit frequency metrics
                self._emit_frequency_metrics()

                await asyncio.sleep(0.05)  # ~20Hz spin rate

        except Exception as e:
            logger.error(f"ROS2 collector error: {e}")
        finally:
            if self._node:
                self._node.destroy_node()
            try:
                rclpy.shutdown()
            except Exception:
                pass

    async def _discover_and_subscribe(self) -> None:
        """Discover topics and subscribe to new ones."""
        if not self._node:
            return

        topic_names_and_types = self._node.get_topic_names_and_types()
        for topic_name, msg_types in topic_names_and_types:
            if topic_name in self._topic_info:
                continue

            # If we have a configured list and this topic isn't in it, skip
            # (unless it's the diagnostics topic)
            if (
                self._configured_topics
                and topic_name not in self._configured_topics
                and topic_name != self._diagnostics_topic
            ):
                continue

            # Skip internal ROS2 topics
            if topic_name.startswith("/rosout") or topic_name.startswith("/parameter_events"):
                continue

            msg_type_str = msg_types[0] if msg_types else "unknown"

            try:
                msg_class = get_message(msg_type_str)
            except Exception:
                logger.warning(f"Cannot load message type {msg_type_str} for {topic_name}")
                continue

            # Use best-effort QoS for sensor data (more compatible)
            qos = QoSProfile(
                reliability=QoSReliabilityPolicy.BEST_EFFORT,
                history=QoSHistoryPolicy.KEEP_LAST,
                depth=10,
                durability=QoSDurabilityPolicy.VOLATILE,
            )

            info = TopicInfo(topic_name, msg_type_str)
            self._topic_info[topic_name] = info

            self._node.create_subscription(
                msg_class,
                topic_name,
                lambda msg, tn=topic_name: self._on_message(tn, msg),
                qos,
            )
            logger.info(f"Subscribed to {topic_name} [{msg_type_str}]")

    def _on_message(self, topic_name: str, msg: Any) -> None:
        """Handle incoming ROS2 message."""
        now = time.time()
        info = self._topic_info.get(topic_name)
        if info:
            info.record_message(now)

        # Forward to message callbacks (for blackbox recording)
        for cb in self._message_callbacks:
            try:
                cb(topic_name, now, msg)
            except Exception as e:
                logger.error(f"Message callback error: {e}")

        # Handle diagnostics specially
        if topic_name == self._diagnostics_topic:
            self._handle_diagnostics(msg, now)

    def _handle_diagnostics(self, msg: Any, timestamp: float) -> None:
        """Parse /diagnostics messages and emit events."""
        from robzerver.store.db import EventRecord

        try:
            for status in msg.status:
                severity_map = {0: "info", 1: "warning", 2: "error", 3: "warning"}
                severity = severity_map.get(status.level, "info")

                if status.level >= 1:  # WARN or above
                    event = EventRecord(
                        timestamp=timestamp,
                        source="ros2_diagnostics",
                        severity=severity,
                        message=f"[{status.name}] {status.message}",
                        data={
                            "hardware_id": status.hardware_id,
                            "values": {kv.key: kv.value for kv in status.values},
                        },
                    )
                    for cb in self._event_callbacks:
                        cb(event)
        except Exception as e:
            logger.debug(f"Diagnostics parse error: {e}")

    def _emit_frequency_metrics(self) -> None:
        """Emit topic frequency as metrics."""
        from robzerver.store.db import MetricRecord

        now = time.time()
        for info in self._topic_info.values():
            record = MetricRecord(
                timestamp=now,
                source="ros2",
                name=f"topic_hz:{info.name}",
                value=info.frequency,
                labels={"topic": info.name, "msg_type": info.msg_type},
            )
            for cb in self._metric_callbacks:
                cb(record)

    def stop(self) -> None:
        self._running = False
