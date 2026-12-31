# rhino-tg-selfbot

CLI and chat-prefix Telegram userbot for Windows and Linux, built on [Telethon](https://docs.telethon.dev/). Run commands from the terminal or in any chat with `$`.

## install

Python 3.10+.

```
python -m venv .venv
.venv\Scripts\activate          # windows
# source .venv/bin/activate     # linux/mac
pip install -r requirements.txt
```

Get `api_id` and `api_hash` from https://my.telegram.org (API development tools), then copy `config.example.json` to `config.json`:

```json
{
  "api_id": 0,
  "api_hash": "your_api_hash_here",
  "phone": "",
  "session_name": "rhino_tg",
  "prefix": "$",
  "openweather_key": "",
  "bitly_key": "",
  "cuttly_key": ""
}
```

`phone` can be left blank and Telethon will prompt on first login. Keep `rhino_tg.session` and `config.json` private.

## run

```
python main.py
```

You'll get a `>` prompt. Type `help` for the full list, or `$help` in any chat. Trigger messages are deleted before the command runs, and chat-scoped commands use the current chat automatically.

## basics

- `chats` / `c`: list dialogs
- `enter <chat_id>`: select current chat
- `watch <chat_id>`: live-print messages (`unwatch` to stop)
- `qs <chat_id> <msg...>`: quick send
- `help [category]`: grouped command list

Most post-to-chat commands take an optional `<chat_id>` first when run from the CLI.

## commands

- info: `whois`, `profile`, `chatinfo`, `weather`, `geoip`, `mac`, `btc`/`eth`, `shorten` (tinyurl/bitly/cuttly), `qr`, `joke`, `advice`, `translate`
- message ops: `clear` (your messages only), `archive`, `qdel`, `typing`, `snipe`, `editsnipe`, `editall`
- personal: `note`, `bm`, `remind`, `sched`, `mentions`, `avatars`, `afk`, `saved`, `copycat`
- self-edit: `bio`, `name`, `pfp`, `av`, `junknick`
- admin: `kick`, `ban`, `unban`, `mute`/`unmute`, `pin`/`unpin`, `fetchmembers`, `backup save/list`
- bulk admin: `massunban`, `massban`, `masskick`, `dmguild`, `nuke` (all require `--confirm`)
- fun and text fx: `8ball`, `slot`, `minesweeper`, `cat`/`dog`/`fox`, `ascii`, `hastebin`, `encode`/`decode`, `leet`, `devowel`, `reverse`, `bold`, `italic`, `code`, `spoiler`, `mock`
- bulk and chat fx: `spam`, `flood`, `clearchat`, `hidemention`, `invis`, `fakeaddress`, `mashnames`, `everyonelink`, `dm`, `dmall --confirm` (contacts only)
- memes: `swat`, `fakeipban`, `fakenitro`, `tokengrab`, `fry`, `tweet`, `dick`, `howgay`, `mashmembers`, `hug`/`pat`/`kiss`/`slap`/`smug`/`tickle`/`feed`

## notes

Bulk operations pace themselves and honor Telethon `FloodWaitError`. `dmall`, `massunban`, `massban`, `masskick`, `dmguild`, and `nuke` require `--confirm` on the same line. `afk` auto-replies on DMs and mentions with a per-user cooldown.

## optional API keys

`weather` uses `openweather_key` (openweathermap.org), `bitly` uses `bitly_key`, and `cuttly` uses `cuttly_key`. Everything else works without keys.

## data files

- `data/selfbot.db`: notes, bookmarks, reminders, scheduled messages, AFK, mentions
- `archives/`: chat history exports
- `exports/`: member lists and avatar dumps
- `backups/`: group metadata JSON
- `logs/`: rotating logs (5MB x 5)

## tests

```
pytest
```

Discord: https://discord.gg/icmp
Telegram: https://t.me/ncahq
