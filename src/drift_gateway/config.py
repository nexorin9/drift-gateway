"""drift_gateway configuration module.

Loads configuration from environment variables and config.toml.
Priority: environment variables > config.toml > defaults.
"""

import os
from pathlib import Path
from typing import Optional
import toml


class Config:
    """Global configuration object for drift_gateway."""

    def __init__(self):
        self.CATALOG_URL: str = os.getenv("CATALOG_URL", "")
        self.HIS_SNAPSHOT_PATH: str = os.getenv("HIS_SNAPSHOT_PATH", "")
        self.LIS_MAPPING_PATH: str = os.getenv("LIS_MAPPING_PATH", "")
        self.DB_PATH: str = os.getenv("DB_PATH", "data/drift_gateway.db")
        self.DRIFT_THRESHOLD: float = 0.05
        self.API_KEY: str = os.getenv("API_KEY", "")
        self.HOST: str = os.getenv("HOST", "0.0.0.0")
        self.PORT: int = int(os.getenv("PORT", "8000"))

        self.ALERT_COOLDOWN_SECONDS: int = 300
        self.LINEAGE_RETENTION_DAYS: int = 365
        self.COEXISTENCE_BUFFER_DAYS: int = 30
        self.SNAPSHOT_RETENTION_DAYS: int = 365

        self.RATE_LIMIT_ENABLED: bool = False
        self.RATE_LIMIT_REQUESTS_PER_MINUTE: int = 60

        self._config_toml_path: Optional[Path] = None

    def load_from_toml(self, path: Path) -> None:
        """Load additional config from a TOML file."""
        if not path.exists():
            return
        with open(path, encoding="utf-8") as f:
            data = toml.load(f)
        self.DRIFT_THRESHOLD = data.get("drift_threshold", self.DRIFT_THRESHOLD)
        self.ALERT_COOLDOWN_SECONDS = data.get("alert_cooldown_seconds", self.ALERT_COOLDOWN_SECONDS)
        self.LINEAGE_RETENTION_DAYS = data.get("lineage_retention_days", self.LINEAGE_RETENTION_DAYS)
        self.COEXISTENCE_BUFFER_DAYS = data.get("coexistence_buffer_days", self.COEXISTENCE_BUFFER_DAYS)
        self.SNAPSHOT_RETENTION_DAYS = data.get("snapshot_retention_days", self.SNAPSHOT_RETENTION_DAYS)
        self._config_toml_path = path


def _find_config_toml() -> Optional[Path]:
    """Search for config.toml in project root or current directory."""
    candidates = [
        Path("config.toml"),
        Path(__file__).parent.parent.parent.parent / "config.toml",
        Path.cwd() / "config.toml",
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def _load_config() -> Config:
    """Load configuration with priority: env > config.toml > defaults."""
    config = Config()

    toml_path = os.getenv("CONFIG_TOML_PATH")
    if toml_path:
        p = Path(toml_path)
    else:
        p = _find_config_toml()

    if p and p.exists():
        config.load_from_toml(p)

    if os.getenv("DRIFT_THRESHOLD"):
        config.DRIFT_THRESHOLD = float(os.getenv("DRIFT_THRESHOLD"))
    if os.getenv("ALERT_COOLDOWN_SECONDS"):
        config.ALERT_COOLDOWN_SECONDS = int(os.getenv("ALERT_COOLDOWN_SECONDS"))
    if os.getenv("LINEAGE_RETENTION_DAYS"):
        config.LINEAGE_RETENTION_DAYS = int(os.getenv("LINEAGE_RETENTION_DAYS"))
    if os.getenv("COEXISTENCE_BUFFER_DAYS"):
        config.COEXISTENCE_BUFFER_DAYS = int(os.getenv("COEXISTENCE_BUFFER_DAYS"))
    if os.getenv("SNAPSHOT_RETENTION_DAYS"):
        config.SNAPSHOT_RETENTION_DAYS = int(os.getenv("SNAPSHOT_RETENTION_DAYS"))

    return config


CONFIG: Config = _load_config()


def validate_config(cfg: Config = None) -> list[str]:
    """Validate configuration at startup. Returns list of error messages."""
    if cfg is None:
        cfg = CONFIG
    errors = []

    db_path = Path(cfg.DB_PATH)
    db_dir = db_path.parent
    if not db_dir.exists():
        errors.append(f"DB_PATH directory does not exist: {db_dir}")
    elif not os.access(db_dir, os.W_OK):
        errors.append(f"DB_PATH directory is not writable: {db_dir}")

    if cfg.PORT < 1 or cfg.PORT > 65535:
        errors.append(f"PORT must be between 1 and 65535, got {cfg.PORT}")

    if cfg.DRIFT_THRESHOLD < 0 or cfg.DRIFT_THRESHOLD > 1:
        errors.append(f"DRIFT_THRESHOLD must be between 0 and 1, got {cfg.DRIFT_THRESHOLD}")

    if cfg.ALERT_COOLDOWN_SECONDS < 0:
        errors.append(f"ALERT_COOLDOWN_SECONDS must be non-negative, got {cfg.ALERT_COOLDOWN_SECONDS}")

    if cfg.LINEAGE_RETENTION_DAYS < 1:
        errors.append(f"LINEAGE_RETENTION_DAYS must be positive, got {cfg.LINEAGE_RETENTION_DAYS}")

    return errors