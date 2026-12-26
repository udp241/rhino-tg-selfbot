from __future__ import annotations

from utils.branding import CYAN, GREEN, GREY, RESET, WHITE, YELLOW

from .registry import all_commands, categories, load_commands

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


def format_help(category: str | None = None, prefix: str = "") -> str:
    load_commands()
    cmds = all_commands()
    if category:
        resolved = normalize_category(category)
        if not resolved:
            valid = ", ".join(categories())
            return f"unknown category {category!r}. valid: {valid}"
        cmds = [c for c in cmds if c.category == resolved]
        title = CATEGORY_TITLES.get(resolved, resolved)
        lines = [title, ""]
        for cmd in cmds:
            sig = f"{prefix}{cmd.usage}"
            lines.append(f"  {sig:<42}  {cmd.help}")
        return "\n".join(lines)

    lines = [
        "rhino-tg-selfbot",
        f"Type {prefix}help <category> for one group.",
        "Categories: " + ", ".join(categories()),
        "",
    ]
    current = None
    for cmd in cmds:
        if cmd.category != current:
            current = cmd.category
            lines.append(CATEGORY_TITLES.get(current, current))
        sig = f"{prefix}{cmd.usage}"
        lines.append(f"  {sig:<42}  {cmd.help}")
    return "\n".join(lines)


def format_help_overview(prefix: str = "") -> str:
    load_commands()
    cmds = all_commands()
    lines = ["rhino-tg-selfbot", ""]
    for cat in categories():
        names = [c.name for c in cmds if c.category == cat]
        lines.append(f"{CATEGORY_TITLES.get(cat, cat)}: " + ", ".join(names))
    lines.append("")
    lines.append(f"{prefix}help <category> for usage")
    return "\\n".join(lines)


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
