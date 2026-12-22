"""WCAG contrast check for the page's theme tokens.

Reads the colours in frontend/src/styles/tokens.css (``:root``; there is one dark theme)
and computes the contrast ratio for every text/background pair the page uses.

Run ``python tools/contrast.py`` for a report; it exits with status 1 if any
pair is below its minimum (4.5:1 for normal text, 3:1 for large text and
non-text marks such as cables on the map).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

THEME_CSS = Path(__file__).resolve().parents[1] / "frontend" / "src" / "styles" / "tokens.css"

NORMAL = 4.5
LARGE = 3.0

# (text token, background token, minimum, where it is used)
PAIRS: List[Tuple[str, str, float, str]] = [
    ("fg", "bg", NORMAL, "page, panel and map text"),
    ("fg", "bg-deep", NORMAL, "terminal output, coach text"),
    ("fg", "bg-nested", NORMAL, "host details, packet labels, tooltips, hovered buttons"),
    ("chrome", "bg", NORMAL, "secondary text, addresses, log times"),
    ("chrome", "bg-deep", NORMAL, "terminal dim, [sim] and replay lines"),
    ("chrome", "bg-nested", NORMAL, "changed ARP row, labels in host details"),
    ("green", "bg", NORMAL, "goal, success text, primary buttons, cable labels"),
    ("green", "bg-deep", NORMAL, "terminal prompt, [teaching view] lines, code in the coach"),
    ("green", "bg-nested", NORMAL, "wrong owner in a changed ARP row, hovered primary button"),
    ("red", "bg", NORMAL, "Reset"),
    ("red", "bg-nested", NORMAL, "Reset, hovered"),
    ("bg", "chrome", NORMAL, "title bars"),
    ("bg", "green", NORMAL, "selected speed, completed tick, switch knob"),
    ("chrome", "bg", LARGE, "panel borders and cables (non-text)"),
    ("green", "bg", LARGE, "focus ring, attack cables and packets (non-text)"),
    ("green", "bg-deep", LARGE, "focus ring on the terminal (non-text)"),
    ("red", "bg", LARGE, "blocked-reply marker (non-text)"),
]

TOKEN = re.compile(r"--([\w-]+)\s*:\s*(#[0-9a-fA-F]{6})\s*;")


def _block(css: str, selector: str) -> str:
    start = css.index(selector)
    open_brace = css.index("{", start)
    return css[open_brace + 1: css.index("}", open_brace)]


def themes(css: str) -> Dict[str, Dict[str, str]]:
    """Token -> hex colour for each theme. The page has one."""
    return {"dark": dict(TOKEN.findall(_block(css, ":root")))}


def _channel(c: float) -> float:
    c /= 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_colour: str) -> float:
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def ratio(fg: str, bg: str) -> float:
    a, b = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def check(css: str) -> List[Tuple[str, str, str, float, float, str]]:
    """One row per (theme, pair): theme, fg, bg, ratio, minimum, use."""
    rows = []
    for name, tokens in themes(css).items():
        for fg, bg, minimum, use in PAIRS:
            rows.append((name, fg, bg, ratio(tokens[fg], tokens[bg]), minimum, use))
    return rows


def main() -> int:
    rows = check(THEME_CSS.read_text(encoding="utf-8"))
    failures = 0
    print(f"{'theme':6} {'text':12} {'background':13} {'ratio':>6} {'min':>4}  result  use")
    for theme, fg, bg, value, minimum, use in rows:
        ok = value >= minimum
        failures += not ok
        print(f"{theme:6} {fg:12} {bg:13} {value:6.2f} {minimum:4.1f}  {'pass' if ok else 'FAIL':6}  {use}")
    print(f"\n{len(rows) - failures}/{len(rows)} pairs pass")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
