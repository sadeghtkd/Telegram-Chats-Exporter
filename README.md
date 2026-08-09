# Telegram Chat Exporter

Export Telegram **chats, groups, and channels** to a **JSON** or **TXT** archive using your **user account session** (not a bot).

The app logs in as you (MTProto / Telethon), lists your dialogs, lets you pick one, and writes either a full JSON archive or a simple text log.

## Features

- User session login (phone + code, optional 2FA) — **no bot token**
- Session file reuse so you only log in once
- List private chats, groups, supergroups, and channels
- Interactive picker or direct export by username / id
- **Two export formats:**
  - **JSON** — full archive (senders, media metadata, reactions, replies, forwards, …)
  - **TXT** — plain text with **username**, **message**, and **date** only
- Full history or limited message count
- Optional media file download next to JSON exports

## Requirements

- Python 3.10+
- Telegram API credentials from [my.telegram.org](https://my.telegram.org)

## Setup

```bash
cd tg-group-exporter
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# edit .env and set TELEGRAM_API_ID and TELEGRAM_API_HASH
```

### Getting API credentials

1. Open [https://my.telegram.org](https://my.telegram.org) and log in with your phone number.
2. Open **API development tools**.
3. Create an application (any name/platform is fine).
4. Copy **api_id** and **api_hash** into `.env`.

## Usage

### Interactive mode (recommended)

```bash
python main.py
```

You will be prompted to log in on first run, then get a menu to list dialogs or export.

When exporting, you choose:

1. Dialog filter (all / groups / channels / …)
2. Which chat or group to export
3. **Output format: `json` or `txt`**
4. Optional message limit (and media download for JSON)

### Login only (save session)

```bash
python main.py login
```

### List dialogs

```bash
python main.py list
python main.py list --type groups
python main.py list -q "project"
```

### Export

#### Interactive picker

Prompts for **json** or **txt**:

```bash
python main.py export
python main.py export --type groups -q "family"
```

#### JSON export

```bash
python main.py export @somechannel -f json
python main.py export @somechannel -o exports/channel.json
python main.py export -1001234567890 --limit 500 --format json
python main.py export @groupname --media
```

#### TXT export

Exports only **username**, **message**, and **date**:

```bash
python main.py export @somechannel -f txt
python main.py export @somechannel --format txt -o exports/channel.txt
python main.py export --type groups -f txt --limit 1000
```

### Useful flags

| Flag | Meaning |
|------|---------|
| `-f` / `--format json\|txt` | Output format (default: `json`) |
| `-o PATH` | Output file path (extension defaults to `.json` or `.txt`) |
| `-n` / `--limit N` | Max messages (default: all) |
| `--before YYYY-MM-DD` | Only messages older than this date |
| `--media` | Download media files (JSON only; ignored for TXT) |
| `--no-sender` | Faster JSON export without sender profiles (ignored for TXT) |
| `--type groups\|channels\|private\|all` | Filter interactive list |

## Output formats

Exports are written under `exports/` by default:

```text
exports/<chat-title>_<chat-id>_<timestamp>.json
exports/<chat-title>_<chat-id>_<timestamp>.txt
```

### JSON (`-f json`)

Full structured archive with metadata, senders, media, reactions, and more:

```json
{
  "exported_at": "2026-04-01T12:00:00+00:00",
  "exporter": "tg-group-exporter",
  "version": "1.0.0",
  "format": "json",
  "exported_by": { "id": 123, "username": "you" },
  "chat": {
    "id": -1001234567890,
    "type": "supergroup",
    "title": "My Group",
    "username": null
  },
  "message_count": 42,
  "messages": [
    {
      "id": 1,
      "date": "2024-01-01T10:00:00+00:00",
      "sender_id": 111,
      "sender": { "id": 111, "username": "alice", "first_name": "Alice" },
      "text": "Hello",
      "reply_to_msg_id": null,
      "media": null,
      "reactions": null
    }
  ]
}
```

With `--media`, files are stored in a sibling `*_media/` folder and referenced via each message’s `media_path`.

### TXT (`-f txt`)

Lightweight plain-text log. Each message includes only:

| Field | Description |
|-------|-------------|
| **Date** | Message timestamp (`YYYY-MM-DD HH:MM:SS UTC`) |
| **Username** | `@username`, or display name / user id if no username |
| **Message** | Message text (media/service-only entries use tags like `[photo]`) |

Example:

```text
Chat: My Group
Exported at: 2026-04-01 12:00:00 UTC
Messages: 2
============================================================

[2024-01-01 10:00:00 UTC] @alice
Hello

[2024-01-01 10:05:00 UTC] Bob Smith
How are you?
```

Layout per message:

```text
[<date>] <username>
<message text>
```

## How it works

1. Telethon connects with your **api_id / api_hash** and a local **session file** (`sessions/`).
2. On first run you enter phone + login code (and 2FA password if enabled).
3. The client uses the **user MTProto API** to `iter_dialogs` and `iter_messages` — the same access your official Telegram app has.
4. Messages are written as **JSON** (full archive) or **TXT** (username + message + date).

No Telegram Bot API is used.

## Privacy & safety

- Keep `.env`, `sessions/*.session`, and exports private — they grant access to your account / chat history.
- Only export chats you are allowed to access.
- Large exports can take a while; Telegram rate limits are handled by Telethon (`FloodWait`).

## Project layout

```
main.py                 # CLI entry
exporter/
  cli.py                # argparse + interactive UI (format picker)
  client.py             # login / session
  config.py             # env loading
  dialogs.py            # list & filter chats
  export.py             # JSON + TXT export pipeline
  serializers.py        # Telethon → dict (JSON)
exports/                # default output directory (.json / .txt)
sessions/               # saved user sessions
```

## License

MIT
