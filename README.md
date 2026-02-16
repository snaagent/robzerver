# Robzerver

Observability and diagnostics platform for robots. **Datadog for Robots.**

## Quick Start

```bash
pip install robzerver
robzerver
```

Opens a dashboard at `http://localhost:8080` with real-time system metrics, ROS2 topic monitoring, and blackbox incident recording.

## Features

- **Auto-discovery** — Automatically finds and monitors all ROS2 topics
- **Blackbox recorder** — Rolling 60s buffer, saves pre+post incident data as MCAP
- **System metrics** — CPU, RAM, disk, temperature, network
- **Rule-based alerts** — YAML-configured threshold alerts with blackbox triggers
- **Local dashboard** — Real-time web UI served from the robot, no cloud needed
- **Edge-first** — Works offline, zero external dependencies

## Configuration

Create `robzerver.yaml` in your working directory:

```yaml
collectors:
  ros2:
    auto_discover: true
    topics: [/scan, /cmd_vel, /odom]
  system:
    interval: 1.0

blackbox:
  buffer_duration: 60
  post_duration: 60

rules:
  - name: cpu_overload
    condition: "system.cpu_percent > 90"
    action: trigger_blackbox
    severity: critical

server:
  port: 8080
```

Or just run `robzerver` with zero config — sensible defaults are built in.

## License

Apache 2.0
