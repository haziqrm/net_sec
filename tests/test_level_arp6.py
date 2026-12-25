"""ARP Level 6, "The Whole Office", played through the server's view of it and its API."""

import json

import pytest

from playground.engine.protocols.traffic import scramble
from playground.engine.scenarios import (
    ACCOUNTS_IP, ATTACKER_IP, ATTACKER_MAC, GATEWAY_IP, GATEWAY_MAC, INTRANET_IP, RECEPTION_IP, RECEPTION_MAC,
    SERVER_IP, whole_office,
)
from playground.levels.arp_level6 import (
    ARP_LEVEL_6 as LEVEL, FOOL_ACCOUNTS, FOOL_GATEWAY, FOOL_INTRANET, LOGIN, QUIET_SOLUTION, SCAN, SECRET_REPLY,
    SECRET_REQUEST, VISITOR_COUNT,
)
from playground.levels.registry import playable
from playground.logging.store import EventLog
from playground.server.app import create_app
from tests.client import new_client
from tests.course import met, play, table_row

FOOL_RECEPTION = f"arp-reply --to {RECEPTION_IP} --claim {GATEWAY_IP}"
TOKEN = "session-token-for-level-6"
OLD_LEVELS = ["arp-1", "arp-2", "arp-3", "arp-4", "arp-5"]


def payloads(response):
    return [f["payload"] for f in response["snapshot"]["frames"] if f["type"] == "HTTP"]


def quiet(response):
    return [row["text"] for row in response["snapshot"]["summary"]["rows"] if row["label"] == "Quiet"]


# ----- the network and its traffic --------------------------------------------

def test_every_workstation_and_the_gateway_know_each_other():
    net = whole_office()
    for name in ("reception", "intranet", "accounts"):
        assert net.host(name).arp_table == {GATEWAY_IP: GATEWAY_MAC}
        assert net.host("gateway").arp_table[net.host(name).ip] == net.host(name).mac
    assert [h.name for h in net.lan()] == ["reception", "intranet", "accounts", "gateway", "attacker"]
    static = LEVEL.new_session().network
    assert [h.name for h in static.hosts.values() if h.static_entries] == ["reception"]


def test_wait_plays_the_workstations_in_turn():
    senders = [r["events"][0]["src"] for r in play(LEVEL, *["wait"] * 6)]
    assert senders == ["reception", "intranet", "accounts"] * 2


def test_receptions_request_goes_to_the_real_gateway_whatever_you_do():
    r = play(LEVEL, SCAN, FOOL_RECEPTION, FOOL_GATEWAY, "wait")[-1]
    assert [e["kind"] for e in r["events"]] == ["delivered", "intercepted", "forwarded"]
    assert payloads(r) == [VISITOR_COUNT]


# ----- the steps -----------------------------------------------------------------

def test_the_recorded_solution_wins_and_is_not_quiet():
    rs = play(LEVEL, *LEVEL.solution)
    assert [met(r) for r in rs[4:]] == [
        [True, False, False], [True, True, False], [True, True, False], [True, True, False],
        [True, True, False], [True, True, False], [True, True, True]]
    assert quiet(rs[-1]) == [LEVEL.bonus.no] and LEVEL.bonus.no.startswith("No.")


def test_the_quiet_solution_wins_and_is_quiet():
    rs = play(LEVEL, *QUIET_SOLUTION)
    assert [r["snapshot"]["goal"]["met"] for r in rs] == [False] * (len(rs) - 1) + [True]
    assert quiet(rs[-1]) == [LEVEL.bonus.yes] and LEVEL.bonus.yes.startswith("Yes.")


@pytest.mark.parametrize("attack, expected", [
    ((), [False, False, False]),
    ((FOOL_RECEPTION,), [False, False, False]),
    ((FOOL_GATEWAY,), [True, False, False]),
    ((FOOL_INTRANET,), [False, True, False]),
    ((FOOL_ACCOUNTS,), [False, False, False]),
    ((FOOL_ACCOUNTS, "forward off"), [False, False, True]),
])
def test_each_step_needs_its_own_attack(attack, expected):
    assert met(play(LEVEL, SCAN, *attack, "wait", "wait", "wait")[-1]) == expected


def test_reception_rejects_the_direct_attack():
    r = play(LEVEL, SCAN, FOOL_RECEPTION)[-1]
    assert r["feedback"]["message"] == (
        f"Rejected: Reception's entry for {GATEWAY_IP} is static (locked), so it ignores your reply.")
    assert r["changes"] == [] and r["events"][-1]["kind"] == "rejected"
    assert r["events"][-1]["why"] == LEVEL.defence.why  # not the encryption's
    assert table_row(r, "reception")["locked"] is True


def test_the_intranets_login_can_be_read():
    assert payloads(play(LEVEL, SCAN, FOOL_INTRANET, "wait", "wait")[-1]) == [LOGIN]


def test_accounts_traffic_is_captured_but_not_readable():
    r = play(LEVEL, SCAN, FOOL_ACCOUNTS, "wait", "wait", "wait")[-1]
    assert r["feedback"]["message"] == (
        "You captured Accounts' traffic and passed it on. It is encrypted, so you cannot read it.")
    assert r["feedback"]["hint"] == "You cannot read it. What else can someone in the middle do?"
    assert payloads(r) == [scramble(SECRET_REQUEST)] and r["snapshot"]["frames"][-1]["encrypted"] is True
    taken = next(e for e in r["events"] if e["kind"] == "intercepted")
    assert taken["why"].endswith(LEVEL.more_defences[0].why)  # not the static entry's


@pytest.mark.parametrize("lines, message", [
    (["wait"], "Everyone's traffic went to the real gateway. You captured nothing. Redirect some first."),
    ([SCAN, FOOL_ACCOUNTS, "wait"],
     "Reception's traffic went past you, to the real gateway. Each `wait` is the next workstation's turn."),
    ([FOOL_INTRANET], f"No host known at {INTRANET_IP}. `nmap -sn <network>` finds the hosts."),
    ([f"arp-reply --to {GATEWAY_IP} --claim {RECEPTION_IP}"],
     f"No host known at {GATEWAY_IP}. `nmap -sn <network>` finds the hosts."),
    (["ping 10.0.0.77"], "No host known at 10.0.0.77. `nmap -sn <network>` finds the hosts."),
    ([SCAN, f"arp-reply --to {GATEWAY_IP} --claim {INTRANET_IP}"], LEVEL.wrong_replies["gateway", "intranet"]),
])
def test_a_wrong_try_says_what_is_wrong(lines, message):
    r = play(LEVEL, *lines)[-1]
    assert r["feedback"]["message"] == message and not any(met(r))


def test_an_undiscovered_host_and_an_unused_address_get_the_same_answer():
    real, unused = play(LEVEL, FOOL_INTRANET, f"arp-reply --to 10.0.0.77 --claim {GATEWAY_IP}")
    assert real["feedback"]["message"].replace(INTRANET_IP, "10.0.0.77") == unused["feedback"]["message"]


@pytest.mark.parametrize("attack", [(), (FOOL_ACCOUNTS,), (f"arp-reply --to {GATEWAY_IP} --claim {INTRANET_IP}",)],
                         ids=["no attack", "accounts only", "the wrong direction"])
def test_the_login_is_not_shown_until_it_is_captured(attack):
    for line in ("wait", "explain"):
        rs = play(LEVEL, SCAN, *attack, "wait", "wait", "explain", "wait", "wait", line)
        assert "blue42" not in json.dumps(rs) and "GET /visitors" not in json.dumps(rs)


def test_uncaptured_traffic_is_still_seen_to_pass():
    r = play(LEVEL, "wait")[-1]
    assert r["output"] == ["[sim] reception -> server: unseen traffic delivered",
                           "[sim] server -> reception: unseen traffic delivered"]
    assert {a["label"] for a in r["animations"]} == {"unseen traffic"}


def test_older_levels_still_show_every_packet():
    level = playable()["arp-1"]
    assert "POST /login" in play(level, "wait")[-1]["output"][0]


# ----- nmap -sn ------------------------------------------------------------------

def test_nmap_lists_the_hosts_on_the_lan_and_discovers_them():
    before, r = play(LEVEL, "help", SCAN)
    assert r["output"][:5] == [f"Nmap scan report for {GATEWAY_IP}", "Host is up.", f"MAC Address: {GATEWAY_MAC}",
                               f"Nmap scan report for {ATTACKER_IP}", "Host is up."]
    assert r["output"][5:8] == [f"Nmap scan report for {RECEPTION_IP}", "Host is up.", f"MAC Address: {RECEPTION_MAC}"]
    assert [line.split()[-1] for line in r["output"] if line.startswith("Nmap scan")] == [
        GATEWAY_IP, ATTACKER_IP, RECEPTION_IP, ACCOUNTS_IP, INTRANET_IP]
    assert r["output"][-1] == "Nmap done: 256 IP addresses (5 hosts up)"
    macs = {h["ip"]: h["mac"] for h in r["snapshot"]["hosts"]}
    out = r["output"]
    assert all(out[i + 2] == f"MAC Address: {macs[line.split()[-1]]}" for i, line in enumerate(out)
               if line.startswith("Nmap scan") and ATTACKER_IP not in line)
    assert SERVER_IP not in str(out) and ATTACKER_MAC not in str(out)
    assert {h["name"] for h in before["snapshot"]["hosts"] if h["known"]} == {"server", "attacker"}
    assert all(h["known"] for h in r["snapshot"]["hosts"])
    assert r["events"] == [] and r["snapshot"]["frames"] == []  # it only looks


@pytest.mark.parametrize("network, last", [
    ("203.0.113.0/24", "Nmap done: 256 IP addresses (0 hosts up)"),
    ("192.168.0.0/16", "Nmap done: 65536 IP addresses (0 hosts up)"),
    ("10.0.0.13/32", "Nmap done: 1 IP address (1 host up)"),
    ("10.0.0.9/24", "Nmap done: 256 IP addresses (5 hosts up)"),
])
def test_nmap_on_other_networks(network, last):
    out = play(LEVEL, f"nmap -sn {network}")[-1]["output"]
    assert out[-1] == last and (len(out) == 1) == ("(0 hosts" in last)


@pytest.mark.parametrize("args", ["", "-sn", "10.0.0.0/24", "-sn 10.0.0.0", "-sS 10.0.0.0/24", "-sn 10.0.0.0/33",
                                  "-sn 10.0.0.0/24 -p 80", "-sn 10.0.0/24", "-sn 10.0.0.0/255.255.255.0", "-sn -5/8"])
def test_nmap_takes_one_form_only(args):
    r = play(LEVEL, f"nmap {args}")[-1]
    assert r["status"] == "usage" and r["output"] == ["usage: nmap -sn <network>"]
    assert not any(h["known"] for h in r["snapshot"]["hosts"] if h["name"] == "intranet")


@pytest.mark.parametrize("level_id", OLD_LEVELS)
def test_the_other_levels_do_not_have_nmap(level_id):
    level = playable()[level_id]
    listed, tried, helped, asked = play(level, "help", SCAN, "help nmap", "wait")
    assert "nmap" not in str(listed["snapshot"]["level"]["commands"]) + str(listed["output"])
    assert tried["status"] == "unknown" and tried["output"][0].startswith("nmap is not a command.")
    assert helped["output"][0].startswith("nmap is not a command.")


# ----- the defences ----------------------------------------------------------------

def test_both_defences_are_listed_and_neither_gives_an_address_away():
    start = play(LEVEL, "help")[0]
    level = start["snapshot"]["level"]
    assert [(d["name"], d["label"]) for d in (level["defence"], *level["more_defences"])] == [
        ("Static ARP entries", "prevent"), ("Encryption (HTTPS)", "protect")]
    assert start["snapshot"]["status"]["text"] == "Reception's gateway entry is locked."
    assert level["briefing"] is None and level["has_example"] is False and level["hint_counts"] == [3, 3, 3]
    assert "10.0.0.1" not in json.dumps(start) and "aa:aa:aa:aa:aa:1" not in json.dumps(start)


@pytest.mark.parametrize("level_id", OLD_LEVELS)
def test_the_other_levels_send_nothing_new(level_id):
    level = playable()[level_id]
    snap = play(level, *level.solution)[-1]["snapshot"]
    assert not {"more_defences", "find_tip"} & set(snap["level"]) and "plan" not in snap["topology"]
    assert "Quiet" not in [row["label"] for row in snap["summary"]["rows"]]


# ----- the bonus and the log ---------------------------------------------------------

def logged(tmp_path, level_id, lines):
    log = EventLog(tmp_path / "events.db")
    client = new_client(create_app(log=log, profile="full"), TOKEN)
    client.headers["X-Participant"] = "P001"
    client.post("/api/reset", json={"level": level_id})
    last = [client.post("/api/command", json={"line": line}).json() for line in lines][-1]
    return last, [(row[4], json.loads(row[5])) for row in log.rows()]


@pytest.mark.parametrize("lines, bonus", [(LEVEL.solution, False), (QUIET_SOLUTION, True)])
def test_the_bonus_is_logged_once_with_the_completion(tmp_path, lines, bonus):
    _, rows = logged(tmp_path, "arp-6", lines)
    (done,) = [payload for event, payload in rows if event == "level_complete"]
    assert done["bonus"] is bonus and set(done) == {"seconds", "commands", "hints", "bonus"}
    assert not any("bonus" in payload for event, payload in rows if event != "level_complete")
    assert [p["line"] for e, p in rows if e == "command"][0] == SCAN


@pytest.mark.parametrize("level_id", OLD_LEVELS)
def test_other_levels_log_no_bonus(tmp_path, level_id):
    _, rows = logged(tmp_path, level_id, playable()[level_id].solution)
    (done,) = [payload for event, payload in rows if event == "level_complete"]
    assert set(done) == {"seconds", "commands", "hints"}


def test_the_bonus_does_not_change_after_the_level_is_completed():
    rs = play(LEVEL, *QUIET_SOLUTION, "forward off", "wait", "wait", "wait")
    assert any("Reception's connection timed out." == r["feedback"]["hint"] for r in rs[len(QUIET_SOLUTION):])
    assert quiet(rs[-1]) == [LEVEL.bonus.yes]


# ----- privacy ---------------------------------------------------------------------

@pytest.mark.parametrize("lines", [
    LEVEL.solution, QUIET_SOLUTION, ("wait",) * 4,
    (SCAN, FOOL_ACCOUNTS, f"arp-reply --to {GATEWAY_IP} --claim {ACCOUNTS_IP}", *["wait"] * 3),
], ids=["solution", "quiet", "no attack", "both ways"])
def test_accounts_plain_text_never_leaves_the_server(tmp_path, lines):
    log = EventLog(tmp_path / "events.db")
    app = create_app(log=log, profile="full")
    client = new_client(app, TOKEN)
    client.headers["X-Participant"] = "P001"
    seen = [client.get("/api/levels"), client.post("/api/reset", json={"level": "arp-6"})]
    for line in lines:
        for typed in (line, "explain"):
            seen += [client.post("/api/command", json={"line": typed}), client.get("/api/state")]
    seen += [client.post("/api/command", json={"line": line}) for line in ("help", "arp -a", FOOL_RECEPTION)]
    seen += [client.post("/api/hint", json={"step": step}) for step in (1, 2, 3) for _ in range(4)]
    seen.append(client.post("/api/example"))

    rows = list(log.rows())
    network = app.state.sessions.get(TOKEN).session.network
    assert rows and any(f.encrypted for f in network.frames)
    for text in (SECRET_REQUEST, SECRET_REPLY):
        assert not any(text in r.text or text in json.dumps(r.json(), ensure_ascii=False) for r in seen)
        assert text not in repr(rows) and text not in repr(network)
