# security-playground

A sandboxed network-security playground where students experiment with attacks and defences on a simulated network. The engine models network state as immutable data, applies student actions to produce new states and events, and checks level goals against the result, starting with ARP spoofing and its defences.

## How to run

### Setup

You need Python 3.10 or newer. From the project folder, create a virtual environment and install the dependencies:

```bash
python -m venv .venv
```

On Windows:

```bash
.venv\Scripts\activate
```

On macOS or Linux:

```bash
source .venv/bin/activate
```

Then:

```bash
pip install -r requirements.txt
```

### Run the demo

The browser demo is ARP Level 1 on a single page. Start the server:

```bash
python -m playground.server
```

Then open <http://127.0.0.1:8000>. The page opens straight into the level; there is no menu or login. Press Ctrl+C in the terminal to stop the server.

The server listens on **127.0.0.1 only**, so it can be reached from this computer and nothing else on your network. This is fixed in `playground/server/__main__.py`. Do not start it with `--host 0.0.0.0` or put it behind a public address: it has no accounts and one shared session.

To run the same engine without a browser, `python demo.py` prints the attack with and without the defence, and `python -m playground.shell` starts the terminal version (see [Try it](#try-it)).

### Run the tests

```bash
python -m pytest
```

The tests include a full play-through of Level 1 through the HTTP API (`tests/test_api_golden.py`) and safety tests that check no command can reach the real system (`tests/test_shell_safe.py`, `tests/test_api_safety.py`).

## The browser demo

The page has four parts:

- **Briefing** (left): what the level is about and the goal, with a tick for each part of the goal you have met. The pill at the top right turns green when the level is done. **Reset** starts the level again.
- **Network map** (centre): the victim, the gateway and you (the attacker). Each host has a badge showing its ARP table, which is a teaching view: a real attacker could not see other hosts' tables. The row that the last command changed is highlighted. Links change colour as the attack progresses: green is normal, amber means the victim's ARP entry for the gateway now points at you, red means you have captured its traffic, and a grey dashed link is the path the victim is no longer using. When a packet is sent, a dot travels along the link, and the map updates when it arrives. A line above the map says what changed, or that nothing did.
- **Event log** (under the map): one entry per command, newest first, saying what happened and why. Expand "Why? Show the checks" to see the checks the simulation made.
- **Terminal** (right): the same commands as the terminal version. Type `help` to list them. Up and Down recall earlier commands.

You still have to find your own IP and MAC (`ip addr`) and type them into `arpspoof` yourself.

Once the goal is met, a **Replay with static ARP entry** button appears. It re-runs your winning commands (or the level's recorded solution, if yours can't be used) against a copy of the network where the victim has a locked (static) ARP entry for the gateway. You see the forged reply rejected on the map, the checks behind the rejection in the event log, and the login going to the real gateway. Your own game is not changed: press **Back to your game**, or type a command, to return to it.

## Known limitations

- **Captured traffic is not forwarded.** When the victim's traffic reaches you, it stops there. The map labels this as "captured (not forwarded)". A real man-in-the-middle would pass the traffic on to the gateway so the victim does not notice; the engine does not model forwarding yet.
- **Victim traffic only happens on `wait`.** Time does not pass on its own.
- **One shared session.** Everyone who opens the page uses the same game, and two browser tabs will see each other's moves. Nothing is saved: restarting the server starts a fresh game.
- **The browser replay is watch-only.** It plays back your commands against the defended network; to type commands against the defence yourself, use `python -m playground.shell --defence` (see [The defended replay](#the-defended-replay)).
- **Simulation only.** No packets are sent and no real commands are run. Commands are parsed by the playground's own code against the commands allowed in the level.

## Try it

Start the simulated shell from the project folder:

```bash
python -m playground.shell
```

You play the attacker on a LAN with a victim and a gateway. Everything happens in memory: no packets are sent and your real network is never touched. Lines starting with `[sim]` report what the simulation did. `show-arp` and `explain` start with `[teaching view]`, because a real attacker could not see that information. `wait` lets time pass, and the victim logs in to the gateway. Type `help` for the commands and `exit` to leave.

### The attack

Find your own IP and MAC, find the other hosts, then tell the victim (10.0.0.5) that the gateway's IP (10.0.0.1) is at your MAC:

```text
attacker# ip addr
eth0  ip 10.0.0.9  mac aa:aa:aa:aa:aa:09
attacker# arp-scan -l
10.0.0.1  aa:aa:aa:aa:aa:01
10.0.0.5  aa:aa:aa:aa:aa:05
2 hosts found
attacker# arpspoof -t 10.0.0.5 --mac aa:aa:aa:aa:aa:09 10.0.0.1
sent: 10.0.0.1 is at aa:aa:aa:aa:aa:09
[sim] victim accepts reply: 10.0.0.1 is now at aa:aa:aa:aa:aa:09
attacker# show-arp victim
[teaching view]
10.0.0.1 -> aa:aa:aa:aa:aa:09
attacker# wait
[sim] attacker intercepted 'POST /login user=alice' from victim meant for 10.0.0.1
attacker# tcpdump
10.0.0.5 -> 10.0.0.1: POST /login user=alice
```

### The defended replay

Start again with the defence on. The victim now has a locked (static) ARP entry for the gateway:

```bash
python -m playground.shell --defence
```

```text
attacker# show-arp victim
[teaching view]
10.0.0.1 -> aa:aa:aa:aa:aa:01 (locked)
attacker# arpspoof -t 10.0.0.5 --mac aa:aa:aa:aa:aa:09 10.0.0.1
sent: 10.0.0.1 is at aa:aa:aa:aa:aa:09
[sim] victim rejects reply: 10.0.0.1 is locked to aa:aa:aa:aa:aa:01, refusing aa:aa:aa:aa:aa:09
attacker# explain
[teaching view]
victim rejects reply: 10.0.0.1 is locked to aa:aa:aa:aa:aa:01, refusing aa:aa:aa:aa:aa:09
1. packet is an ARP reply (op=2): yes
2. 10.0.0.1 has a static (locked) entry: yes
3. claimed MAC aa:aa:aa:aa:aa:09 equals locked MAC aa:aa:aa:aa:aa:01: no
4. decision: REJECT
attacker# wait
[sim] victim -> gateway: 'POST /login user=alice' delivered
attacker# tcpdump
no packets captured
```

`explain` shows the checks behind the most recent event, so run it straight after `arpspoof` to see why the attack failed.
