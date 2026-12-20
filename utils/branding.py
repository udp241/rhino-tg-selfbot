from __future__ import annotations

import os
import sys

RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[2m"

CYAN = "\x1b[38;5;51m"
CYAN_DIM = "\x1b[38;5;37m"

GREEN = "\x1b[38;5;120m"
RED = "\x1b[38;5;203m"
YELLOW = "\x1b[38;5;221m"
GREY = "\x1b[38;5;245m"
WHITE = "\x1b[38;5;255m"

VERSION = "1.0.0"
COPYRIGHT = "Copyright (c) 2026 @rhino241"


def enable_ansi_on_windows() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        for handle_id in (-11, -12):
            handle = kernel32.GetStdHandle(handle_id)
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        pass


def set_title(title: str = "Rhino TG") -> None:
    if os.name == "nt":
        try:
            os.system(f"title {title}")
        except Exception:
            pass
    else:
        sys.stdout.write(f"\x1b]0;{title}\x07")
        sys.stdout.flush()


_BANNER_ART = r"""
   ____  _     _              _____ ____
  |  _ \| |__ (_)_ __   ___  |_   _/ ___|
  | |_) | '_ \| | '_ \ / _ \   | || |  _
  |  _ <| | | | | | | | (_) |  | || |_| |
  |_| \_\_| |_|_|_| |_|\___/   |_| \____|
"""


def banner() -> str:
    border = f"{CYAN}{'*' * 66}{RESET}"
    title_line = f"{CYAN}*{RESET}{CYAN_DIM}{_BANNER_ART}{RESET}"
    info_lines = [
        f"{CYAN}*{RESET}  {WHITE}Rhino TG Selfbot{RESET} {GREY}v{VERSION}{RESET}",
        f"{CYAN}*{RESET}  {GREY}{COPYRIGHT}{RESET}",
        f"{CYAN}*{RESET}  {GREY}Telethon userbot  •  CLI + $ prefix{RESET}",
    ]
    return "\n".join([border, title_line] + info_lines + [border])


ASTERISK = f"{CYAN}*{RESET}"


def info(msg: str) -> None:
    print(f"{ASTERISK} {msg}")


def success(msg: str) -> None:
    print(f"{GREEN}+{RESET} {msg}")


def warn(msg: str) -> None:
    print(f"{YELLOW}!{RESET} {msg}")


def error(msg: str) -> None:
    print(f"{RED}-{RESET} {msg}")


def prompt() -> str:
    return f"{CYAN}>{RESET} "


def text_block(title: str | None = None, fields: list[tuple[str, str]] | None = None,
               body: str | None = None) -> str:
    parts: list[str] = []
    if title:
        parts.append(title)
    if body:
        parts.append(body)
    if fields:
        for name, value in fields:
            parts.append(f"  {name}: {value}")
    return "\n".join(parts)
