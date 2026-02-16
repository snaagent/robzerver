"""FastAPI web server for Robzerver dashboard."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

if TYPE_CHECKING:
    from robzerver.blackbox.recorder import BlackboxRecorder
    from robzerver.collectors.ros2_collector import ROS2Collector
    from robzerver.collectors.system import SystemCollector
    from robzerver.store.db import Store

logger = logging.getLogger(__name__)

DASHBOARD_DIR = Path(__file__).parent.parent.parent / "dashboard" / "dist"


def create_app(
    store: Store,
    system_collector: SystemCollector,
    ros2_collector: ROS2Collector,
    blackbox: BlackboxRecorder,
) -> FastAPI:
    app = FastAPI(title="Robzerver", version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Store references
    app.state.store = store
    app.state.system_collector = system_collector
    app.state.ros2_collector = ros2_collector
    app.state.blackbox = blackbox

    # Connected WebSocket clients
    ws_clients: set[WebSocket] = set()

    # --- REST API ---

    @app.get("/api/status")
    async def get_status():
        return {
            "version": "0.1.0",
            "uptime": time.time() - app.state._start_time,
            "ros2_available": ros2_collector.available,
            "blackbox": blackbox.get_status(),
        }

    @app.get("/api/metrics/latest")
    async def get_latest_metrics():
        return store.get_latest_metrics()

    @app.get("/api/metrics/history")
    async def get_metric_history(name: str, since: float | None = None, limit: int = 500):
        if since is None:
            since = time.time() - 300  # last 5 minutes
        return store.query_metrics(name=name, since=since, limit=limit)

    @app.get("/api/topics")
    async def get_topics():
        return {
            "ros2_topics": ros2_collector.get_topic_stats(),
            "db_topics": store.get_topic_stats(),
        }

    @app.get("/api/events")
    async def get_events(severity: str | None = None, limit: int = 100):
        return store.query_events(severity=severity, limit=limit)

    @app.get("/api/incidents")
    async def get_incidents(limit: int = 50):
        return store.query_incidents(limit=limit)

    @app.post("/api/blackbox/trigger")
    async def trigger_blackbox(description: str = "Manual trigger from dashboard"):
        incident_id = blackbox.trigger(
            rule_name="manual",
            severity="info",
            description=description,
        )
        if incident_id:
            return {"incident_id": incident_id, "status": "triggered"}
        return {"status": "already_recording"}

    @app.post("/api/blackbox/save")
    async def force_save_blackbox():
        incident_id = blackbox.force_save()
        return {"incident_id": incident_id, "status": "saved"}

    # --- WebSocket ---

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket):
        await ws.accept()
        ws_clients.add(ws)
        logger.info(f"WebSocket client connected. Total: {len(ws_clients)}")
        try:
            while True:
                # Send periodic updates
                data = {
                    "type": "update",
                    "timestamp": time.time(),
                    "metrics": store.get_latest_metrics(),
                    "topics": ros2_collector.get_topic_stats(),
                    "blackbox": blackbox.get_status(),
                }
                await ws.send_json(data)
                await asyncio.sleep(1.0)
        except WebSocketDisconnect:
            pass
        except Exception as e:
            logger.debug(f"WebSocket error: {e}")
        finally:
            ws_clients.discard(ws)
            logger.info(f"WebSocket client disconnected. Total: {len(ws_clients)}")

    # --- Dashboard Static Files ---

    if DASHBOARD_DIR.exists():
        app.mount("/assets", StaticFiles(directory=DASHBOARD_DIR / "assets"), name="assets")

        @app.get("/")
        async def serve_dashboard():
            return FileResponse(DASHBOARD_DIR / "index.html")

        @app.get("/{path:path}")
        async def serve_spa(path: str):
            file_path = DASHBOARD_DIR / path
            if file_path.exists() and file_path.is_file():
                return FileResponse(file_path)
            return FileResponse(DASHBOARD_DIR / "index.html")
    else:
        @app.get("/")
        async def serve_placeholder():
            return HTMLResponse(_PLACEHOLDER_HTML)

    app.state._start_time = time.time()
    return app


_PLACEHOLDER_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Robzerver</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            background: #0a0a0a; color: #e0e0e0;
            display: flex; flex-direction: column; align-items: center;
            justify-content: center; min-height: 100vh; padding: 24px;
        }
        .logo { font-size: 2.5rem; font-weight: 700; margin-bottom: 8px; }
        .logo span { color: #22c55e; }
        .subtitle { color: #888; font-size: 1.1rem; margin-bottom: 40px; }
        .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
                gap: 16px; width: 100%; max-width: 900px; }
        .card {
            background: #141414; border: 1px solid #222; border-radius: 12px;
            padding: 24px; transition: border-color 0.2s;
        }
        .card:hover { border-color: #22c55e; }
        .card h3 { font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.05em;
                   color: #22c55e; margin-bottom: 12px; }
        .card .value { font-size: 2rem; font-weight: 600; }
        .card .label { font-size: 0.85rem; color: #666; margin-top: 4px; }
        .status { display: flex; align-items: center; gap: 8px; margin-top: 32px; }
        .dot { width: 8px; height: 8px; border-radius: 50%; background: #22c55e;
              animation: pulse 2s infinite; }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.4; } }
        .endpoints { margin-top: 40px; background: #141414; border-radius: 12px;
                    padding: 24px; border: 1px solid #222; width: 100%; max-width: 900px; }
        .endpoints h3 { color: #22c55e; font-size: 0.85rem; text-transform: uppercase;
                       letter-spacing: 0.05em; margin-bottom: 16px; }
        .endpoint { font-family: monospace; font-size: 0.9rem; padding: 6px 0;
                   border-bottom: 1px solid #1a1a1a; }
        .endpoint:last-child { border-bottom: none; }
        .method { color: #22c55e; font-weight: 600; display: inline-block; width: 50px; }
        a { color: #22c55e; text-decoration: none; }
        a:hover { text-decoration: underline; }
    </style>
</head>
<body>
    <div class="logo">Rob<span>zerver</span></div>
    <p class="subtitle">Observability & Diagnostics for Robots</p>

    <div class="grid" id="metrics">
        <div class="card">
            <h3>System</h3>
            <div class="value" id="cpu">--</div>
            <div class="label">CPU Usage</div>
        </div>
        <div class="card">
            <h3>Memory</h3>
            <div class="value" id="mem">--</div>
            <div class="label">RAM Usage</div>
        </div>
        <div class="card">
            <h3>Blackbox</h3>
            <div class="value" id="bb">--</div>
            <div class="label">Buffer Messages</div>
        </div>
        <div class="card">
            <h3>ROS2 Topics</h3>
            <div class="value" id="topics">--</div>
            <div class="label">Discovered</div>
        </div>
    </div>

    <div class="status">
        <div class="dot"></div>
        <span id="status-text">Connecting...</span>
    </div>

    <div class="endpoints">
        <h3>API Endpoints</h3>
        <div class="endpoint"><span class="method">GET</span> <a href="/api/status">/api/status</a> — Agent status</div>
        <div class="endpoint"><span class="method">GET</span> <a href="/api/metrics/latest">/api/metrics/latest</a> — Latest metrics</div>
        <div class="endpoint"><span class="method">GET</span> <a href="/api/topics">/api/topics</a> — ROS2 topics</div>
        <div class="endpoint"><span class="method">GET</span> <a href="/api/events">/api/events</a> — Events log</div>
        <div class="endpoint"><span class="method">GET</span> <a href="/api/incidents">/api/incidents</a> — Incidents</div>
        <div class="endpoint"><span class="method">POST</span> /api/blackbox/trigger — Trigger blackbox save</div>
        <div class="endpoint"><span class="method">WS</span> ws://localhost:8080/ws — Real-time WebSocket</div>
    </div>

    <script>
        const ws = new WebSocket(`ws://${location.host}/ws`);
        ws.onopen = () => {
            document.getElementById('status-text').textContent = 'Connected — Live';
        };
        ws.onmessage = (event) => {
            const data = JSON.parse(event.data);
            if (data.metrics) {
                const cpu = data.metrics['cpu_percent'];
                const mem = data.metrics['memory_percent'];
                if (cpu) document.getElementById('cpu').textContent = cpu.value.toFixed(1) + '%';
                if (mem) document.getElementById('mem').textContent = mem.value.toFixed(1) + '%';
            }
            if (data.blackbox) {
                document.getElementById('bb').textContent = data.blackbox.buffer_messages;
            }
            if (data.topics) {
                document.getElementById('topics').textContent = data.topics.length;
            }
        };
        ws.onclose = () => {
            document.getElementById('status-text').textContent = 'Disconnected';
            document.querySelector('.dot').style.background = '#ef4444';
        };
    </script>
</body>
</html>"""
