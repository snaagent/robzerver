"""Robzerver CLI entry point."""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys
import webbrowser

from robzerver import __version__


BANNER = r"""
  ____       _
 |  _ \ ___ | |__ _______ _ ____   _____ _ __
 | |_) / _ \| '_ \_  / _ \ '__\ \ / / _ \ '__|
 |  _ < (_) | |_) / /  __/ |   \ V /  __/ |
 |_| \_\___/|_.__/___\___|_|    \_/ \___|_|
"""


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="robzerver",
        description="Robzerver — Observability & Diagnostics for Robots",
    )
    parser.add_argument(
        "-c", "--config",
        help="Path to config file (default: ./robzerver.yaml)",
    )
    parser.add_argument(
        "-p", "--port",
        type=int,
        help="Dashboard port (default: 8080)",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Don't auto-open browser",
    )
    parser.add_argument(
        "--no-ros2",
        action="store_true",
        help="Disable ROS2 collector (system metrics only)",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable debug logging",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"Robzerver {__version__}",
    )

    args = parser.parse_args()

    # Setup logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    print(BANNER)
    print(f"  v{__version__}  |  Observability & Diagnostics for Robots")
    print()

    # Load config
    from robzerver.config import load_config

    config = load_config(args.config)

    # Apply CLI overrides
    if args.port:
        config.server.port = args.port
    if args.no_browser:
        config.server.open_browser = False
    if args.no_ros2:
        config.collectors.ros2.enabled = False

    # Create and run agent
    from robzerver.agent import Agent

    agent = Agent(config)

    # Open browser
    if config.server.open_browser:
        import threading

        def open_browser():
            import time
            time.sleep(1.5)
            webbrowser.open(f"http://localhost:{config.server.port}")

        threading.Thread(target=open_browser, daemon=True).start()

    # Run
    try:
        asyncio.run(agent.run())
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        agent.shutdown()


if __name__ == "__main__":
    main()
