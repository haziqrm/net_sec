"""Every text/background token pair meets WCAG contrast in both themes."""

import pytest

from tools.contrast import PAIRS, THEME_CSS, check, ratio, themes

CSS = THEME_CSS.read_text(encoding="utf-8")


def test_ratio_matches_known_values():
    assert ratio("#000000", "#ffffff") == pytest.approx(21.0)
    assert ratio("#ffffff", "#ffffff") == pytest.approx(1.0)
    assert ratio("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)


def test_both_themes_define_every_token_used():
    used = {t for fg, bg, _, _ in PAIRS for t in (fg, bg)}
    for name, tokens in themes(CSS).items():
        assert used <= set(tokens), f"{name} theme is missing {used - set(tokens)}"


@pytest.mark.parametrize("row", check(CSS), ids=lambda r: f"{r[0]}-{r[1]}-on-{r[2]}")
def test_pair_meets_minimum(row):
    theme, fg, bg, value, minimum, use = row
    assert value >= minimum, f"{theme}: {fg} on {bg} is {value:.2f}:1 ({use})"
