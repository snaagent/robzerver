"""Blackbox recorder with ring buffer.

Maintains a rolling buffer of the last N seconds of data.
On trigger, saves pre-trigger + post-trigger data as an MCAP incident file.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

try:
    from mcap.writer import Writer as McapWriter

    MCAP_AVAILABLE = True
except ImportError:
    MCAP_AVAILABLE = False
    logger.warning("mcap package not available. Blackbox will save JSON fallback.")


@dataclass
class BufferEntry:
    """A single entry in the ring buffer."""
    timestamp: float
    topic: str
    data: dict[str, Any]  # serialized message data


class RingBuffer:
    """Time-based ring buffer that keeps data for a configurable duration."""

    def __init__(self, duration_seconds: float = 60.0):
        self.duration = duration_seconds
        self._buffer: deque[BufferEntry] = deque()

    def append(self, entry: BufferEntry) -> None:
        self._buffer.append(entry)
        self._prune()

    def _prune(self) -> None:
        """Remove entries older than the buffer duration."""
        if not self._buffer:
            return
        cutoff = time.time() - self.duration
        while self._buffer and self._buffer[0].timestamp < cutoff:
            self._buffer.popleft()

    def get_all(self) -> list[BufferEntry]:
        """Get all entries in the buffer."""
        self._prune()
        return list(self._buffer)

    @property
    def size(self) -> int:
        return len(self._buffer)

    @property
    def time_span(self) -> float:
        """Time span in seconds covered by the buffer."""
        if len(self._buffer) < 2:
            return 0.0
        return self._buffer[-1].timestamp - self._buffer[0].timestamp


def _serialize_ros2_msg(msg: Any) -> dict:
    """Serialize a ROS2 message to a dict. Handles common types."""
    try:
        # rclpy messages have __slots__ and get_fields_and_field_types
        if hasattr(msg, "get_fields_and_field_types"):
            result = {}
            for field_name in msg.get_fields_and_field_types():
                value = getattr(msg, field_name, None)
                if hasattr(value, "get_fields_and_field_types"):
                    result[field_name] = _serialize_ros2_msg(value)
                elif isinstance(value, (list, tuple)):
                    result[field_name] = [
                        _serialize_ros2_msg(v) if hasattr(v, "get_fields_and_field_types") else v
                        for v in value
                    ]
                elif isinstance(value, bytes):
                    result[field_name] = f"<bytes:{len(value)}>"
                else:
                    result[field_name] = value
            return result
    except Exception:
        pass

    # Fallback: try str repr
    return {"_raw": str(msg)}


class BlackboxRecorder:
    """Rolling blackbox recorder for robot incidents."""

    def __init__(
        self,
        buffer_duration: int = 60,
        post_duration: int = 60,
        output_dir: str = "./robzerver_incidents",
        topics: list[str] | None = None,
        max_file_size_mb: int = 500,
    ):
        self.buffer_duration = buffer_duration
        self.post_duration = post_duration
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._filter_topics = set(topics) if topics else None
        self.max_file_size_mb = max_file_size_mb

        self._ring_buffer = RingBuffer(duration_seconds=buffer_duration)
        self._recording_post: bool = False
        self._post_buffer: list[BufferEntry] = []
        self._post_start_time: float = 0.0
        self._trigger_info: dict = {}

        # Stats
        self.total_messages_buffered: int = 0
        self.total_incidents_saved: int = 0

        # Callbacks
        self._incident_callbacks: list = []

    def on_incident_saved(self, callback) -> None:
        """Register callback: callback(incident_id, mcap_path, trigger_info)."""
        self._incident_callbacks.append(callback)

    def record_message(self, topic: str, timestamp: float, msg: Any) -> None:
        """Called for each incoming message. Adds to ring buffer."""
        # Filter topics if configured
        if self._filter_topics and topic not in self._filter_topics:
            return

        data = _serialize_ros2_msg(msg) if not isinstance(msg, dict) else msg
        entry = BufferEntry(timestamp=timestamp, topic=topic, data=data)

        if self._recording_post:
            self._post_buffer.append(entry)
            # Check if post-recording is done
            if time.time() - self._post_start_time >= self.post_duration:
                self._save_incident()
        else:
            self._ring_buffer.append(entry)

        self.total_messages_buffered += 1

    def trigger(self, rule_name: str = "manual", severity: str = "warning", description: str = "") -> str | None:
        """Trigger a blackbox save.

        Returns incident_id if triggered, None if already recording.
        """
        if self._recording_post:
            logger.warning("Already recording post-trigger data. Ignoring trigger.")
            return None

        incident_id = f"inc_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        self._trigger_info = {
            "incident_id": incident_id,
            "trigger_time": time.time(),
            "rule_name": rule_name,
            "severity": severity,
            "description": description,
        }

        if self.post_duration > 0:
            # Start post-trigger recording
            self._recording_post = True
            self._post_start_time = time.time()
            self._post_buffer = []
            logger.info(
                f"Blackbox triggered by '{rule_name}'. "
                f"Recording {self.post_duration}s of post-trigger data..."
            )
        else:
            # No post-recording, save immediately
            self._save_incident()

        return incident_id

    def force_save(self) -> str | None:
        """Force save current buffer without post-recording."""
        if self._recording_post:
            # Save what we have
            self._save_incident()
            return self._trigger_info.get("incident_id")

        incident_id = f"inc_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        self._trigger_info = {
            "incident_id": incident_id,
            "trigger_time": time.time(),
            "rule_name": "manual_force",
            "severity": "info",
            "description": "Manual force save",
        }
        self._post_buffer = []
        self._save_incident()
        return incident_id

    def _save_incident(self) -> None:
        """Save pre + post buffer to file."""
        self._recording_post = False
        incident_id = self._trigger_info.get("incident_id", "unknown")

        pre_entries = self._ring_buffer.get_all()
        post_entries = self._post_buffer
        all_entries = pre_entries + post_entries

        if not all_entries:
            logger.warning("No data to save for incident.")
            return

        if MCAP_AVAILABLE:
            filepath = self._save_mcap(incident_id, all_entries)
        else:
            filepath = self._save_json(incident_id, all_entries)

        self.total_incidents_saved += 1
        self._post_buffer = []

        logger.info(
            f"Incident {incident_id} saved: {filepath} "
            f"({len(pre_entries)} pre + {len(post_entries)} post = {len(all_entries)} messages)"
        )

        # Notify callbacks
        for cb in self._incident_callbacks:
            try:
                cb(incident_id, str(filepath), self._trigger_info)
            except Exception as e:
                logger.error(f"Incident callback error: {e}")

    def _save_mcap(self, incident_id: str, entries: list[BufferEntry]) -> Path:
        """Save entries as MCAP file."""
        filepath = self.output_dir / f"{incident_id}.mcap"

        with open(filepath, "wb") as f:
            writer = McapWriter(f)
            writer.start()

            # Group entries by topic for channel registration
            topic_channels: dict[str, int] = {}
            schema_id = writer.register_schema(
                name="robzerver.json",
                encoding="jsonschema",
                data=json.dumps({"type": "object"}).encode(),
            )

            for entry in entries:
                if entry.topic not in topic_channels:
                    channel_id = writer.register_channel(
                        schema_id=schema_id,
                        topic=entry.topic,
                        message_encoding="json",
                    )
                    topic_channels[entry.topic] = channel_id

                writer.add_message(
                    channel_id=topic_channels[entry.topic],
                    log_time=int(entry.timestamp * 1e9),  # nanoseconds
                    data=json.dumps(entry.data, default=str).encode(),
                    publish_time=int(entry.timestamp * 1e9),
                )

            writer.finish()

        return filepath

    def _save_json(self, incident_id: str, entries: list[BufferEntry]) -> Path:
        """Fallback: save entries as JSON."""
        filepath = self.output_dir / f"{incident_id}.json"

        data = {
            "incident": self._trigger_info,
            "messages": [
                {
                    "timestamp": e.timestamp,
                    "topic": e.topic,
                    "data": e.data,
                }
                for e in entries
            ],
        }

        with open(filepath, "w") as f:
            json.dump(data, f, indent=2, default=str)

        return filepath

    def get_status(self) -> dict:
        """Get current blackbox status."""
        return {
            "buffer_duration": self.buffer_duration,
            "post_duration": self.post_duration,
            "buffer_messages": self._ring_buffer.size,
            "buffer_time_span": round(self._ring_buffer.time_span, 1),
            "recording_post": self._recording_post,
            "total_messages_buffered": self.total_messages_buffered,
            "total_incidents_saved": self.total_incidents_saved,
            "output_dir": str(self.output_dir),
        }
