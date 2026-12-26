from __future__ import annotations

import html
import io
import ipaddress
import re
import socket
from urllib.parse import quote

from telethon.tl.functions.channels import GetFullChannelRequest
from telethon.tl.functions.messages import GetFullChatRequest
from telethon.tl.functions.users import GetFullUserRequest
from telethon.tl.types import Channel, ChannelForbidden, Chat, ChatForbidden, User

from utils.branding import text_block
from utils.http import get_json, get_text
from utils.tg import display_name, entity_kind, peer_id_of

from .context import Ctx
from .registry import Command, register
from .resolve import resolve_user


async def _deliver(ctx: Ctx, text: str, chat_ref=None, parse_mode: str | None = None) -> None:
    if ctx.source == "cli":
        print(text)
    target = chat_ref if chat_ref is not None else ctx.chat_id
    if ctx.client is not None and target is not None and (ctx.source == "prefix" or ctx.chat_id is not None):
        if ctx.source == "prefix" or chat_ref is not None:
            await ctx.send(target, text, parse_mode=parse_mode)


def _user_status(status) -> str | None:
    kind = type(status).__name__
    if kind == "UserStatusOnline":
        return "online"
    if kind == "UserStatusOffline":
        was = getattr(status, "was_online", None)
        if was is None:
            return "offline"
        return "offline, last seen " + was.strftime("%Y-%m-%d %H:%M")
    return {
        "UserStatusRecently": "last seen recently",
        "UserStatusLastWeek": "last seen within a week",
        "UserStatusLastMonth": "last seen within a month",
    }.get(kind)


def _whois_html(fields: list[tuple[str, str]]) -> str:
    e = html.escape
    lines = ["<b>whois</b>", ""]
    for name, value in fields:
        if name == "id":
            lines.append(f"<b>id:</b> <code>{e(value)}</code>")
        else:
            lines.append(f"<b>{e(name)}:</b> {e(value)}")
    return "\n".join(lines)


async def cmd_whois(ctx: Ctx, args: list[str]) -> None:
    token = args[0] if args else None
    user = await resolve_user(ctx, token)
    if not isinstance(user, User):
        raise ValueError("that is not a user")
    full = None
    try:
        full = await ctx.client(GetFullUserRequest(user))
    except Exception:
        full = None
    for item in getattr(full, "users", None) or []:
        if isinstance(item, User) and item.id == user.id:
            user = item
            break
    fields = [
        ("id", str(user.id)),
        ("name", display_name(user)),
        ("username", _username(user)),
        ("bot", str(bool(getattr(user, "bot", False)))),
        ("premium", str(bool(getattr(user, "premium", False)))),
        ("scam", str(bool(getattr(user, "scam", False)))),
        ("fake", str(bool(getattr(user, "fake", False)))),
        ("verified", str(bool(getattr(user, "verified", False)))),
    ]
    status = _user_status(getattr(user, "status", None))
    if status:
        fields.append(("status", status))
    dc = getattr(getattr(user, "photo", None), "dc_id", None)
    if dc is not None:
        fields.append(("dc", str(dc)))
    fu = getattr(full, "full_user", None)
    if fu is None:
        fields.append(("detail", "(full info unavailable)"))
    else:
        count = getattr(fu, "common_chats_count", None)
        if count is not None:
            fields.append(("common chats", str(count)))
        fields.append(("bio", getattr(fu, "about", None) or "(none)"))
    if ctx.source == "cli":
        text, parse_mode = text_block("whois", fields), None
    else:
        text, parse_mode = _whois_html(fields), "html"
    await _deliver(ctx, text, parse_mode=parse_mode)


async def cmd_profile(ctx: Ctx, args: list[str]) -> None:
    await cmd_whois(ctx, args)


def _username(entity) -> str:
    name = getattr(entity, "username", None)
    if not name:
        for item in getattr(entity, "usernames", None) or []:
            if getattr(item, "active", False):
                name = item.username
                break
    return f"@{name}" if name else "(none)"


def _chatinfo_html(fields: list[tuple[str, str]]) -> str:
    e = html.escape
    lines = ["<b>chatinfo</b>", ""]
    for name, value in fields:
        if name == "id":
            lines.append(f"<b>id:</b> <code>{e(value)}</code>")
        else:
            lines.append(f"<b>{e(name)}:</b> {e(value)}")
    return "\n".join(lines)


async def cmd_chatinfo(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    if isinstance(entity, (Channel, ChannelForbidden)):
        if getattr(entity, "megagroup", False):
            kind = "supergroup"
        else:
            kind = "channel"
    elif isinstance(entity, (Chat, ChatForbidden)):
        kind = "group"
    else:
        kind = entity_kind(entity)
    fields = [
        ("id", str(peer_id_of(entity))),
        ("name", display_name(entity)),
        ("type", kind),
        ("username", _username(entity)),
    ]
    try:
        if isinstance(entity, Channel):
            full = await ctx.client(GetFullChannelRequest(entity))
            fc = full.full_chat
            fields.append(("about", getattr(fc, "about", None) or "(none)"))
            count = getattr(fc, "participants_count", None)
            if count is None:
                count = getattr(entity, "participants_count", None)
            if count is not None:
                fields.append(("members", str(count)))
        elif isinstance(entity, Chat):
            full = await ctx.client(GetFullChatRequest(entity.id))
            fc = full.full_chat
            fields.append(("about", getattr(fc, "about", None) or "(none)"))
            people = getattr(getattr(fc, "participants", None), "participants", None)
            if people is not None:
                fields.append(("members", str(len(people))))
            elif getattr(entity, "participants_count", None) is not None:
                fields.append(("members", str(entity.participants_count)))
        elif isinstance(entity, User):
            full = await ctx.client(GetFullUserRequest(entity))
            about = getattr(getattr(full, "full_user", None), "about", None)
            fields.append(("about", about or "(none)"))
    except Exception:
        fields.append(("detail", "(full info unavailable)"))
    if ctx.source == "cli":
        text, parse_mode = text_block("chatinfo", fields), None
    else:
        text, parse_mode = _chatinfo_html(fields), "html"
    await _deliver(
        ctx, text,
        chat_ref=chat_ref if ctx.source == "prefix" else None,
        parse_mode=parse_mode,
    )


_WEATHER_CODES = {
    0: "clear sky",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "rime fog",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    56: "light freezing drizzle",
    57: "heavy freezing drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    66: "light freezing rain",
    67: "heavy freezing rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    77: "snow grains",
    80: "light rain showers",
    81: "rain showers",
    82: "violent rain showers",
    85: "light snow showers",
    86: "heavy snow showers",
    95: "thunderstorm",
    96: "thunderstorm with hail",
    99: "thunderstorm with heavy hail",
}


def _weather_html(place: str, fields: list[tuple[str, str]]) -> str:
    e = html.escape
    lines = [f"<b>weather</b> <code>{e(place)}</code>", ""]
    for name, value in fields:
        lines.append(f"<b>{e(name)}:</b> {e(value)}")
    return "\n".join(lines)


async def cmd_weather(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    if not rest:
        raise ValueError("usage: weather [chat_id] <city...>")
    city = " ".join(rest)
    geo = await get_json(
        "https://geocoding-api.open-meteo.com/v1/search?"
        f"name={quote(city)}&count=1&language=en&format=json"
    )
    results = geo.get("results") or []
    if not results:
        raise ValueError(f"no city found for {city}")
    place = results[0]
    data = await get_json(
        "https://api.open-meteo.com/v1/forecast?"
        f"latitude={place.get('latitude')}&longitude={place.get('longitude')}"
        "&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code"
        "&timezone=auto"
    )
    current = data.get("current") or {}
    units = data.get("current_units") or {}
    label = ", ".join(
        str(part) for part in (place.get("name") or city, place.get("admin1"), place.get("country")) if part
    )
    temp_unit = units.get("temperature_2m") or "°C"
    values = [
        ("sky", _WEATHER_CODES.get(current.get("weather_code"), "unknown")),
        ("temp", f"{current['temperature_2m']}{temp_unit}" if current.get("temperature_2m") is not None else None),
        ("feels like", f"{current['apparent_temperature']}{temp_unit}" if current.get("apparent_temperature") is not None else None),
        ("humidity", f"{current['relative_humidity_2m']}%" if current.get("relative_humidity_2m") is not None else None),
        ("wind", f"{current['wind_speed_10m']} {units.get('wind_speed_10m') or 'km/h'}" if current.get("wind_speed_10m") is not None else None),
    ]
    fields = [(name, value) for name, value in values if value is not None]
    if ctx.source == "cli":
        text, parse_mode = text_block(f"weather: {label}", fields), None
    else:
        text, parse_mode = _weather_html(label, fields), "html"
    await _deliver(ctx, text, chat_ref=chat_ref, parse_mode=parse_mode)


def _geoip_html(fields: list[tuple[str, str]]) -> str:
    e = html.escape
    lines = ["<b>geoip</b>", ""]
    for name, value in fields:
        if name == "ip":
            lines.append(f"<b>ip:</b> <code>{e(value)}</code>")
        else:
            lines.append(f"<b>{e(name)}:</b> {e(value)}")
    return "\n".join(lines)


async def cmd_geoip(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    if not rest:
        raise ValueError("usage: geoip [chat_id] <ip>")
    target = rest[0]
    try:
        ipaddress.ip_address(target)
    except ValueError:
        try:
            target = socket.gethostbyname(target)
        except OSError:
            if not all(c in "0123456789.:" for c in target):
                raise ValueError(f"could not resolve {target}")
    data = await get_json(f"https://ipwho.is/{quote(target)}")
    if not data.get("success"):
        raise ValueError(data.get("message") or "lookup failed")
    conn = data.get("connection") or {}
    lat, lon = data.get("latitude"), data.get("longitude")
    asn = conn.get("asn")
    values = [
        ("ip", data.get("ip") or target),
        ("country", data.get("country")),
        ("region", data.get("region")),
        ("city", data.get("city")),
        ("isp", conn.get("isp")),
        ("org", conn.get("org")),
        ("asn", f"AS{asn}" if asn else None),
        ("timezone", (data.get("timezone") or {}).get("id")),
        ("coords", f"{lat}, {lon}" if lat is not None and lon is not None else None),
    ]
    fields = [(name, str(value)) for name, value in values if value not in (None, "")]
    if ctx.source == "cli":
        text, parse_mode = text_block("geoip", fields), None
    else:
        text, parse_mode = _geoip_html(fields), "html"
    await _deliver(ctx, text, chat_ref=chat_ref, parse_mode=parse_mode)


_MAC_RE = re.compile(
    r"^(?:[0-9a-f]{6}|[0-9a-f]{12}"
    r"|(?:[0-9a-f]{2}[:-]){2,5}[0-9a-f]{2}"
    r"|(?:[0-9a-f]{4}\.){1,2}[0-9a-f]{4})$",
    re.IGNORECASE,
)


def _mac_html(addr: str, vendor: str) -> str:
    e = html.escape
    return f"<b>mac</b>\n\n<b>addr:</b> <code>{e(addr)}</code>\n<b>vendor:</b> {e(vendor)}"


async def cmd_mac(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    if not rest and len(args) == 1 and _MAC_RE.match(args[0]):
        chat_ref, rest = ctx.chat_id, list(args)
    if not rest:
        raise ValueError("usage: mac [chat_id] <mac>")
    addr = rest[0]
    if not _MAC_RE.match(addr):
        raise ValueError(f"invalid mac address: {addr}")
    try:
        vendor = (await get_text(f"https://api.macvendors.com/{quote(addr)}")).strip()
    except RuntimeError as exc:
        if str(exc).endswith(" 404"):
            raise ValueError(f"no vendor found for {addr}") from None
        if str(exc).endswith(" 429"):
            raise ValueError("mac lookup rate limited, try again in a second") from None
        raise
    if not vendor:
        raise ValueError(f"no vendor found for {addr}")
    if ctx.source == "cli":
        text, parse_mode = text_block("mac", [("addr", addr), ("vendor", vendor)]), None
    else:
        text, parse_mode = _mac_html(addr, vendor), "html"
    await _deliver(ctx, text, chat_ref=chat_ref, parse_mode=parse_mode)


async def cmd_btc(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    data = await get_json("https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd,eur")
    price = data["bitcoin"]
    usd, eur = float(price["usd"]), float(price["eur"])
    await _deliver(ctx, f"Bitcoin  USD ${usd:,.2f}  •  EUR €{eur:,.2f}", chat_ref=chat_ref)


async def cmd_eth(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    data = await get_json("https://api.coingecko.com/api/v3/simple/price?ids=ethereum&vs_currencies=usd,eur")
    price = data["ethereum"]
    usd, eur = float(price["usd"]), float(price["eur"])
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
        try:
            short = await _tinyurl(link)
        except RuntimeError as exc:
            if str(exc).endswith(" 400"):
                raise ValueError(f"could not shorten {link}") from None
            raise
        if not short.startswith("http"):
            raise ValueError(f"could not shorten {link}")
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
    try:
        status = int(data.get("responseStatus"))
    except (TypeError, ValueError):
        status = 0
    if status != 200 or data.get("quotaFinished"):
        raise ValueError(f"could not translate from {src} to {tgt}")
    translated = (data.get("responseData") or {}).get("translatedText") or "(no result)"
    translated = html.unescape(translated)
    await _deliver(ctx, f"[{src} -> {tgt}] {translated}", chat_ref=chat_ref)


def _reg():
    register(Command("whois", cmd_whois, "info", "whois [user]", "user info (reply / username / id)", user_target=True, aliases=("ui", "userinfo")))
    register(Command("profile", cmd_profile, "info", "profile [user]", "rich profile", user_target=True, aliases=("p",)))
    register(Command("chatinfo", cmd_chatinfo, "info", "chatinfo [chat_id]", "group/channel/user chat info", needs_chat=True))
    register(Command("weather", cmd_weather, "info", "weather [chat_id] <city>", "current weather for a city", needs_chat=True))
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
