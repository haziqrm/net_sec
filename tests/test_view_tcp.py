"""What the page is told about TCP, on a level built here. The app does not have it."""

import json
import re
from dataclasses import replace
from functools import partial

import pytest

from playground.engine.actions import Connect
from playground.engine.protocols.tcp import CLIENT_SEQ, cookie
from playground.engine.scenarios import build_network
from playground.levels.level import PREVENT, Defence, GoalStep, Level
from playground.levels.registry import MODULES, playable
from playground.server.app import create_app
from playground.server.view import BLOCKS, COOKIES, NOTHING_CHANGED, run_line, snapshot
from playground.shell.commands.tcp import TCP_WHY
from tests.client import new_client

SERVER, CUSTOMER, ME = "203.0.113.7", "203.0.113.50", "198.51.100.9"
SPEC = {
    "server": {"ip": SERVER, "mac": "aa:aa:aa:aa:aa:77", "on_lan": False,
               "tcp": {"ports": (80,), "queue_size": 8, "lifetime": 3}},
    "customer": {"ip": CUSTOMER, "mac": "aa:aa:aa:aa:aa:50", "on_lan": False},
    "attacker": {"ip": ME, "mac": "aa:aa:aa:aa:aa:09", "on_lan": False},
}
REFUSED = {"type": "connection_refused", "host": "customer", "reason": "queue"}
LEVEL = Level(
    id="test-tcp", title="Test: TCP", goal_text="Keep the customer out.",
    goal_steps=(GoalStep("The customer is refused", REFUSED),),
    allowed=("connect", "send-syn", "send-ack", "wait", "explain"),
    scenario=partial(build_network, SPEC), scheduled=(Connect("customer", SERVER, 80),), attacker="attacker",
    roles={"server": "Server", "customer": "Customer", "attacker": "You"},
    layout={"customer": (0, 0), "attacker": (0, 100), "server": (200, 50)}, junctions={"net": (100, 50)},
    links=(("customer-net", "customer", "net"), ("attacker-net", "attacker", "net"), ("net-server", "net", "server")),
    solution=(f"send-syn --to {SERVER} --port 80 --count 12", "wait"),
    known=frozenset({"server", "customer"}), show_tcp=frozenset({"server"}),
)
QUIET = replace(LEVEL, scheduled=())  # nobody but you
SYN = f"send-syn --to {SERVER} --port 80"
ACK = f"send-ack --to {SERVER} --port 80"
CONNECT = f"connect --to {SERVER} --port 80"
LINKS = ("ack_lost", "link_full", "syn_lost", "unsent")
HINT = "A half-open entry is dropped after a few ticks if the ACK never arrives. `wait` lets a tick pass."
COMING = "It is waiting for ACKs that have not come."
NEW_FRAME_KEYS = {"port", "flags", "seq", "ack", "data", "count", "sources"}
OLD_FRAME_KEYS = {"n", "src", "dst", "type", "payload", "broadcast", "encrypted", "fate"}


def play(level, *lines):
    """The final session and the response to each line."""
    s, out = level.new_session(), []
    for line in lines:
        s, r = run_line(level, s, line)
        out.append(r)
    return s, out


def rows(response):
    return response["snapshot"]["frames"]


# ----- feedback --------------------------------------------------------------------

CASES = [
    # lines (the last one counts), level, message, hint, changed
    ((CONNECT,), "success", "You are connected to the server on port 80. The packet panel shows the three packets: "
                            "SYN, SYN/ACK, ACK.", None, True),
    ((f"{SYN} --count 8", CONNECT), "warn",
     "The server had no room for another half-open connection, so it did not answer.", NOTHING_CHANGED, False),
    ((f"connect --to {SERVER} --port 22",), "warn",
     "Nothing listens on that port. The server sent a reset.", NOTHING_CHANGED, False),
    (("connect --to 192.0.2.1 --port 80",), "warn", "No host answers at 192.0.2.1.", NOTHING_CHANGED, False),
    ((SYN,), "success", "The server kept 1 half-open connection. It is waiting for an ACK that has not come.", HINT, True),
    ((f"{SYN} --count 5",), "success", f"The server kept all 5 half-open connections. {COMING}", HINT, True),
    ((f"{SYN} --count 12",), "success", f"The server kept 8 half-open connections and dropped 4. {COMING}", HINT, True),
    ((f"{SYN} --count 7", f"{SYN} --count 2"), "success",
     "The server kept 1 half-open connection and dropped 1. It is waiting for an ACK that has not come.", HINT, True),
    ((f"{SYN} --count 8", SYN), "warn",
     "The server had no room for another half-open connection and dropped the SYN.", NOTHING_CHANGED, False),
    ((f"{SYN} --count 8", f"{SYN} --count 3 --from random"), "warn",
     "The server had no room for another half-open connection and dropped all 3 SYNs.", NOTHING_CHANGED, False),
    ((f"{SYN} --from {CUSTOMER}",), "success",
     "The server kept 1 half-open connection. It is waiting for an ACK that has not come. "
     "The server's reply went to the claimed address, not to you.", HINT, True),
    ((f"{SYN} --from random --count 12",), "success",
     f"The server kept 8 half-open connections and dropped 4. {COMING} "
     "The server's replies went to the claimed addresses, not to you.", HINT, True),
    ((f"{SYN} --from {ME}",), "success",
     "The server kept 1 half-open connection. It is waiting for an ACK that has not come.", HINT, True),
    ((f"send-syn --to {SERVER} --port 22",), "warn",
     "Nothing listens on that port. The server sent a reset.", NOTHING_CHANGED, False),
    ((f"send-syn --to {SERVER} --port 22 --count 3 --from {CUSTOMER}",), "warn",
     "Nothing listens on that port. The server sent 3 resets. The server's replies went to the claimed address, not to you.",
     NOTHING_CHANGED, False),
    (("send-syn --to 192.0.2.1 --port 80",), "warn", "No host answers at 192.0.2.1.", NOTHING_CHANGED, False),
    ((SYN, f"{ACK} --ack 5000001"), "success",
     "The server was waiting for that address, and the number matched. The connection is open.", None, True),
    ((SYN, f"{ACK} --ack 5000002"), "warn",
     "The server ignored it. It was not waiting for that address, or did not expect that number.", NOTHING_CHANGED, False),
    ((SYN, f"{ACK} --ack 5000001 --from {CUSTOMER}"), "warn",
     "The server ignored it. It was not waiting for that address, or did not expect that number.", NOTHING_CHANGED, False),
    (("send-ack --to 192.0.2.1 --port 80 --ack 1",), "warn", "No host answers at 192.0.2.1.", NOTHING_CHANGED, False),
    ((f"{SYN} --count 12", "wait", "wait", "wait"), "info",
     "The server gave up on 8 half-open connections.", None, True),
    ((SYN, "wait", "wait", "wait"), "info", "The server gave up on 1 half-open connection.", None, True),
    ((SYN, "wait"), "info", "Time passed.", NOTHING_CHANGED, False),
]


@pytest.mark.parametrize("lines, level, message, hint, changed", CASES)
def test_the_feedback_says_what_happened(lines, level, message, hint, changed):
    _, out = play(QUIET, *lines)
    fb = out[-1]["feedback"]
    assert fb == {"level": level, "message": message, "hint": hint, "changed": changed}
    assert not re.search(r"\d{4}", json.dumps(fb))


def test_waiting_says_what_the_customer_did():
    _, out = play(replace(LEVEL, goal_steps=()), "wait", f"{SYN} --count 12", "wait", "wait", "wait", "wait")
    refused = "The customer was refused: the server had no room for another half-open connection, so it did not answer."
    said = [(r["feedback"]["level"], r["feedback"]["message"], r["feedback"]["changed"]) for r in (out[0], *out[2:])]
    assert said == [
        ("info", "The customer connected to the server.", True),
        ("info", refused, False), ("info", refused, False),
        ("info", f"{refused} The server gave up on 8 half-open connections.", True),
        ("info", "The customer connected to the server.", True),
    ]


@pytest.mark.parametrize("action, why", [
    (Connect("customer", SERVER, 22), "nothing listens on that port. The server sent a reset."),
    (Connect("customer", "192.0.2.1", 80), "no host answers at 192.0.2.1."),
])
def test_waiting_says_why_a_customer_got_nowhere(action, why):
    _, (r,) = play(replace(LEVEL, scheduled=(action,)), "wait")
    assert r["feedback"]["message"] == f"The customer was refused: {why}"


def test_hosts_are_called_what_the_level_calls_them():
    level = replace(LEVEL, names={"server": "the shop", "customer": "Ada"}, goal_steps=())
    _, out = play(level, "wait", f"{SYN} --from {CUSTOMER}")
    assert out[0]["feedback"]["message"] == "Ada connected to the shop."
    assert out[1]["feedback"]["message"].endswith("The shop's reply went to the claimed address, not to you.")


# ----- the packet panel -----------------------------------------------------------

def test_a_tcp_frame_has_its_own_keys():
    _, (r,) = play(QUIET, CONNECT)
    assert all(set(f) == OLD_FRAME_KEYS | {"port", "flags", "seq", "ack", "data"} for f in rows(r))
    assert [(f["n"], f["flags"], f["port"], f["seq"], f["ack"], f["data"]) for f in rows(r)] == [
        (1, "SYN", 80, 1000, None, None), (2, "SYN/ACK", 80, 5000000, 1001, None), (3, "ACK", 80, 1001, 5000001, None)]
    assert rows(r)[0]["type"] == "TCP" and rows(r)[0]["payload"] == "SYN port 80 seq 1000"


def test_a_flood_is_one_row_and_each_answer_keeps_its_own_number():
    _, (r,) = play(QUIET, f"{SYN} --count 12")
    syns, *answers = rows(r)
    assert (syns["flags"], syns["count"], "sources" in syns) == ("SYN", 12, False)
    # The answers differ in their numbers, so none of them is left out.
    assert [f["flags"] for f in answers] == ["SYN/ACK"] * 8 and len({f["seq"] for f in answers}) == 8
    assert not any("count" in f for f in answers) and [f["n"] for f in rows(r)] == list(range(1, 10))


def test_a_flood_from_random_sources_says_how_many_and_shows_no_answer():
    _, (r,) = play(QUIET, f"{SYN} --count 12 --from random")
    (row,) = rows(r)
    assert (row["flags"], row["count"], row["sources"]) == ("SYN", 12, 12)


def test_two_floods_are_two_rows_and_single_packets_are_never_joined():
    _, out = play(QUIET, f"{SYN} --count 12 --from random", f"{SYN} --count 3 --from random", SYN, SYN)
    assert [f.get("count", 1) for f in rows(out[-1])] == [12, 3, 1, 1]


def test_resets_that_are_the_same_are_one_row():
    _, (r,) = play(QUIET, f"send-syn --to {SERVER} --port 22 --count 5")
    assert [(f["flags"], f["count"]) for f in rows(r)] == [("SYN", 5), ("RST", 5)]


def test_what_you_did_not_see_is_not_there():
    s, out = play(LEVEL, "wait", f"{SYN} --from {CUSTOMER}")
    assert [f["flags"] for f in rows(out[-1])] == ["SYN"]  # neither the customer's visit nor the answer to it
    hidden = {f.segment.seq for f in s.network.frames if f.segment.flags == "SYN/ACK"}
    assert len(hidden) == 2 and not [n for n in hidden for r in out if str(n) in json.dumps(r)]


# ----- the snapshot ---------------------------------------------------------------

def test_the_snapshot_shows_the_servers_the_level_names():
    _, out = play(QUIET, CONNECT, f"{SYN} --count 2 --from {CUSTOMER}", "wait")
    assert out[-1]["snapshot"]["tcp"] == [{
        "name": "server", "queue_size": 8, "lifetime": 3, "connections": 1,
        "half_open": [{"ip": CUSTOMER, "port": 80, "age": 1}] * 2,
    }]


@pytest.mark.parametrize("shown", [(), ("customer",)])
def test_it_has_no_tcp_without_a_server_to_show(shown):
    level = replace(QUIET, show_tcp=frozenset(shown))
    assert "tcp" not in snapshot(level.new_session(), level)


def test_an_address_not_found_yet_is_not_shown():
    level = replace(QUIET, known=frozenset({"server"}))
    s = replace(level.new_session(), network=play(QUIET, f"{SYN} --from {CUSTOMER}")[0].network)
    snap = snapshot(s, level)
    assert snap["tcp"][0]["half_open"][0]["ip"] == "?" and CUSTOMER not in json.dumps(snap["tcp"])


def test_no_sequence_number_leaves_the_server_but_in_a_frame_you_saw():
    lines = (CONNECT, f"{SYN} --count 3", f"{SYN} --from random --count 12", CONNECT, "wait", "wait", "wait", "wait",
             f"{SYN} --from {CUSTOMER}", f"{ACK} --ack 7654321", "explain")
    s, out = play(LEVEL, *lines)
    stack, frames = s.network.host("server").tcp, s.network.frames
    said = {n for f in frames for n in (f.segment.seq, f.segment.ack) if n and n > 1}
    mine = {n for f in frames if "attacker" in f.seen_by for n in (f.segment.seq, f.segment.ack) if n and n > 1}
    counter = {stack.next_isn, stack.isn_step}
    assert len(said - mine) >= 8 and not counter & said
    for r in out:
        in_frames = whole_numbers(r["snapshot"].pop("frames"))
        assert not whole_numbers(r) & (said | counter | {CLIENT_SEQ})
        assert not in_frames & ((said - mine) | counter)


def whole_numbers(value):
    """Every number in it, also inside text, but not the parts of an address."""
    return {int(n) for n in re.findall(r"\d+", re.sub(r"\d+(\.\d+){3}", "", json.dumps(value)))}


# ----- the map ----------------------------------------------------------------------

def moving(response):
    return [(a["label"], a["outcome"], a["count"], a["from"], a["to"]) for a in response["animations"]]


def test_a_flood_is_one_moving_packet():
    _, out = play(QUIET, f"{SYN} --count 12", f"{SYN} --count 3")
    assert out[0]["animations"] == [{"from": "attacker", "to": "server", "kind": "tcp", "outcome": "half_open",
                                     "count": 12, "label": "SYN x12", "path": ["attacker", "net", "server"]}]
    assert moving(out[1]) == [("SYN x3", "dropped", 3, "attacker", "server")]


def test_the_steps_of_a_connection_move_one_after_another():
    _, out = play(QUIET, CONNECT, f"connect --to {SERVER} --port 22", f"{SYN} --count 8", CONNECT,
                  "connect --to 192.0.2.1 --port 80")
    assert moving(out[0]) == [("SYN", "syn", 1, "attacker", "server"), ("SYN/ACK", "half_open", 1, "server", "attacker"),
                              ("ACK", "connected", 1, "attacker", "server")]
    assert moving(out[1]) == [("SYN", "syn", 1, "attacker", "server"), ("RST", "refused", 1, "server", "attacker")]
    assert moving(out[3]) == [("SYN", "dropped", 1, "attacker", "server")]  # a full server does not answer
    assert moving(out[4]) == []


def test_an_ack_and_a_syn_to_a_closed_port_move_once():
    _, out = play(QUIET, SYN, f"{ACK} --ack 5", f"{ACK} --ack 5000001", f"send-syn --to {SERVER} --port 22")
    assert [moving(r)[0][:2] for r in out[1:]] == [("ACK", "dropped"), ("ACK", "connected"), ("SYN", "refused")]
    assert all(len(moving(r)) == 1 for r in out)


def test_the_customers_connection_goes_from_waiting_to_refused_to_connected():
    s, out = play(LEVEL, f"{SYN} --count 12", "wait", "wait", "wait", "wait")
    snaps = [snapshot(LEVEL.new_session(), LEVEL), *(r["snapshot"] for r in out)]
    assert [(f["src"], f["dst"], f["state"], f["reason"]) for snap in snaps for f in snap["flows"]] == [
        ("customer", "server", state, reason) for state, reason in
        [("waiting", None)] * 2 + [("refused", "queue")] * 3 + [("connected", None)]]
    cables = [{l["id"]: (l["state"], l["label"]) for l in snap["links"]} for snap in snaps]
    for state, label, at in (("waiting", None, 0), ("refused", "refused", 2), ("connected", None, 5)):  # said once, at the server
        assert cables[at] == {"customer-net": (state, None), "net-server": (state, label), "attacker-net": ("idle", None)}
    assert [snaps[n]["status"] for n in (0, 2, 5)] == [
        {"state": "normal", "text": "The customer has not connected to the server yet"},
        {"state": "goal", "text": "Goal reached: the server refused the customer"},
        {"state": "goal", "text": "Goal reached: the server refused the customer"}]  # also once the customer gets in


def test_a_customer_who_got_in_before_can_be_refused_later():
    level = replace(LEVEL, goal_steps=())
    _, out = play(level, "wait", f"{SYN} --count 12", "wait")
    assert [r["snapshot"]["flows"][0]["state"] for r in out] == ["connected", "connected", "refused"]
    assert out[-1]["snapshot"]["status"] == {"state": "refused", "text": "The customer was refused by the server"}


def test_the_line_of_a_defence_shows_until_the_customer_has_tried():
    level = replace(LEVEL, defence=Defence("Limit", "Limits.", PREVENT, "Defended", "Because."))
    _, out = play(level, SYN, "wait")
    assert [r["snapshot"]["status"]["text"] for r in out] == ["Defended", "The customer is connected to the server"]


@pytest.mark.parametrize("spec, met", [
    (REFUSED, True),
    ({"type": "connection_ok", "host": "customer"}, False),
    ({"type": "all_of", "goals": [REFUSED, {"type": "connection_ok", "host": "attacker"}]}, True),
])
def test_tcp_goals_are_checked(spec, met):
    level = replace(LEVEL, goal_steps=(GoalStep("Goal", spec),))
    _, out = play(level, *LEVEL.solution)
    assert out[-1]["snapshot"]["goal"]["met"] is met
    assert out[-1]["feedback"]["message"].endswith("Goal complete!") is met


# ----- reasons ----------------------------------------------------------------------------

@pytest.mark.parametrize("lines, kind", [
    ((CONNECT,), "connected"), ((f"{SYN} --count 12",), "syn_sent"), ((SYN, f"{ACK} --ack 5"), "ack_ignored"),
    ((f"{SYN} --count 12", CONNECT), "syn_dropped"), ((SYN, "wait", "wait", "wait"), "expired"),
])
def test_explain_and_the_event_log_give_the_reason(lines, kind):
    _, out = play(QUIET, *lines, "explain")
    assert TCP_WHY[kind] in out[-1]["output"]
    assert TCP_WHY[kind] in [e["why"] for e in out[-2]["events"]]
    assert not re.search(r"\d{4}", " ".join(out[-1]["output"]))


def test_every_event_has_a_reason_without_a_number():
    lines = (CONNECT, f"connect --to {SERVER} --port 22", f"{SYN} --count 12", CONNECT, "wait", "wait", "wait", SYN,
             f"{ACK} --ack 1", f"send-syn --to {SERVER} --port 22", "send-syn --to 192.0.2.1 --port 80",
             "send-ack --to 192.0.2.1 --port 80 --ack 1")
    seen = {e["kind"]: e["why"] for r in play(QUIET, *lines)[1] for e in r["events"]}
    # Those of a blocklist are in test_level_tcp2.py, and those of SYN cookies
    # and of limited links below.
    assert set(seen) | {"ack_opened", *BLOCKS, *COOKIES, *LINKS} == set(TCP_WHY) and all(seen.values())
    assert not re.search(r"\d", " ".join(TCP_WHY.values()))


# ----- everything else is as it was ------------------------------------------------------------

@pytest.mark.parametrize("level_id", [f"arp-{n}" for n in range(1, 7)])
def test_a_level_without_tcp_has_none_of_it(level_id):
    client = new_client(create_app(profile="full"))
    got = [client.post("/api/reset", json={"level": level_id}).json()]
    got += [client.post("/api/command", json={"line": line}).json() for line in playable()[level_id].solution]
    frames = 0
    for r in got:
        assert not {"tcp", "flows"} & set(r["snapshot"])
        assert all(set(f) == OLD_FRAME_KEYS for f in rows(r))
        assert all(a["kind"] != "tcp" and "count" not in a for a in r.get("animations", []))
        frames += len(rows(r))
    assert frames


def test_the_level_here_is_not_in_the_app():
    ids = [entry.id for module in MODULES for entry in module.levels]
    assert LEVEL.id not in ids
    assert not [i for i, level in playable().items() if level.show_tcp and not i.startswith("tcp-")]


# ----- SYN cookies -------------------------------------------------------------------------

COOKIE_SPEC = {**SPEC, "server": {**SPEC["server"], "tcp": {"ports": (80,), "cookies": True}}}
WITH_COOKIES = replace(LEVEL, scenario=partial(build_network, COOKIE_SPEC), defence=Defence(
    "SYN cookies", "It keeps nothing.", PREVENT, "Defended", why="It hides what it needs in the reply.",
    rejected="{host} answered without keeping a record."))


def test_a_server_with_cookies_answers_a_flood_and_keeps_nothing():
    _, (flood, wait, said) = play(WITH_COOKIES, f"{SYN} --from random --count 12", "wait", "explain")
    (server,) = flood["snapshot"]["tcp"]
    assert server["cookies"] is True and server["half_open"] == []
    assert flood["output"] == [f"12 SYNs sent to {SERVER} port 80: the server answered 12 and kept nothing"]
    assert flood["feedback"] == {"level": "warn", "message": "The server answered without keeping a record.",
                                 "hint": NOTHING_CHANGED, "changed": False}
    assert [(a["label"], a["outcome"]) for a in flood["animations"]] == [("SYN x12", "cookie")]
    assert [(a["label"], a["outcome"]) for a in wait["animations"]] == [
        ("SYN", "syn"), ("SYN/ACK", "cookie"), ("ACK", "connected")]
    assert wait["snapshot"]["flows"][0]["state"] == "connected"
    assert flood["events"][0]["why"] == wait["events"][1]["why"] == "It hides what it needs in the reply."


def test_only_such_a_server_says_so():
    assert "cookies" not in play(LEVEL, SYN)[1][0]["snapshot"]["tcp"][0]


def test_a_cookie_is_only_in_the_frames_you_saw():
    s, out = play(WITH_COOKIES, CONNECT, SYN, f"{SYN} --from {CUSTOMER} --count 3", "wait", "explain", f"{ACK} --ack 1")
    secret = {name: cookie(s.network, s.network.host(name).ip, 80) for name in ("attacker", "customer")}
    assert out[0]["snapshot"]["frames"][1]["seq"] == secret["attacker"]
    for r in out:
        assert not re.search(f"{secret['customer']}|{secret['customer'] + 1}", json.dumps(r))
        r["snapshot"]["frames"] = []
        assert not re.search(f"{secret['attacker']}|{secret['attacker'] + 1}", json.dumps(r))


# ----- limited links ------------------------------------------------------------------------

def narrow(level, up=3, down=6, spec=SPEC):
    """The level with links that carry ``up`` packets a tick from you and ``down`` to the server."""
    return replace(level, scenario=partial(build_network, {
        **spec, "attacker": {**spec["attacker"], "uplink": up}, "server": {**spec["server"], "downlink": down}}))


def test_your_link_carries_only_so_much_and_the_page_is_told():
    _, out = play(narrow(WITH_COOKIES, spec=COOKIE_SPEC), f"{SYN} --count 12", SYN, "wait", SYN)
    assert [r["output"][0] for r in out[:2]] == [
        f"3 of 12 SYNs sent to {SERVER} port 80 (your link carries 3 packets a tick): the server answered 3 and kept nothing",
        "nothing sent: your link carries 3 packets a tick, and has carried 3"]
    assert out[0]["feedback"] == {
        "level": "warn", "changed": True, "hint": "The next `wait` ends this tick, and every link is empty again.",
        "message": "3 of 12 SYNs left your machine: your link carries 3 packets a tick. The server answered without "
                   "keeping a record. The server's link carried 3 of 6 packets this tick."}
    assert out[1]["feedback"]["message"] == "Nothing was sent. Your link carries 3 packets a tick, and it has carried them."
    assert out[1]["animations"] == [] and out[1]["snapshot"]["frames"] == out[0]["snapshot"]["frames"]
    used = [{(x["name"], x["way"]): (x["used"], x["limit"], x["lost"]) for x in r["snapshot"]["limits"]} for r in out]
    assert used[0] == used[1] == {("server", "in"): (3, 6, 0), ("attacker", "out"): (3, 3, 0)}
    assert used[2] == {("server", "in"): (0, 6, 0), ("attacker", "out"): (0, 3, 0)}
    assert used[3] == {("server", "in"): (1, 6, 0), ("attacker", "out"): (1, 3, 0)}


def test_a_full_link_loses_what_comes_after():
    goal = (GoalStep("Goal", {"type": "connection_refused", "host": "customer", "reason": "link"}),)
    _, out = play(replace(narrow(LEVEL, up=20, down=6), goal_steps=goal), f"{SYN} --count 7", SYN, CONNECT, "wait", "wait")
    flood, one, mine, wait, later = out
    assert flood["output"] == [f"7 SYNs sent to {SERVER} port 80: the server kept 6 and dropped 0, and its full link lost 1"]
    assert flood["feedback"]["message"].endswith("The server's link carried 6 of 6 packets this tick and lost 1.")
    assert one["output"] == [f"1 SYN sent to {SERVER} port 80: the server's link is full, so it was lost"]
    assert mine["output"] == [f"could not connect to {SERVER} port 80: the server's link is full"]
    assert [[a["outcome"] for a in r["animations"]] for r in out[:4]] == [["lost"]] * 4
    assert wait["snapshot"]["flows"][0]["reason"] == "link" and wait["snapshot"]["goal"]["met"]
    assert wait["feedback"]["message"] == ("The customer was refused: the server's link was full, so its SYN was lost. "
                                           "Goal complete!")
    assert later["snapshot"]["flows"][0]["state"] == "connected" and later["snapshot"]["goal"]["met"]


def test_every_reason_about_a_link_is_given():
    _, out = play(narrow(QUIET, up=4, down=1), SYN, SYN, CONNECT, f"{ACK} --ack 1", SYN)
    seen = {e["kind"]: e["why"] for r in out for e in r["events"]}
    assert set(LINKS) < set(seen) and all(seen.values())
    assert out[3]["feedback"]["message"] == "The server's link is full, so the ACK was lost."


def test_a_level_without_limits_says_nothing_of_them():
    _, out = play(LEVEL, f"{SYN} --count 12", "wait")
    assert all("limits" not in r["snapshot"] and "link" not in r["feedback"]["message"] for r in out)
