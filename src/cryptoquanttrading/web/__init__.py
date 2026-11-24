"""Web workstation package (FastAPI backend + static frontend serving)."""

from cryptoquanttrading.web.app import create_app
from cryptoquanttrading.web.server import launch_web_ui, run_web_smoke, validate_bind_host

__all__ = ["create_app", "launch_web_ui", "run_web_smoke", "validate_bind_host"]
