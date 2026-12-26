from __future__ import annotations

import html

from utils.branding import CYAN, GREEN, GREY, RESET, WHITE, YELLOW

from .registry import all_commands, categories, get_command, load_commands

CATEGORY_TITLES = {
    "basics": "Basics / navigation",
    "info": "Info",
    "message": "Message ops",
    "personal": "Personal",
    "selfedit": "Self-edit",
    "admin": "Group / channel admin",
    "fun": "Fun & text FX",
    "bulk": "Bulk / chat FX",
    "memes": "Memes / actions",
}

CATEGORY_ALIASES = {
    "nav": "basics",
    "navigation": "basics",
    "basic": "basics",
    "msgs": "message",
    "messages": "message",
    "msg": "message",
    "self": "selfedit",
    "edit": "selfedit",
    "group": "admin",
    "text": "fun",
    "textfx": "fun",
    "fx": "fun",
    "meme": "memes",
    "actions": "memes",
    "spam": "bulk",
}


def normalize_category(name: str) -> str | None:
    key = name.lower().strip()
    if key in CATEGORY_TITLES:
        return key
    if key in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[key]
    matches = [c for c in categories() if c.startswith(key)]
    if len(matches) == 1:
        return matches[0]
    return None


def telegram_commands() -> list:
    load_commands()
    return [c for c in all_commands() if not c.cli_only]


def ordered_categories(cmds: list) -> list[str]:
    present = {c.category for c in cmds}
    known = [c for c in CATEGORY_TITLES if c in present]
    return known + sorted(present - set(CATEGORY_TITLES))


def format_command(cmd, prefix: str) -> str:
    e = html.escape
    lines = [
        f"<b>{e(prefix + cmd.name)}</b> (<code>{e(cmd.category)}</code>)",
        "",
        f"<code>{e(prefix + cmd.usage)}</code>",
        e(cmd.help),
    ]
    if cmd.aliases:
        lines.append("aliases: " + ", ".join(f"<code>{e(a)}</code>" for a in cmd.aliases))
    return "\n".join(lines)


def format_help(category: str | None = None, prefix: str = "") -> str:
    cmds = telegram_commands()
    if not category:
        return format_help_overview(prefix)

    e = html.escape
    resolved = normalize_category(category)
    if resolved:
        title = CATEGORY_TITLES.get(resolved, resolved)
        lines = [f"<b>{e(title)}</b>", ""]
        for cmd in cmds:
            if cmd.category == resolved:
                lines.append(f"<code>{e(prefix + cmd.usage)}</code> - {e(cmd.help)}")
        return "\n".join(lines)

    cmd = get_command(category.removeprefix(prefix) if prefix else category)
    if cmd and not cmd.cli_only:
        return format_command(cmd, prefix)

    valid = ", ".join(f"<code>{e(c)}</code>" for c in ordered_categories(cmds))
    return f"unknown category or command <code>{e(category)}</code>\ncategories: {valid}"


def format_help_overview(prefix: str = "") -> str:
    cmds = telegram_commands()
    e = html.escape
    blocks = [f"<b>rhino-tg-selfbot</b> · <code>{len(cmds)} commands</code>"]
    for cat in ordered_categories(cmds):
        names = ", ".join(f"<code>{e(c.name)}</code>" for c in cmds if c.category == cat)
        blocks.append(f"<b>{e(CATEGORY_TITLES.get(cat, cat))}</b> (<code>{e(cat)}</code>)\n{names}")
    p = e(prefix)
    blocks.append(f"<i>{p}help &lt;category&gt; or {p}help &lt;command&gt;</i>")
    return "\n\n".join(blocks)


def print_help(category: str | None = None) -> None:
    load_commands()
    cmds = all_commands()
    border = f"{CYAN}{'*' * 70}{RESET}"
    print(border)
    print(f"{CYAN}*{RESET}  {WHITE}Rhino TG Selfbot Command Reference{RESET}")
    print(border)
    if category:
        resolved = normalize_category(category)
        if not resolved:
            print(f"unknown category {category!r}")
            print(border)
            return
        cmds = [c for c in cmds if c.category == resolved]
    current = None
    for cmd in cmds:
        if cmd.category != current:
            current = cmd.category
            print(f"\n  {YELLOW}{CATEGORY_TITLES.get(current, current)}{RESET}")
        print(f"    {GREEN}{cmd.usage:<42}{RESET}  {GREY}{cmd.help}{RESET}")
    print()
    print(border)
