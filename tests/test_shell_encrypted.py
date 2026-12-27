"""The terminal tool (``python -m playground.shell``) never prints the real text of encrypted traffic."""

import io
import sys

import pytest

from playground.levels import arp_level5, arp_level6
from playground.shell.__main__ import main


@pytest.mark.parametrize("level_id, module, more", [
    ("arp-5", arp_level5, ("arp-reply --to 10.0.0.1 --claim 10.0.0.5",)),
    ("arp-6", arp_level6, ("arp-reply --to 10.0.0.1 --claim 10.0.0.13", *arp_level6.QUIET_SOLUTION)),
])
def test_the_plain_text_is_never_printed(monkeypatch, capsys, level_id, module, more):
    level = getattr(module, f"ARP_LEVEL_{level_id[-1]}")
    lines = [x for line in ("wait", *level.solution, *more, "wait", "wait", "wait") for x in (line, "explain")]
    typed = io.StringIO("\n".join([*lines, "help", "arp -a", "tcpdump", "exit"]))
    monkeypatch.setattr(sys, "stdin", typed)
    main([level_id])
    out = capsys.readouterr().out
    assert typed.read() == ""  # every line was run
    assert "attacker intercepted encrypted data" in out
    assert module.SECRET_REQUEST not in out and module.SECRET_REPLY not in out
