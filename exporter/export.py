"""Export a chat/group/channel history to JSON or plain text."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal

from telethon import TelegramClient
from telethon.tl.custom.message import Message
from telethon.tl.types import Channel, Chat, User

from exporter.serializers import serialize_chat, serialize_message

ExportFormat = Literal["json", "txt"]
ProgressCallback = Callable[[int, Message | None], None]


@dataclass
class ExportOptions:
    limit: int | None = None
    offset_date: datetime | None = None
    reverse: bool = True  # chronological (oldest first) in output
    download_media: bool = False
    media_dir: Path | None = None
    include_sender: bool = True
    fmt: ExportFormat = "json"


def _slugify(value: str, max_len: int = 60) -> str:
    value = value.strip().lower()
    value = re.sub(r"[^\w\s-]", "", value, flags=re.UNICODE)
    value = re.sub(r"[-\s]+", "-", value, flags=re.UNICODE).strip("-")
    return (value or "chat")[:max_len]


def default_output_path(
    export_dir: Path,
    title: str,
    chat_id: int,
    fmt: ExportFormat = "json",
) -> Path:
    export_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    ext = "txt" if fmt == "txt" else "json"
    return export_dir / f"{_slugify(title)}_{chat_id}_{stamp}.{ext}"


def _format_date(dt: datetime | None) -> str:
    if dt is None:
        return ""
    # Readable local-style UTC timestamp for text exports
    if dt.tzinfo is not None:
        return dt.strftime("%Y-%m-%d %H:%M:%S %Z").strip()
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def sender_display_name(sender: Any, fallback_id: int | None = None) -> str:
    """Human-readable sender label: @username, full name, title, or id."""
    if isinstance(sender, User):
        if sender.username:
            return f"@{sender.username}"
        name = " ".join(p for p in [sender.first_name, sender.last_name] if p).strip()
        if name:
            return name
        return str(sender.id)
    if isinstance(sender, (Channel, Chat)):
        if getattr(sender, "username", None):
            return f"@{sender.username}"
        title = getattr(sender, "title", None)
        if title:
            return title
        return str(getattr(sender, "id", fallback_id or "unknown"))
    if sender is None:
        return str(fallback_id) if fallback_id is not None else "Unknown"
    return str(getattr(sender, "id", fallback_id or "Unknown"))


def _message_text_for_txt(message: Message) -> str:
    text = (message.message or "").strip()
    if text:
        return text
    if message.action:
        return f"[{type(message.action).__name__}]"
    if message.media:
        return f"[{type(message.media).__name__.replace('MessageMedia', '').lower() or 'media'}]"
    return ""


def format_txt_line(username: str, date: str, text: str) -> str:
    """Single message block: date + username, then message body."""
    header = f"[{date}] {username}"
    body = text if text else "(empty)"
    return f"{header}\n{body}\n"


def write_txt_export(
    output_path: Path,
    *,
    chat_title: str,
    rows: list[tuple[str, str, str]],
) -> None:
    """
    Write a plain-text archive.

    Each row is (username, date, message).
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = [
        f"Chat: {chat_title}",
        f"Exported at: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        f"Messages: {len(rows)}",
        "=" * 60,
        "",
    ]
    for username, date, text in rows:
        lines.append(format_txt_line(username, date, text))

    output_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


async def export_chat(
    client: TelegramClient,
    entity: Any,
    output_path: Path,
    options: ExportOptions | None = None,
    on_progress: ProgressCallback | None = None,
) -> dict[str, Any]:
    """
    Export messages from ``entity`` into ``output_path`` as JSON or TXT.

    Returns a summary dict with at least ``message_count`` and ``format``.
    """
    options = options or ExportOptions()
    chat_meta = serialize_chat(entity)
    chat_title = (
        chat_meta.get("title")
        or chat_meta.get("username")
        or str(chat_meta.get("id") or "chat")
    )
    me = await client.get_me()

    # TXT always needs sender names; media download only applies to JSON path meaningfully
    # but we still allow it for both if requested.
    need_sender = options.include_sender or options.fmt == "txt"

    if options.download_media and options.fmt == "json":
        media_root = options.media_dir or (output_path.parent / f"{output_path.stem}_media")
        media_root.mkdir(parents=True, exist_ok=True)
    else:
        media_root = None

    json_messages: list[dict[str, Any]] = []
    txt_rows: list[tuple[str, str, str]] = []
    count = 0

    # Telethon returns newest-first by default.
    async for message in client.iter_messages(
        entity,
        limit=options.limit,
        offset_date=options.offset_date,
        reverse=False,
    ):
        sender_entity = None
        if need_sender:
            try:
                sender_entity = await message.get_sender()
            except Exception:
                sender_entity = None

        if options.fmt == "txt":
            username = sender_display_name(sender_entity, message.sender_id)
            date = _format_date(message.date)
            text = _message_text_for_txt(message)
            txt_rows.append((username, date, text))
        else:
            media_path: str | None = None
            if media_root is not None and message.media:
                try:
                    dest = media_root / str(message.id)
                    path = await message.download_media(file=str(dest))
                    if path:
                        media_path = str(
                            Path(path).resolve().relative_to(output_path.parent.resolve())
                        )
                except Exception as exc:
                    media_path = f"ERROR: {exc}"

            serialized = await serialize_message(
                message,
                include_sender=need_sender,
                media_path=media_path,
                sender_entity=sender_entity,
            )
            if message.action:
                serialized["service_action"] = type(message.action).__name__
            json_messages.append(serialized)

        count += 1
        if on_progress:
            on_progress(count, message)

    if options.reverse:
        if options.fmt == "txt":
            txt_rows.reverse()
        else:
            json_messages.reverse()

    output_path.parent.mkdir(parents=True, exist_ok=True)

    if options.fmt == "txt":
        write_txt_export(output_path, chat_title=str(chat_title), rows=txt_rows)
        return {
            "format": "txt",
            "message_count": len(txt_rows),
            "output_path": str(output_path),
            "chat": chat_meta,
        }

    archive: dict[str, Any] = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "exporter": "tg-group-exporter",
        "version": "1.0.0",
        "format": "json",
        "exported_by": {
            "id": me.id,
            "username": me.username,
            "first_name": me.first_name,
            "last_name": me.last_name,
        },
        "chat": chat_meta,
        "export_options": {
            "limit": options.limit,
            "offset_date": options.offset_date.isoformat() if options.offset_date else None,
            "reverse": options.reverse,
            "download_media": options.download_media,
            "format": "json",
        },
        "message_count": len(json_messages),
        "messages": json_messages,
    }

    with output_path.open("w", encoding="utf-8") as fh:
        json.dump(archive, fh, ensure_ascii=False, indent=2)

    return archive
