"""List and filter Telegram dialogs (chats / groups / channels)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from telethon import TelegramClient
from telethon.tl.custom.dialog import Dialog
from telethon.tl.types import Channel, Chat, User

DialogKind = Literal["private", "group", "supergroup", "channel", "bot", "unknown"]


@dataclass
class DialogInfo:
    index: int
    id: int
    title: str
    kind: DialogKind
    username: str | None
    unread: int
    entity: object

    @property
    def label(self) -> str:
        uname = f" @{self.username}" if self.username else ""
        return f"{self.title}{uname}"


def classify_dialog(dialog: Dialog) -> DialogKind:
    entity = dialog.entity
    if isinstance(entity, User):
        return "bot" if entity.bot else "private"
    if isinstance(entity, Chat):
        return "group"
    if isinstance(entity, Channel):
        if entity.broadcast:
            return "channel"
        return "supergroup"
    return "unknown"


def dialog_title(dialog: Dialog) -> str:
    name = (dialog.name or "").strip()
    if name:
        return name
    entity = dialog.entity
    if isinstance(entity, User):
        parts = [entity.first_name or "", entity.last_name or ""]
        name = " ".join(p for p in parts if p).strip()
        return name or entity.username or str(entity.id)
    return getattr(entity, "title", None) or str(dialog.id)


async def list_dialogs(
    client: TelegramClient,
    *,
    kinds: set[DialogKind] | None = None,
    query: str | None = None,
    limit: int | None = None,
) -> list[DialogInfo]:
    """
    Fetch dialogs for the logged-in user.

    kinds: optional filter, e.g. {"group", "supergroup", "channel"}
    query: case-insensitive substring match on title/username
    """
    results: list[DialogInfo] = []
    q = query.lower().strip() if query else None
    idx = 0

    async for dialog in client.iter_dialogs(limit=limit):
        kind = classify_dialog(dialog)
        if kinds is not None and kind not in kinds:
            continue

        title = dialog_title(dialog)
        username = getattr(dialog.entity, "username", None)

        if q:
            hay = f"{title} {username or ''}".lower()
            if q not in hay:
                continue

        idx += 1
        results.append(
            DialogInfo(
                index=idx,
                id=dialog.id,
                title=title,
                kind=kind,
                username=username,
                unread=dialog.unread_count or 0,
                entity=dialog.entity,
            )
        )

    return results
