"""CLI entry point to idempotently seed the SMARD sample database and rebuild marts."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_BACKEND_DIR = str(Path(__file__).resolve().parent.parent / "backend")
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from app.core.config import get_settings  # noqa: E402
from app.core.logging import configure_logging  # noqa: E402
from app.db.seed_smard import seed_postgres  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed SMARD sample database for Project 3.")
    parser.add_argument("--days", type=int, default=14, help="Number of days to generate.")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)

    counts = seed_postgres(settings.admin_database_url, days=args.days)
    print("Seed completed successfully:", counts)


if __name__ == "__main__":
    main()
