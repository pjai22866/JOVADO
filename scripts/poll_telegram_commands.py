#!/usr/bin/env python3
"""One approved Telegram research-command pass."""
import argparse
from app.core.config import settings
from app.db.base import SessionLocal
from app.services.telegram_bot import TelegramBotClient
from app.services.telegram_gcd_queries import TELEGRAM_COMMANDS, poll_gcd_commands


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wait-seconds", type=int, default=0)
    parser.add_argument("--configure-menu", action="store_true")
    args = parser.parse_args()
    token = settings.telegram_bot_token.get_secret_value().strip() if settings.telegram_bot_token else ""
    if not token:
        print({"status": "SKIPPED", "reason": "Telegram bot token is not configured."})
        return
    if args.configure_menu:
        TelegramBotClient(token).set_commands(TELEGRAM_COMMANDS)
        print({"status": "READY", "commands": [item["command"] for item in TELEGRAM_COMMANDS]})
        return
    with SessionLocal() as db:
        print({"status": "READY", **poll_gcd_commands(db, token, wait_seconds=max(0, min(args.wait_seconds, 50)))})


if __name__ == "__main__":
    main()
