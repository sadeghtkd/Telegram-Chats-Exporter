"""Interactive CLI for listing chats and exporting archives to JSON or TXT."""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.prompt import Confirm, Prompt
from rich.table import Table

from exporter import __version__
from exporter.client import create_client, ensure_connected
from exporter.config import load_config
from exporter.dialogs import DialogInfo, DialogKind, list_dialogs
from exporter.export import ExportFormat, ExportOptions, default_output_path, export_chat

console = Console()

KIND_FILTERS: dict[str, set[DialogKind] | None] = {
    "all": None,
    "groups": {"group", "supergroup"},
    "channels": {"channel"},
    "private": {"private", "bot"},
    "chats": {"private", "group", "supergroup", "bot"},
}

FORMAT_CHOICES: tuple[ExportFormat, ...] = ("json", "txt")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tg-export",
        description=(
            "Export Telegram chat/group archives to JSON or plain text "
            "using your user session (not a bot)."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    sub = parser.add_subparsers(dest="command")

    # login
    sub.add_parser("login", help="Log in and save a reusable session file")

    # list
    list_p = sub.add_parser("list", help="List your chats, groups, and channels")
    list_p.add_argument(
        "--type",
        choices=list(KIND_FILTERS),
        default="all",
        help="Filter dialog type (default: all)",
    )
    list_p.add_argument("-q", "--query", help="Filter by title/username substring")
    list_p.add_argument("-n", "--limit", type=int, default=None, help="Max dialogs to scan")

    # export
    exp = sub.add_parser("export", help="Export a chat/group archive to JSON or TXT")
    exp.add_argument(
        "target",
        nargs="?",
        help="Chat username, numeric id, or invite link. Omit for interactive picker.",
    )
    exp.add_argument(
        "-f",
        "--format",
        choices=FORMAT_CHOICES,
        default="json",
        dest="fmt",
        help="Output format: json (full archive) or txt (username, message, date). Default: json",
    )
    exp.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output file path (default: exports/<title>_<id>_<timestamp>.json|txt)",
    )
    exp.add_argument("-n", "--limit", type=int, default=None, help="Max messages (default: all)")
    exp.add_argument(
        "--before",
        help="Only messages before this UTC date (YYYY-MM-DD or ISO datetime)",
    )
    exp.add_argument(
        "--media",
        action="store_true",
        help="Download media files next to the export (JSON only)",
    )
    exp.add_argument(
        "--type",
        choices=list(KIND_FILTERS),
        default="all",
        help="When using the interactive picker, filter dialog types",
    )
    exp.add_argument("-q", "--query", help="Pre-filter interactive picker by title/username")
    exp.add_argument(
        "--no-sender",
        action="store_true",
        help="Skip resolving sender profiles for JSON (faster, less detail; ignored for txt)",
    )

    # interactive default
    parser.set_defaults(command=None)
    return parser


def _parse_before(value: str | None) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError as exc:
        raise SystemExit(f"Invalid --before date: {value!r}") from exc


def _normalize_format(value: str) -> ExportFormat:
    value = value.strip().lower()
    if value not in FORMAT_CHOICES:
        raise SystemExit(f"Unsupported format {value!r}. Choose: {', '.join(FORMAT_CHOICES)}")
    return value  # type: ignore[return-value]


def _ensure_output_extension(path: Path, fmt: ExportFormat) -> Path:
    """If the user omitted an extension, append the format's extension."""
    if path.suffix:
        return path
    return path.with_suffix(".txt" if fmt == "txt" else ".json")


def _print_dialogs(dialogs: list[DialogInfo]) -> None:
    table = Table(title="Your Telegram dialogs", show_lines=False)
    table.add_column("#", style="cyan", justify="right")
    table.add_column("Type", style="magenta")
    table.add_column("Title")
    table.add_column("Username", style="dim")
    table.add_column("ID", style="green", justify="right")
    table.add_column("Unread", justify="right")

    for d in dialogs:
        table.add_row(
            str(d.index),
            d.kind,
            d.title,
            f"@{d.username}" if d.username else "",
            str(d.id),
            str(d.unread) if d.unread else "",
        )
    console.print(table)


async def _pick_dialog(
    client,
    *,
    kind_key: str = "all",
    query: str | None = None,
) -> DialogInfo:
    kinds = KIND_FILTERS[kind_key]
    with console.status("Loading dialogs…"):
        dialogs = await list_dialogs(client, kinds=kinds, query=query)

    if not dialogs:
        raise SystemExit("No dialogs found for the current filter.")

    _print_dialogs(dialogs)
    console.print()

    while True:
        raw = Prompt.ask("Select dialog number (or 'q' to quit)").strip()
        if raw.lower() in {"q", "quit", "exit"}:
            raise SystemExit(0)
        if not raw.isdigit():
            console.print("[red]Enter a number from the list.[/red]")
            continue
        num = int(raw)
        for d in dialogs:
            if d.index == num:
                return d
        console.print(f"[red]No dialog with number {num}.[/red]")


async def _run_export(
    client,
    *,
    entity,
    title: str,
    chat_id: int,
    config,
    fmt: ExportFormat,
    limit: int | None,
    offset_date: datetime | None = None,
    download_media: bool = False,
    include_sender: bool = True,
    output: Path | None = None,
) -> None:
    if download_media and fmt == "txt":
        console.print("[yellow]Note:[/yellow] --media is only used for JSON exports; ignoring for txt.")
        download_media = False

    output_path = output or default_output_path(config.export_dir, str(title), int(chat_id), fmt=fmt)
    output_path = _ensure_output_extension(output_path, fmt)

    options = ExportOptions(
        limit=limit,
        offset_date=offset_date,
        download_media=download_media,
        media_dir=output_path.parent / f"{output_path.stem}_media" if download_media else None,
        include_sender=include_sender if fmt == "json" else True,
        fmt=fmt,
    )

    console.print(f"Format: [magenta]{fmt}[/magenta]")
    console.print(f"Exporting to [cyan]{output_path}[/cyan]")
    if options.limit:
        console.print(f"[dim]Limit: {options.limit} messages[/dim]")
    if options.download_media:
        console.print(f"[dim]Media → {options.media_dir}[/dim]")
    if fmt == "txt":
        console.print("[dim]TXT fields: username, message, date[/dim]")

    if not Confirm.ask("Start export?", default=True):
        raise SystemExit(0)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TextColumn("{task.completed} messages"),
        console=console,
    ) as progress:
        task_id = progress.add_task("Fetching messages…", total=options.limit)

        def on_progress(count: int, _msg) -> None:
            progress.update(task_id, completed=count)
            if options.limit is None:
                progress.update(task_id, total=max(count + 50, 100))

        result = await export_chat(
            client,
            entity,
            output_path,
            options=options,
            on_progress=on_progress,
        )
        progress.update(
            task_id,
            completed=result["message_count"],
            total=result["message_count"],
        )

    console.print(
        f"[green]Done.[/green] Exported [bold]{result['message_count']}[/bold] "
        f"messages as [magenta]{fmt}[/magenta] → [cyan]{output_path}[/cyan]"
    )


async def cmd_login() -> None:
    config = load_config()
    client = create_client(config)
    async with client:
        await ensure_connected(client, config)
        me = await client.get_me()
        name = " ".join(p for p in [me.first_name, me.last_name] if p) or me.username or str(me.id)
        console.print(f"[green]Logged in as[/green] {name} (id={me.id})")
        console.print(f"Session saved to [cyan]{config.session_path}.session[/cyan]")


async def cmd_list(args: argparse.Namespace) -> None:
    config = load_config()
    client = create_client(config)
    async with client:
        await ensure_connected(client, config)
        kinds = KIND_FILTERS[args.type]
        with console.status("Loading dialogs…"):
            dialogs = await list_dialogs(
                client, kinds=kinds, query=args.query, limit=args.limit
            )
        if not dialogs:
            console.print("[yellow]No dialogs matched.[/yellow]")
            return
        _print_dialogs(dialogs)
        console.print(f"\n[dim]{len(dialogs)} dialog(s)[/dim]")


async def cmd_export(args: argparse.Namespace) -> None:
    config = load_config()
    client = create_client(config)
    fmt = _normalize_format(args.fmt)

    async with client:
        await ensure_connected(client, config)
        me = await client.get_me()
        console.print(
            f"[dim]Signed in as {me.username or me.first_name} ({me.id})[/dim]"
        )

        if args.target:
            with console.status(f"Resolving {args.target!r}…"):
                try:
                    target: str | int = (
                        int(args.target) if args.target.lstrip("-").isdigit() else args.target
                    )
                    entity = await client.get_entity(target)
                except Exception as exc:
                    raise SystemExit(f"Could not resolve chat {args.target!r}: {exc}") from exc
            from exporter.serializers import serialize_chat

            meta = serialize_chat(entity)
            title = meta.get("title") or meta.get("username") or str(meta.get("id"))
            chat_id = meta["id"]
        else:
            chosen = await _pick_dialog(client, kind_key=args.type, query=args.query)
            entity = chosen.entity
            title = chosen.title
            chat_id = chosen.id
            console.print(
                f"Selected: [bold]{chosen.label}[/bold] ([magenta]{chosen.kind}[/magenta])"
            )

        await _run_export(
            client,
            entity=entity,
            title=str(title),
            chat_id=int(chat_id),
            config=config,
            fmt=fmt,
            limit=args.limit,
            offset_date=_parse_before(args.before),
            download_media=bool(args.media),
            include_sender=not args.no_sender,
            output=args.output,
        )


async def cmd_interactive() -> None:
    """Default menu when no subcommand is given."""
    config = load_config()
    client = create_client(config)

    async with client:
        await ensure_connected(client, config)
        me = await client.get_me()
        name = " ".join(p for p in [me.first_name, me.last_name] if p) or me.username
        console.print(f"[bold]Telegram Group Exporter[/bold] v{__version__}")
        console.print(f"Logged in as [green]{name}[/green]\n")

        while True:
            console.print("[bold]Menu[/bold]")
            console.print("  1) List chats / groups / channels")
            console.print("  2) Export a chat or group")
            console.print("  3) Quit")
            choice = Prompt.ask("Choose", choices=["1", "2", "3"], default="2")

            if choice == "1":
                kind = Prompt.ask(
                    "Filter",
                    choices=list(KIND_FILTERS),
                    default="all",
                )
                query = Prompt.ask("Search (optional)", default="").strip() or None
                kinds = KIND_FILTERS[kind]
                with console.status("Loading dialogs…"):
                    dialogs = await list_dialogs(client, kinds=kinds, query=query)
                if dialogs:
                    _print_dialogs(dialogs)
                else:
                    console.print("[yellow]No dialogs matched.[/yellow]")
                console.print()
            elif choice == "2":
                kind = Prompt.ask(
                    "Filter picker",
                    choices=list(KIND_FILTERS),
                    default="groups",
                )
                query = Prompt.ask("Search (optional)", default="").strip() or None
                chosen = await _pick_dialog(client, kind_key=kind, query=query)
                console.print(
                    f"Selected: [bold]{chosen.label}[/bold] ([magenta]{chosen.kind}[/magenta])"
                )

                fmt = _normalize_format(
                    Prompt.ask(
                        "Output format",
                        choices=list(FORMAT_CHOICES),
                        default="json",
                    )
                )
                limit_raw = Prompt.ask(
                    "Max messages (empty = all)",
                    default="",
                ).strip()
                limit = int(limit_raw) if limit_raw.isdigit() else None

                download_media = False
                if fmt == "json":
                    download_media = Confirm.ask("Download media files?", default=False)

                try:
                    await _run_export(
                        client,
                        entity=chosen.entity,
                        title=chosen.title,
                        chat_id=chosen.id,
                        config=config,
                        fmt=fmt,
                        limit=limit,
                        download_media=download_media,
                    )
                except SystemExit as exc:
                    if exc.code not in (0, None):
                        raise
                console.print()
            else:
                console.print("Bye.")
                return


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "login":
            asyncio.run(cmd_login())
        elif args.command == "list":
            asyncio.run(cmd_list(args))
        elif args.command == "export":
            asyncio.run(cmd_export(args))
        else:
            asyncio.run(cmd_interactive())
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted.[/yellow]")
        sys.exit(130)


if __name__ == "__main__":
    main()
