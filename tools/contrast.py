"""WCAG contrast check for the page's theme tokens.

Reads frontend/src/styles/theme.css, resolves the DARK (``:root``) and
LIGHT (``[data-theme="light"]``) token sets, and computes the contrast ratio
for every text/background pair the page uses.

Run ``python tools/contrast.py`` for a report; it exits with status 1 if any
pair is below its minimum (4.5:1 for normal text, 3:1 for large text and
non-text marks such as cable colours on the map).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

THEME_CSS = Path(__file__).resolve().parents[1] / "frontend" / "src" / "styles" / "theme.css"

NORMAL = 4.5
LARGE = 3.0

# (text token, background token, minimum, where it is used)
PAIRS: List[Tuple[str, str, float, str]] = [
    ("ink", "bg", NORMAL, "page text"),
    ("ink", "panel", NORMAL, "panel text"),
    ("ink", "panel-raised", NORMAL, "log entries, labels"),
    ("ink-dim", "panel", NORMAL, "secondary text"),
    ("ink-dim", "panel-raised", NORMAL, "secondary text in log"),
    ("ink-dim", "bg", NORMAL, "secondary text on page"),
    ("ink", "highlight", NORMAL, "changed ARP row"),
    ("accent", "highlight", NORMAL, "owner name in a changed ARP row"),
    ("danger", "highlight", NORMAL, "wrong owner in a changed ARP row"),
    ("lock", "highlight", LARGE, "lock icon in a changed ARP row (non-text)"),
    ("ink-dim", "panel-deep", LARGE, "bypassed cable on its casing (non-text)"),
    ("accent", "panel", NORMAL, "success text"),
    ("accent", "panel-raised", NORMAL, "success text in log"),
    ("poison", "panel", NORMAL, "warning text, teaching label, poisoned cable label"),
    ("poison", "panel-raised", NORMAL, "warning text in log, 'updated' on the ARP card"),
    ("danger", "panel", NORMAL, "error text, intercepted cable label"),
    ("danger", "panel-raised", NORMAL, "error text in log"),
    ("traffic", "panel", NORMAL, "victim's plate, traffic packets"),
    ("traffic", "panel-raised", NORMAL, "info text in log"),
    ("lock", "panel-raised", NORMAL, "locked marker"),
    ("lock", "key", NORMAL, "Defence switch: On"),
    ("panel-deep", "lock", LARGE, "Defence switch: knob on the filled track (non-text)"),
    ("lock", "panel", LARGE, "Defence switch: filled track on the panel (non-text)"),
    ("panel", "ink", NORMAL, "primary button (ink fill), selected speed"),
    ("key-ink", "key", NORMAL, "button text"),
    ("term-ink", "term-bg", NORMAL, "terminal output"),
    ("term-dim", "term-bg", NORMAL, "terminal dim lines"),
    ("term-prompt", "term-bg", NORMAL, "terminal prompt"),
    ("term-sim", "term-bg", NORMAL, "[sim] lines"),
    ("term-teach", "term-bg", NORMAL, "[teaching view] lines"),
    ("term-replay", "term-bg", NORMAL, "replay lines"),
    ("idle", "panel", LARGE, "unused cable (non-text)"),
    ("key-edge", "bg", LARGE, "keycap's lower side on the page (non-text)"),
    ("key-edge", "panel", LARGE, "keycap's lower side on a panel (non-text)"),
    ("focus", "bg", LARGE, "focus ring (non-text)"),
    ("focus", "panel", LARGE, "focus ring on panels (non-text)"),
    ("focus", "panel-raised", LARGE, "focus ring on a map host (non-text)"),
]

TOKEN = re.compile(r"--([\w-]+)\s*:\s*(#[0-9a-fA-F]{6})\s*;")


def _block(css: str, selector: str) -> str:
    start = css.index(selector)
    open_brace = css.index("{", start)
    return css[open_brace + 1: css.index("}", open_brace)]


def themes(css: str) -> Dict[str, Dict[str, str]]:
    """Token -> hex colour for each theme. LIGHT inherits anything it does not override."""
    dark = dict(TOKEN.findall(_block(css, ":root")))
    light = {**dark, **dict(TOKEN.findall(_block(css, '[data-theme="light"]')))}
    return {"dark": dark, "light": light}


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
