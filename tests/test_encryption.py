"""Encrypted traffic in the engine: it moves like any other, but says nothing."""

import re
from dataclasses import replace

import pytest

from playground.engine.actions import ForgeArpReply, SendTraffic
from playground.engine.engine import run
from playground.engine.protocols.traffic import ENCRYPTED_DATA, scramble
from playground.engine.scenarios import GATEWAY_IP, SERVER_IP, VICTIM_IP, office_lan

ASK, ANSWER = "GET /secret", "200 OK here it is"
PLAIN = SendTraffic("victim", SERVER_IP, ASK, ANSWER)
SECRET = replace(PLAIN, encrypted=True)
FOOL_VICTIM = ForgeArpReply("attacker", "victim", GATEWAY_IP)
FOOL_GATEWAY = ForgeArpReply("attacker", "gateway", VICTIM_IP)


def play(*actions, forwarding=True):
    net = office_lan()
    net = net.with_host(replace(net.host("attacker"), forwarding=forwarding))
    net, _ = run(net, actions[:-1])
    return run(net, actions[-1:])


@pytest.mark.parametrize("text", ["", "GET", "bob 3900", ASK, ANSWER, "caf\u00e9 \U0001f512", "x" * 5000])
def test_scramble_is_deterministic_and_says_nothing(text):
    out = scramble(text)
    assert out == scramble(text)
    assert re.fullmatch(r"[0-9a-f]{2}( [0-9a-f]{2}){15}", out)
    assert not text or text not in out


def test_different_texts_look_different():
    assert scramble(ASK) != scramble(ANSWER)


@pytest.mark.parametrize("fools", [(), (FOOL_VICTIM,), (FOOL_GATEWAY,), (FOOL_VICTIM, FOOL_GATEWAY)])
@pytest.mark.parametrize("forwarding", [True, False])
def test_it_takes_the_same_way_as_plain_traffic_and_is_marked_everywhere(fools, forwarding):
    plain, plain_events = play(*fools, PLAIN, forwarding=forwarding)
    net, events = play(*fools, SECRET, forwarding=forwarding)
    trips = lambda evs: [(e.kind, e.src, e.dst, e.trace) for e in evs]
    assert trips(events) == trips(plain_events) and net.timeouts == plain.timeouts
    assert [c.src for c in net.captured] == [c.src for c in plain.captured]
    assert all(e.encrypted for e in events) and all(c.encrypted for c in net.captured)
    assert all(f.encrypted == (f.kind == "HTTP") for f in net.frames)
    for text in (ASK, ANSWER):
        assert text not in repr(net) and text not in repr(events)
    assert not any(e.payload and e.payload in e.text for e in events)  # nor the ciphertext


def test_the_text_of_an_event_says_encrypted_data():
    _, events = play(FOOL_VICTIM, SECRET)
    assert ENCRYPTED_DATA == "encrypted data (16 bytes)"
    assert events[0].text == f"attacker intercepted {ENCRYPTED_DATA} from victim meant for {SERVER_IP}"
    assert events[-1].text == f"server -> victim: {ENCRYPTED_DATA} delivered"


def test_plain_traffic_is_not_marked_and_reads_as_before():
    net, events = play(FOOL_VICTIM, PLAIN)
    assert not any(x.encrypted for x in (*events, *net.captured, *net.frames))
    assert events[0].text == f"attacker intercepted {ASK!r} from victim meant for {SERVER_IP}"
    assert net.captured[0].payload == ASK
