"""Telegram user-session client bootstrap."""

from __future__ import annotations

from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

from exporter.config import Config


def create_client(config: Config) -> TelegramClient:
    return TelegramClient(config.session_path, config.api_id, config.api_hash)


async def ensure_connected(client: TelegramClient, config: Config) -> None:
    """Connect and log in interactively if the session is not authorized yet."""
    await client.connect()
    if await client.is_user_authorized():
        return

    phone = config.phone
    if not phone:
        phone = input("Phone number (with country code, e.g. +1234567890): ").strip()
    if not phone:
        raise SystemExit("Phone number is required for first-time login.")

    await client.send_code_request(phone)
    code = input("Enter the login code you received in Telegram: ").strip()

    try:
        await client.sign_in(phone=phone, code=code)
    except SessionPasswordNeededError:
        password = input("Two-step verification password: ").strip()
        await client.sign_in(password=password)

    if not await client.is_user_authorized():
        raise SystemExit("Login failed. Please try again.")
