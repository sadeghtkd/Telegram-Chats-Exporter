"""Load configuration from environment / .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Load .env from project root (cwd or package parent)
_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_ROOT / ".env")
load_dotenv()  # also allow cwd override


@dataclass(frozen=True)
class Config:
    api_id: int
    api_hash: str
    phone: str | None
    session_name: str
    session_dir: Path
    export_dir: Path

    @property
    def session_path(self) -> str:
        self.session_dir.mkdir(parents=True, exist_ok=True)
        return str(self.session_dir / self.session_name)


def load_config() -> Config:
    api_id_raw = os.getenv("TELEGRAM_API_ID", "").strip()
    api_hash = os.getenv("TELEGRAM_API_HASH", "").strip()

    if not api_id_raw or not api_hash:
        raise SystemExit(
            "Missing TELEGRAM_API_ID / TELEGRAM_API_HASH.\n"
            "1. Create an app at https://my.telegram.org\n"
            "2. Copy .env.example → .env and fill in your credentials."
        )

    try:
        api_id = int(api_id_raw)
    except ValueError as exc:
        raise SystemExit(f"TELEGRAM_API_ID must be an integer, got: {api_id_raw!r}") from exc

    phone = os.getenv("TELEGRAM_PHONE", "").strip() or None
    session_name = os.getenv("TELEGRAM_SESSION", "tg_exporter").strip() or "tg_exporter"

    return Config(
        api_id=api_id,
        api_hash=api_hash,
        phone=phone,
        session_name=session_name,
        session_dir=_ROOT / "sessions",
        export_dir=_ROOT / "exports",
    )
