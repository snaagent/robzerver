"""Robzerver Agent — Main orchestrator.

Connects collectors, blackbox recorder, rule engine, store, and web server.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import time

from robzerver.analyzer.rules import Rule, RuleEngine
from robzerver.blackbox.recorder import BlackboxRecorder
from robzerver.collectors.ros2_collector import ROS2Collector
from robzerver.collectors.system import SystemCollector
from robzerver.config import Config
from robzerver.store.db import EventRecord, IncidentRecord, MetricRecord, Store

logger = logging.getLogger(__name__)


class Agent:
    """Main Robzerver agent that orchestrates all components."""

    def __init__(self, config: Config):
        self.config = config
        self._running = False

        # Initialize components
        self.store = Store()

        self.system_collector = SystemCollector(
            interval=config.collectors.system.interval,
        )

        self.ros2_collector = ROS2Collector(
            auto_discover=config.collectors.ros2.auto_discover,
            topics=config.collectors.ros2.topics or None,
            diagnostics_topic=config.collectors.ros2.diagnostics_topic,
        )

        self.blackbox = BlackboxRecorder(
            buffer_duration=config.blackbox.buffer_duration,
            post_duration=config.blackbox.post_duration,
            output_dir=config.blackbox.output_dir,
            topics=config.blackbox.topics or None,
            max_file_size_mb=config.blackbox.max_file_size_mb,
        )

        self.rule_engine = RuleEngine()

        # Wire up components
        self._wire()

    def _wire(self) -> None:
        """Connect callbacks between components."""
        # System metrics → store
        self.system_collector.on_metric(self.store.write_metric)

        # ROS2 metrics → store
        self.ros2_collector.on_metric(self.store.write_metric)

        # ROS2 events → store
        self.ros2_collector.on_event(self.store.write_event)

        # ROS2 messages → blackbox
        self.ros2_collector.on_message(self.blackbox.record_message)

        # System metrics → blackbox (as synthetic messages)
        def system_to_blackbox(record: MetricRecord) -> None:
            self.blackbox.record_message(
                topic=f"__system__/{record.name}",
                timestamp=record.timestamp,
                msg={"name": record.name, "value": record.value},
            )
        self.system_collector.on_metric(system_to_blackbox)

        # Rule engine → blackbox trigger
        def rule_trigger(rule_name: str, severity: str, description: str) -> None:
            incident_id = self.blackbox.trigger(rule_name, severity, description)
            if incident_id:
                self.store.write_event(EventRecord(
                    timestamp=time.time(),
                    source="rule_engine",
                    severity=severity,
                    message=description,
                    data={"incident_id": incident_id, "rule": rule_name},
                ))
        self.rule_engine.on_trigger(rule_trigger)

        # Blackbox incident → store
        def incident_saved(incident_id: str, mcap_path: str, trigger_info: dict) -> None:
            self.store.write_incident(IncidentRecord(
                id=incident_id,
                timestamp=trigger_info.get("trigger_time", time.time()),
                trigger_rule=trigger_info.get("rule_name", "unknown"),
                severity=trigger_info.get("severity", "info"),
                description=trigger_info.get("description", ""),
                mcap_path=mcap_path,
            ))
        self.blackbox.on_incident_saved(incident_saved)

        # Load rules from config
        for rule_cfg in self.config.rules:
            self.rule_engine.add_rule(Rule(
                name=rule_cfg.name,
                condition=rule_cfg.condition,
                action=rule_cfg.action,
                severity=rule_cfg.severity,
            ))

    async def _rule_evaluation_loop(self) -> None:
        """Periodically evaluate rules against current state."""
        while self._running:
            try:
                # Get current system metrics as flat dict
                latest = self.store.get_latest_metrics()
                system_metrics = {
                    k.replace("system.", ""): v["value"]
                    for k, v in latest.items()
                    if v.get("source") == "system" or k.startswith("cpu") or k.startswith("mem") or k.startswith("disk") or k.startswith("load") or k.startswith("swap")
                }

                topic_stats = self.ros2_collector.get_topic_stats()
                self.rule_engine.evaluate(system_metrics, topic_stats)
            except Exception as e:
                logger.error(f"Rule evaluation error: {e}")

            await asyncio.sleep(5.0)

    async def _maintenance_loop(self) -> None:
        """Periodic maintenance: prune old data, update topic stats."""
        while self._running:
            try:
                # Prune data older than 24 hours
                pruned = self.store.prune_old_data()
                if pruned > 0:
                    logger.debug(f"Pruned {pruned} old records")

                # Update topic stats in store
                for ts in self.ros2_collector.get_topic_stats():
                    self.store.update_topic_stats(
                        ts["name"], ts["msg_type"], ts["frequency"]
                    )
            except Exception as e:
                logger.error(f"Maintenance error: {e}")

            await asyncio.sleep(30.0)

    async def run(self) -> None:
        """Start all agent components."""
        self._running = True
        self.store.open()

        logger.info("Robzerver Agent starting...")
        logger.info(f"  System collector: interval={self.config.collectors.system.interval}s")
        logger.info(f"  ROS2 collector: {'enabled' if self.config.collectors.ros2.enabled else 'disabled'}")
        logger.info(f"  Blackbox: buffer={self.config.blackbox.buffer_duration}s + post={self.config.blackbox.post_duration}s")
        logger.info(f"  Rules: {len(self.config.rules)} configured")

        # Record start event
        self.store.write_event(EventRecord(
            timestamp=time.time(),
            source="agent",
            severity="info",
            message="Robzerver Agent started",
        ))

        # Start all components as tasks
        tasks = []

        if self.config.collectors.system.enabled:
            tasks.append(asyncio.create_task(self.system_collector.run()))

        if self.config.collectors.ros2.enabled:
            tasks.append(asyncio.create_task(self.ros2_collector.run()))

        tasks.append(asyncio.create_task(self._rule_evaluation_loop()))
        tasks.append(asyncio.create_task(self._maintenance_loop()))

        # Start web server
        from robzerver.server.app import create_app

        import uvicorn

        app = create_app(self.store, self.system_collector, self.ros2_collector, self.blackbox)

        server_config = uvicorn.Config(
            app,
            host=self.config.server.host,
            port=self.config.server.port,
            log_level="warning",
        )
        server = uvicorn.Server(server_config)
        server.install_signal_handlers = lambda: None  # We handle signals ourselves
        tasks.append(asyncio.create_task(server.serve()))

        logger.info(f"Dashboard: http://localhost:{self.config.server.port}")

        # Wait for shutdown
        try:
            await asyncio.gather(*tasks)
        except (asyncio.CancelledError, SystemExit):
            pass

    def shutdown(self) -> None:
        """Graceful shutdown."""
        logger.info("Robzerver Agent shutting down...")
        self._running = False
        self.system_collector.stop()
        self.ros2_collector.stop()
        self.store.close()
