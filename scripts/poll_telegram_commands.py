#!/usr/bin/env python3
"""One short, battery-conscious poll for approved Telegram /gcd commands."""
from app.core.config import settings
from app.db.base import SessionLocal
from app.services.telegram_gcd_queries import poll_gcd_commands


def main() -> None:
    token = settings.telegram_bot_token.get_secret_value().strip() if settings.telegram_bot_token else ""
    if not token:
        print({"status": "SKIPPED", "reason": "Telegram bot token is not configured."})
        return
    with SessionLocal() as db:
        print({"status": "READY", **poll_gcd_commands(db, token)})


if __name__ == "__main__":
    main()
