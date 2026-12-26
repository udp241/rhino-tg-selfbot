from __future__ import annotations

import io
from urllib.parse import quote

from telethon.tl.functions.channels import GetFullChannelRequest
from telethon.tl.functions.messages import GetFullChatRequest
from telethon.tl.functions.users import GetFullUserRequest
from telethon.tl.types import Channel, Chat, User

from utils.branding import text_block
from utils.http import get_json, get_text
from utils.tg import display_name, entity_kind, peer_id_of

from .context import Ctx
from .registry import Command, register
from .resolve import resolve_user


async def _deliver(ctx: Ctx, text: str, chat_ref=None) -> None:
    if ctx.source == "cli":
        print(text)
    target = chat_ref if chat_ref is not None else ctx.chat_id
    if ctx.client is not None and target is not None and (ctx.source == "prefix" or ctx.chat_id is not None):
        if ctx.source == "prefix" or chat_ref is not None:
            await ctx.send(target, text)


async def cmd_whois(ctx: Ctx, args: list[str]) -> None:
    token = args[0] if args else None
    user = await resolve_user(ctx, token)
    full = None
    try:
        full = await ctx.client(GetFullUserRequest(user))
    except Exception:
        full = None
    about = ""
    if full is not None:
        about = getattr(getattr(full, "full_user", None), "about", None) or ""
    fields = [
        ("id", str(user.id)),
        ("name", display_name(user)),
        ("username", f"@{user.username}" if getattr(user, "username", None) else "(none)"),
        ("bot", str(bool(getattr(user, "bot", False)))),
        ("premium", str(bool(getattr(user, "premium", False)))),
        ("scam", str(bool(getattr(user, "scam", False)))),
        ("verified", str(bool(getattr(user, "verified", False)))),
    ]
    if about:
        fields.append(("bio", about))
    text = text_block("whois", fields)
    await _deliver(ctx, text)


async def cmd_profile(ctx: Ctx, args: list[str]) -> None:
    await cmd_whois(ctx, args)


async def cmd_chatinfo(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    kind = entity_kind(entity)
    fields = [
        ("id", str(peer_id_of(entity))),
        ("name", display_name(entity)),
        ("type", kind),
        ("username", f"@{entity.username}" if getattr(entity, "username", None) else "(none)"),
    ]
    try:
        if isinstance(entity, Channel):
            full = await ctx.client(GetFullChannelRequest(entity))
            fc = full.full_chat
            fields.append(("about", getattr(fc, "about", "") or "(none)"))
            if getattr(fc, "participants_count", None) is not None:
                fields.append(("members", str(fc.participants_count)))
        elif isinstance(entity, Chat):
            full = await ctx.client(GetFullChatRequest(entity.id))
            fc = full.full_chat
            fields.append(("about", getattr(fc, "about", "") or "(none)"))
            participants = getattr(fc, "participants", None)
            if participants is not None:
                fields.append(("members", str(len(getattr(participants, "participants", []) or []))))
        elif isinstance(entity, User):
            fields.append(("note", "this id is a user, not a group"))
    except Exception as exc:
        fields.append(("detail", f"(full info unavailable: {exc})"))
    await _deliver(ctx, text_block("chatinfo", fields), chat_ref=chat_ref if ctx.source == "prefix" else None)


async def cmd_weather(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    if not rest:
        raise ValueError("usage: weather [chat_id] <city...>")
    key = ctx.config.get("openweather_key") or ""
    if not key:
        raise RuntimeError("set openweather_key in config.json (https://openweathermap.org/api)")
    city = " ".join(rest)
    url = (
        "https://api.openweathermap.org/data/2.5/weather?"
        f"q={quote(city)}&units=metric&appid={quote(key)}"
    )
    data = await get_json(url)
    main = data.get("main", {})
    text = text_block(
        f"Weather: {data.get('name', city)}",
        [
            ("Temp", f"{main.get('temp')}°C"),
            ("Min/Max", f"{main.get('temp_min')}° / {main.get('temp_max')}°"),
            ("Humidity", f"{main.get('humidity')}%"),
            ("Wind", f"{data.get('wind', {}).get('speed')} m/s"),
            ("Sky", f"{(data.get('weather') or [{}])[0].get('main', '?')}"),
        ],
    )
    await _deliver(ctx, text, chat_ref=chat_ref)


async def cmd_geoip(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    if not rest:
        raise ValueError("usage: geoip [chat_id] <ip>")
    ip = rest[0]
    data = await get_json(f"http://ip-api.com/json/{quote(ip)}")
    if data.get("status") != "success":
        raise RuntimeError(data.get("message", "lookup failed"))
    fields = []
    for key in ("country", "regionName", "city", "zip", "isp", "org", "as", "lat", "lon", "timezone"):
        if data.get(key) not in (None, ""):
            fields.append((key, str(data[key])))
    await _deliver(ctx, text_block(f"GeoIP: {ip}", fields), chat_ref=chat_ref)


async def cmd_mac(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    if not rest:
        raise ValueError("usage: mac [chat_id] <mac>")
    addr = rest[0]
    vendor = await get_text(f"https://api.macvendors.com/{quote(addr)}")
    await _deliver(ctx, text_block(f"MAC: {addr}", body=vendor or "(no result)"), chat_ref=chat_ref)


async def _crypto(symbol: str) -> tuple[float, float]:
    data = await get_json(f"https://min-api.cryptocompare.com/data/price?fsym={symbol}&tsyms=USD,EUR")
    return float(data["USD"]), float(data["EUR"])


async def cmd_btc(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    usd, eur = await _crypto("BTC")
    await _deliver(ctx, f"Bitcoin  USD ${usd:,.2f}  •  EUR €{eur:,.2f}", chat_ref=chat_ref)


async def cmd_eth(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    usd, eur = await _crypto("ETH")
    await _deliver(ctx, f"Ethereum  USD ${usd:,.2f}  •  EUR €{eur:,.2f}", chat_ref=chat_ref)


async def _tinyurl(link: str) -> str:
    return (await get_text(f"https://tinyurl.com/api-create.php?url={quote(link, safe='')}")).strip()


async def _bitly(ctx: Ctx, link: str) -> str:
    key = ctx.config.get("bitly_key") or ""
    if not key:
        raise RuntimeError("set bitly_key in config.json")
    from utils.http import post_json
    data = await post_json(
        "https://api-ssl.bitly.com/v4/shorten",
        {"long_url": link},
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    return data.get("link", "(no link returned)")


async def _cuttly(ctx: Ctx, link: str) -> str:
    key = ctx.config.get("cuttly_key") or ""
    if not key:
        raise RuntimeError("set cuttly_key in config.json")
    data = await get_json(f"https://cutt.ly/api/api.php?key={quote(key)}&short={quote(link, safe='')}")
    return (data.get("url") or {}).get("shortLink", "(no link)")


async def cmd_shorten(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    if not rest:
        raise ValueError("usage: shorten [chat_id] [tinyurl|bitly|cuttly] <url>")
    service = "tinyurl"
    if rest[0].lower() in {"tinyurl", "bitly", "cuttly"}:
        service = rest[0].lower()
        rest = rest[1:]
    if not rest:
        raise ValueError("missing URL")
    link = rest[0]
    if service == "tinyurl":
        short = await _tinyurl(link)
    elif service == "bitly":
        short = await _bitly(ctx, link)
    else:
        short = await _cuttly(ctx, link)
    await _deliver(ctx, short, chat_ref=chat_ref)


async def cmd_qr(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    if not rest:
        raise ValueError("usage: qr [chat_id] <text...>")
    try:
        import qrcode
    except ImportError as exc:
        raise RuntimeError("install qrcode: pip install qrcode") from exc
    img = qrcode.make(" ".join(rest))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    buf.name = "qr.png"
    target = chat_ref if chat_ref is not None else ctx.chat_id
    if ctx.client is not None and target is not None:
        await ctx.send(target, file=buf)
        if ctx.source == "cli":
            print("qr sent")
    else:
        from utils.paths import EXPORTS_DIR
        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        path = EXPORTS_DIR / "qr.png"
        path.write_bytes(buf.getvalue())
        print(f"saved {path}")


async def cmd_joke(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    data = await get_json("https://icanhazdadjoke.com/", headers={"Accept": "application/json"})
    await _deliver(ctx, data.get("joke", "(no joke)"), chat_ref=chat_ref)


async def cmd_advice(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    data = await get_json("https://api.adviceslip.com/advice")
    await _deliver(ctx, data.get("slip", {}).get("advice", "(no advice)"), chat_ref=chat_ref)


async def cmd_translate(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    if len(rest) < 2:
        raise ValueError("usage: translate [chat_id] <target|src:tgt> <text...>")
    spec = rest[0]
    text = " ".join(rest[1:])
    if ":" in spec:
        src, tgt = spec.split(":", 1)
    else:
        src, tgt = "en", spec
    url = (
        "https://api.mymemory.translated.net/get?"
        f"q={quote(text)}&langpair={quote(src)}|{quote(tgt)}"
    )
    data = await get_json(url)
    translated = (data.get("responseData") or {}).get("translatedText") or "(no result)"
    await _deliver(ctx, f"[{src} -> {tgt}] {translated}", chat_ref=chat_ref)


def _reg():
    register(Command("whois", cmd_whois, "info", "whois [user]", "user info (reply / username / id)", user_target=True, aliases=("ui", "userinfo")))
    register(Command("profile", cmd_profile, "info", "profile [user]", "rich profile", user_target=True, aliases=("p",)))
    register(Command("chatinfo", cmd_chatinfo, "info", "chatinfo [chat_id]", "group/channel/user chat info", needs_chat=True))
    register(Command("weather", cmd_weather, "info", "weather [chat_id] <city>", "OpenWeatherMap (needs key)", needs_chat=True))
    register(Command("geoip", cmd_geoip, "info", "geoip [chat_id] <ip>", "IP geolocation", needs_chat=True))
    register(Command("mac", cmd_mac, "info", "mac [chat_id] <addr>", "MAC vendor lookup", needs_chat=True))
    register(Command("btc", cmd_btc, "info", "btc [chat_id]", "BTC price", needs_chat=True))
    register(Command("eth", cmd_eth, "info", "eth [chat_id]", "ETH price", needs_chat=True))
    register(Command("shorten", cmd_shorten, "info", "shorten [svc] <url>", "tinyurl / bitly / cuttly", needs_chat=True))
    register(Command("qr", cmd_qr, "info", "qr [chat_id] <text>", "generate QR image and send", needs_chat=True))
    register(Command("joke", cmd_joke, "info", "joke [chat_id]", "dad joke", needs_chat=True))
    register(Command("advice", cmd_advice, "info", "advice [chat_id]", "random advice", needs_chat=True))
    register(Command("translate", cmd_translate, "info", "translate <lang> <text>", "translate text", aliases=("tr",), needs_chat=True))


_reg()
