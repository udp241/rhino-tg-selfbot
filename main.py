import asyncio
import datetime as dt
import signal
import sys

from telethon import TelegramClient, events
from telethon.errors import SessionPasswordNeededError

from commands.afk import maybe_auto_reply
from commands.cli import CLI
from commands.copycat import maybe_mirror
from commands.handler import CommandHandler
from commands import meta as meta_mod
from commands.mentions import maybe_log_mention
from commands.prefix import handle_prefix_message
from commands.snipe import cache_message, record_delete, record_edit
from utils.branding import (
    CYAN, GREY, RESET, WHITE,
    banner, enable_ansi_on_windows,
    error, info, set_title, success,
)
from utils.config import ConfigError, load_config
from utils.logging import setup_logging
from utils.paths import ensure_runtime_dirs
from utils.tg import display_name


def configured_phone(config) -> str:
    return str((config or {}).get("phone") or "").strip()


async def start_client(client, phone: str = "") -> None:
    phone = (phone or "").strip()
    if phone:
        await client.start(phone=phone)
    else:
        await client.start()


async def amain() -> None:
    enable_ansi_on_windows()
    set_title("Rhino TG")
    print(banner())
    print()

    meta_mod.START_TIME = dt.datetime.now(dt.timezone.utc)
    ensure_runtime_dirs()
    setup_logging()

    try:
        config = load_config(require_auth=True)
    except ConfigError as e:
        error(str(e))
        print("  Copy config.example.json to config.json and fill in api_id / api_hash")
        print("  from https://my.telegram.org")
        sys.exit(1)

    client = TelegramClient(config["session_name"], config["api_id"], config["api_hash"])
    client.flood_sleep_threshold = 60

    prefix = config.get("prefix") or "$"
    handler = None
    cli = None
    me = None

    @client.on(events.NewMessage(outgoing=True))
    async def on_outgoing(event):
        cache_message(event.chat_id, event.message)
        if handler is None:
            return
        try:
            await handle_prefix_message(handler, event, prefix)
        except Exception as e:
            error(f"prefix dispatch crashed: {e}")

    @client.on(events.NewMessage(incoming=True))
    async def on_incoming(event):
        cache_message(event.chat_id, event.message)
        if cli is not None:
            try:
                if event.sender is None:
                    await event.get_sender()
                cli.print_watch(event)
            except Exception:
                cli.print_watch(event)
        if me is None:
            return
        try:
            await maybe_auto_reply(client, event, me)
        except Exception as e:
            error(f"afk crashed: {e}")
        try:
            await maybe_log_mention(client, event, me)
        except Exception as e:
            error(f"mention log crashed: {e}")
        try:
            await maybe_mirror(client, event, me)
        except Exception as e:
            error(f"copycat crashed: {e}")

    @client.on(events.MessageDeleted)
    async def on_deleted(event):
        try:
            record_delete(list(event.deleted_ids or []), getattr(event, "chat_id", None))
        except Exception:
            pass

    @client.on(events.MessageEdited)
    async def on_edited(event):
        try:
            cache_message(event.chat_id, event.message)
            record_edit(event.chat_id, event.message)
        except Exception:
            pass

    info("Connecting to Telegram...")
    phone = configured_phone(config)
    try:
        await start_client(client, phone)
    except SessionPasswordNeededError:
        error("2FA is on — enter your password when prompted")
        await start_client(client, phone)

    me = await client.get_me()
    handler = CommandHandler(client, config, me=me, start_tasks=True)
    cli = CLI(client, handler)

    print(f"{CYAN}{'*' * 66}{RESET}")
    success(f"Logged in as {WHITE}{display_name(me)}{RESET} {GREY}(id: {me.id}){RESET}")
    info(f"Prefix: {WHITE}{prefix}{RESET}  (type {WHITE}{prefix}help{RESET} in any chat)")
    print(f"{CYAN}{'*' * 66}{RESET}")
    set_title(f"Rhino TG - {display_name(me)}")

    loop = asyncio.get_running_loop()
    stop = asyncio.Event()

    def _signal():
        stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _signal)
        except NotImplementedError:
            pass

    cli_task = asyncio.create_task(cli.run())
    waiter = asyncio.create_task(stop.wait())
    disc = asyncio.create_task(client.run_until_disconnected())
    done, pending = await asyncio.wait(
        {cli_task, waiter, disc}, return_when=asyncio.FIRST_COMPLETED
    )

    print()
    print(f"{CYAN}{'*' * 66}{RESET}")
    info("Shutting down...")
    print(f"{CYAN}{'*' * 66}{RESET}")
    await client.disconnect()
    for t in pending:
        t.cancel()


if __name__ == "__main__":
    try:
        asyncio.run(amain())
    except KeyboardInterrupt:
        pass
