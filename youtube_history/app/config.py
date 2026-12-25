"""Add-on configuration: options from /data/options.json (Supervisor)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .keywords import DEFAULT_EXCLUDE_KEYWORDS, DEFAULT_SENSITIVE_KEYWORDS

DATA_DIR = Path(os.environ.get("YTH_DATA_DIR", "/data"))


@dataclass
class Config:
    poll_minutes: int = 10
    # "HH:MM-HH:MM=minutes" lines; empty = fixed poll_minutes.
    poll_schedule: list[str] = field(default_factory=list)
    poll_schedule_enabled: bool = True
    history_depth: int = 200
    sensitive_alert_enabled: bool = True
    sensitive_keywords: list[str] = field(
        default_factory=lambda: list(DEFAULT_SENSITIVE_KEYWORDS)
    )
    exclude_keywords: list[str] = field(
        default_factory=lambda: list(DEFAULT_EXCLUDE_KEYWORDS)
    )
    # Optional auto-login for the DEDICATED account (manual trigger
    # only). Stored in add-on options on HAOS; never logged/returned.
    google_email: str = ""
    google_password: str = ""
    google_totp_secret: str = ""
    data_dir: Path = DATA_DIR
    listen_host: str = "0.0.0.0"
    listen_port: int = 8099
    timezone: str = "Asia/Saigon"

    @property
    def profile_dir(self) -> Path:
        return self.data_dir / "profile"

    @property
    def cookies_file(self) -> Path:
        return self.data_dir / "cookies.txt"

    @property
    def db_file(self) -> Path:
        return self.data_dir / "stats.db"

    @property
    def snapshots_dir(self) -> Path:
        return self.data_dir / "snapshots"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.profile_dir, self.snapshots_dir):
            d.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.profile_dir, 0o700)
        except OSError:
            pass


def load_config() -> Config:
    cfg = Config()
    options_file = cfg.data_dir / "options.json"
    try:
        opts = json.loads(options_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        opts = {}
    if isinstance(opts, dict):
        try:
            cfg.poll_minutes = max(5, min(1440, int(opts.get("poll_minutes", cfg.poll_minutes))))
        except (TypeError, ValueError):
            pass
        try:
            cfg.history_depth = max(10, min(500, int(opts.get("history_depth", cfg.history_depth))))
        except (TypeError, ValueError):
            pass
        if isinstance(opts.get("poll_schedule_enabled"), bool):
            cfg.poll_schedule_enabled = opts["poll_schedule_enabled"]
        if isinstance(opts.get("sensitive_alert_enabled"), bool):
            cfg.sensitive_alert_enabled = opts["sensitive_alert_enabled"]
        if isinstance(opts.get("poll_schedule"), list):
            cfg.poll_schedule = [
                str(v).strip() for v in opts["poll_schedule"] if str(v).strip()
            ]
        for key in ("google_email", "google_password", "google_totp_secret"):
            if isinstance(opts.get(key), str):
                setattr(cfg, key, opts[key].strip())
        for key in ("sensitive_keywords", "exclude_keywords"):
            value = opts.get(key)
            if isinstance(value, list):
                # Respect an explicitly emptied list; only fall back to
                # presets when the option is absent (pre-0.2.0 installs).
                setattr(cfg, key, [str(v).strip() for v in value if str(v).strip()])
    cfg.ensure_dirs()
    return cfg
