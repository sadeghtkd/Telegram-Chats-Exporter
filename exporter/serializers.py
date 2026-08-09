"""Convert Telethon entities into JSON-serializable dicts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from telethon.tl.custom.message import Message
from telethon.tl.types import (
    Channel,
    Chat,
    DocumentAttributeAudio,
    DocumentAttributeFilename,
    DocumentAttributeSticker,
    DocumentAttributeVideo,
    MessageEntityMentionName,
    MessageMediaContact,
    MessageMediaDocument,
    MessageMediaGeo,
    MessageMediaGeoLive,
    MessageMediaPhoto,
    MessageMediaPoll,
    MessageMediaVenue,
    MessageMediaWebPage,
    PeerChannel,
    PeerChat,
    PeerUser,
    User,
)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _peer_id(peer: Any) -> int | None:
    if peer is None:
        return None
    if isinstance(peer, PeerUser):
        return peer.user_id
    if isinstance(peer, PeerChat):
        return peer.chat_id
    if isinstance(peer, PeerChannel):
        return peer.channel_id
    return getattr(peer, "user_id", None) or getattr(peer, "channel_id", None) or getattr(
        peer, "chat_id", None
    )


def serialize_user(user: User | None) -> dict[str, Any] | None:
    if user is None:
        return None
    return {
        "id": user.id,
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "phone": user.phone,
        "bot": bool(user.bot),
        "is_self": bool(user.is_self),
        "deleted": bool(user.deleted),
        "premium": bool(getattr(user, "premium", False)),
    }


def serialize_chat(entity: Any) -> dict[str, Any]:
    """Serialize a User / Chat / Channel dialog entity."""
    if isinstance(entity, User):
        return {
            "id": entity.id,
            "type": "user",
            "username": entity.username,
            "title": " ".join(p for p in [entity.first_name, entity.last_name] if p) or None,
            "first_name": entity.first_name,
            "last_name": entity.last_name,
            "bot": bool(entity.bot),
        }
    if isinstance(entity, Chat):
        return {
            "id": entity.id,
            "type": "group",
            "title": entity.title,
            "username": None,
            "participants_count": getattr(entity, "participants_count", None),
        }
    if isinstance(entity, Channel):
        kind = "channel" if entity.broadcast else "supergroup"
        return {
            "id": entity.id,
            "type": kind,
            "title": entity.title,
            "username": entity.username,
            "participants_count": getattr(entity, "participants_count", None),
            "megagroup": bool(entity.megagroup),
            "broadcast": bool(entity.broadcast),
        }
    return {
        "id": getattr(entity, "id", None),
        "type": type(entity).__name__.lower(),
        "title": getattr(entity, "title", None) or getattr(entity, "username", None),
        "username": getattr(entity, "username", None),
    }


def _document_meta(doc: Any) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "id": doc.id,
        "mime_type": doc.mime_type,
        "size": doc.size,
        "dc_id": doc.dc_id,
    }
    for attr in doc.attributes or []:
        if isinstance(attr, DocumentAttributeFilename):
            meta["file_name"] = attr.file_name
        elif isinstance(attr, DocumentAttributeAudio):
            meta["media_kind"] = "voice" if attr.voice else "audio"
            meta["duration"] = attr.duration
            meta["title"] = attr.title
            meta["performer"] = attr.performer
        elif isinstance(attr, DocumentAttributeVideo):
            meta["media_kind"] = "round_video" if attr.round_message else "video"
            meta["duration"] = attr.duration
            meta["width"] = attr.w
            meta["height"] = attr.h
        elif isinstance(attr, DocumentAttributeSticker):
            meta["media_kind"] = "sticker"
            meta["alt"] = attr.alt
            meta["stickerset"] = str(attr.stickerset) if attr.stickerset else None
    meta.setdefault("media_kind", "document")
    return meta


def serialize_media(message: Message) -> dict[str, Any] | None:
    media = message.media
    if media is None:
        return None

    if isinstance(media, MessageMediaPhoto) and media.photo:
        photo = media.photo
        return {
            "type": "photo",
            "id": photo.id,
            "date": _iso(getattr(photo, "date", None)),
            "sizes": [
                {"type": s.type, "w": getattr(s, "w", None), "h": getattr(s, "h", None)}
                for s in (photo.sizes or [])
                if hasattr(s, "type")
            ],
        }

    if isinstance(media, MessageMediaDocument) and media.document:
        return {"type": "document", **_document_meta(media.document)}

    if isinstance(media, MessageMediaGeo) and media.geo:
        return {
            "type": "geo",
            "lat": media.geo.lat,
            "long": media.geo.long,
        }

    if isinstance(media, MessageMediaGeoLive) and media.geo:
        return {
            "type": "geo_live",
            "lat": media.geo.lat,
            "long": media.geo.long,
            "period": media.period,
        }

    if isinstance(media, MessageMediaVenue):
        return {
            "type": "venue",
            "title": media.title,
            "address": media.address,
            "provider": media.provider,
            "venue_id": media.venue_id,
            "lat": media.geo.lat if media.geo else None,
            "long": media.geo.long if media.geo else None,
        }

    if isinstance(media, MessageMediaContact):
        return {
            "type": "contact",
            "phone_number": media.phone_number,
            "first_name": media.first_name,
            "last_name": media.last_name,
            "user_id": media.user_id,
        }

    if isinstance(media, MessageMediaPoll) and media.poll:
        poll = media.poll
        return {
            "type": "poll",
            "question": getattr(poll.question, "text", None) or str(poll.question),
            "closed": bool(poll.closed),
            "answers": [
                getattr(a.text, "text", None) or str(a.text) for a in (poll.answers or [])
            ],
        }

    if isinstance(media, MessageMediaWebPage):
        wp = media.webpage
        if wp is None or not hasattr(wp, "url"):
            return {"type": "webpage"}
        return {
            "type": "webpage",
            "url": getattr(wp, "url", None),
            "site_name": getattr(wp, "site_name", None),
            "title": getattr(wp, "title", None),
            "description": getattr(wp, "description", None),
        }

    return {"type": type(media).__name__}


def serialize_entities(message: Message) -> list[dict[str, Any]]:
    entities: list[dict[str, Any]] = []
    for ent in message.entities or []:
        item: dict[str, Any] = {
            "type": type(ent).__name__.replace("MessageEntity", "").lower(),
            "offset": ent.offset,
            "length": ent.length,
        }
        if hasattr(ent, "url"):
            item["url"] = ent.url
        if isinstance(ent, MessageEntityMentionName):
            item["user_id"] = ent.user_id
        if hasattr(ent, "language"):
            item["language"] = ent.language
        entities.append(item)
    return entities


def serialize_reactions(message: Message) -> list[dict[str, Any]] | None:
    results = getattr(message, "reactions", None)
    if not results or not getattr(results, "results", None):
        return None
    out: list[dict[str, Any]] = []
    for r in results.results:
        reaction = r.reaction
        emoji = getattr(reaction, "emoticon", None) or str(reaction)
        out.append(
            {
                "emoji": emoji,
                "count": r.count,
                "chosen": bool(getattr(r, "chosen_order", None) is not None),
            }
        )
    return out


async def serialize_message(
    message: Message,
    *,
    include_sender: bool = True,
    media_path: str | None = None,
    sender_entity: Any | None = None,
) -> dict[str, Any]:
    sender = None
    if include_sender:
        try:
            if sender_entity is None:
                sender_entity = await message.get_sender()
            if isinstance(sender_entity, User):
                sender = serialize_user(sender_entity)
            elif sender_entity is not None:
                sender = serialize_chat(sender_entity)
        except Exception:
            sender = {"id": message.sender_id}

    data: dict[str, Any] = {
        "id": message.id,
        "date": _iso(message.date),
        "edit_date": _iso(message.edit_date),
        "sender_id": message.sender_id,
        "sender": sender,
        "peer_id": _peer_id(message.peer_id),
        "text": message.message or "",
        "out": bool(message.out),
        "mentioned": bool(message.mentioned),
        "pinned": bool(message.pinned),
        "silent": bool(message.silent),
        "post": bool(message.post),
        "from_scheduled": bool(message.from_scheduled),
        "reply_to_msg_id": message.reply_to_msg_id,
        "grouped_id": message.grouped_id,
        "via_bot_id": message.via_bot_id,
        "views": message.views,
        "forwards": message.forwards,
        "forward": None,
        "entities": serialize_entities(message),
        "reactions": serialize_reactions(message),
        "media": serialize_media(message),
        "media_path": media_path,
    }

    if message.fwd_from:
        fwd = message.fwd_from
        data["forward"] = {
            "date": _iso(fwd.date),
            "from_id": _peer_id(fwd.from_id),
            "from_name": fwd.from_name,
            "channel_post": fwd.channel_post,
            "post_author": fwd.post_author,
            "saved_from_peer": _peer_id(fwd.saved_from_peer),
            "saved_from_msg_id": fwd.saved_from_msg_id,
        }

    return data
