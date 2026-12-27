"""UI checks for the browser demo: screenshots of fixed game states, and assertions
about what the page shows and holds.

Drives a headless Chromium browser (Edge or Chrome) through the DevTools protocol,
using only the standard library. The demo must already be running, except for ``study``
and ``instructor``, which start servers of their own.

Usage:
    python -m tools.capture states  <out_dir>   # four states x two sizes
    python -m tools.capture details <out_dir>   # host-details checks and screenshots
    python -m tools.capture layout  <out_dir>   # declutter checks: cards, legend, coach slot
    python -m tools.capture hints   <out_dir>   # hint checks: levels, log lines, dismiss and re-open
    python -m tools.capture example <out_dir>   # worked example: confirm, stepper, exit clean-up
    python -m tools.capture packets <out_dir>   # square packets, trail and arrival outline; reduced motion
    python -m tools.capture defence <out_dir>   # the defence panel, the locked entry, the rejection
    python -m tools.capture terminal <out_dir>  # newest line and prompt stay in view
    python -m tools.capture coach   <out_dir>   # coach card and log line always agree
    python -m tools.capture marks   <out_dir>   # packets, rings and marks never cover host text
    python -m tools.capture tour    <out_dir>   # scenario card and interface tour
    python -m tools.capture navigation <out_dir>  # Home, breadcrumb, leaving a level
    python -m tools.capture menu    <out_dir>   # the main menu
    python -m tools.capture screens <out_dir>   # module and level selection, settings
    python -m tools.capture start   <out_dir>   # the participant code
    python -m tools.capture levels  <out_dir>   # each level's start, command list and goal, played to the end
    python -m tools.capture cards   <out_dir>   # the briefing card and the end-of-level summary
    python -m tools.capture packetpanel <out_dir>  # the list of packets your machine saw
    python -m tools.capture monitor <out_dir>   # Level 4's records and alarms, played to the end
    python -m tools.capture office  <out_dir>   # Level 6's map, defences and both solutions
    python -m tools.capture tcp     <out_dir>   # TCP Level 1: the handshake, the flood, the queue and the win
    python -m tools.capture tcp2    <out_dir>   # TCP Level 2: the blocklist and both ways round it
    python -m tools.capture tcp3    <out_dir>   # TCP Level 3: the links, the amplifier and the ping that wins
    python -m tools.capture study   <out_dir>   # the study profile offers its own levels only (starts its own server)
    python -m tools.capture instructor <out_dir>  # Instructor Mode, off and on (starts its own servers)

Options:
    --url URL          demo address (default http://127.0.0.1:8002/, a server just for the
                       checks: they reset its game over and over, so do not play on it)
    --browser PATH     browser executable (default: find Edge or Chrome)

Every mode but ``states`` exits with status 1 if any check fails.
"""

import argparse
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request

from playground.engine.protocols.traffic import scramble
from playground.levels.arp_level6 import QUIET_SOLUTION
from playground.levels.registry import STUDY, STUDY_LEVELS, playable
from playground.levels.tcp_level2 import CUSTOMER_SOLUTION
from playground.levels.tcp_level3 import OLD_FLOOD

PORT = 9333
THEMES = ("dark",)  # the page has one theme
CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
]
TCP_LEVEL, TCP_LEVEL_2, TCP_LEVEL_3 = (playable()[f"tcp-{n}"] for n in (1, 2, 3))
LEVELS = {n: playable()[f"arp-{n}"] for n in (1, 2, 3, 4, 5, 6)}
SOLUTION = list(LEVELS[1].solution)  # Level 1's: traceroute, ping, arp -a, the forged reply, wait
SCOUT, ATTACK = SOLUTION[:3], SOLUTION[3]
WRONG_WAY = [ATTACK]  # in Level 3 the victim's entry is locked, so this is rejected


# ----- a minimal DevTools websocket client --------------------------------------

# For the checks' own requests: the page's session, so they see the page's game.
SESSION = "{headers: {'X-Session': sessionStorage.getItem('session.token')}}"
# Answers the start screen: practice, without a participant code.
PRACTICE = "sessionStorage.setItem('participant', ''); "


class DevTools:
    """Just enough of a websocket client to talk to a local browser."""

    def __init__(self, url):
        rest = url.split("://", 1)[1]
        hostport, path = rest.split("/", 1)
        host, port = hostport.split(":")
        self.sock = socket.create_connection((host, int(port)))
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\n"
               f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        self.extra = buf.split(b"\r\n\r\n", 1)[1]
        self.next_id = 0

    def _read(self, n):
        while len(self.extra) < n:
            chunk = self.sock.recv(1 << 20)
            if not chunk:
                raise ConnectionError("closed")
            self.extra += chunk
        out, self.extra = self.extra[:n], self.extra[n:]
        return out

    def _send(self, text):
        data = text.encode()
        header = bytearray([0x81])
        n = len(data)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        mask = os.urandom(4)
        header += mask
        self.sock.sendall(bytes(header) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _recv(self):
        message = b""
        while True:
            b1, b2 = self._read(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            message += self._read(n)
            if b1 & 0x80:
                return message.decode()

    def call(self, method, **params):
        self.next_id += 1
        my_id = self.next_id
        self._send(json.dumps({"id": my_id, "method": method, "params": params}))
        while True:
            msg = json.loads(self._recv())
            if msg.get("id") == my_id:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})


class Page:
    def __init__(self, dt, url):
        self.dt = dt
        self.url = url
        # Counts the requests under way, so the checks can wait for the server's answers.
        dt.call("Page.addScriptToEvaluateOnNewDocument", source="""window.__pending = 0; const send = window.fetch;
          window.fetch = (...a) => { window.__pending += 1; return send(...a).finally(() => { window.__pending -= 1; }); };""")

    def eval(self, expr):
        r = self.dt.call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        return r.get("result", {}).get("value")

    def shot(self, path, selector=None):
        params = {"format": "png", "captureBeyondViewport": False}
        if selector:
            params["clip"] = {**self.rect(selector), "scale": 2}
        data = self.dt.call("Page.captureScreenshot", **params)["data"]
        with open(path, "wb") as f:
            f.write(base64.b64decode(data))
        print("wrote", path)

    def rect(self, selector):
        return self.eval(f"""(() => {{ const r = document.querySelector({json.dumps(selector)}).getBoundingClientRect();
            return {{x: r.x, y: r.y, width: r.width, height: r.height}}; }})()""")

    def open(self, theme, width, height, briefing=True, intro=False, at="#/arp/1", start=False):
        """Load the page fresh in a theme and size; the game resets on load.

        The page starts with the briefing closed; ``briefing`` opens it, as most checks
        expect. ``intro`` keeps the first-run scenario card (only the tour checks want it);
        otherwise the page is loaded with ?tour=0, which skips it. ``at`` is the screen
        (the level by default); the briefing is only opened on a level. The start screen
        is answered with "practice", so nothing is logged; ``start`` leaves it to be shown.
        """
        url = self.at(at, "" if intro else "tour=0")
        briefing = briefing and at.count("/") == 2
        self.dt.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        # A headless page never has focus, so focus events would not fire without this.
        self.dt.call("Emulation.setFocusEmulationEnabled", enabled=True)
        # A set-up load at an address of its own, so the real load below is always a full
        # page load (going to the same address again would only change the # part).
        self.dt.call("Page.navigate", url=self.at("", "setup=1"))
        time.sleep(1.2)
        self.eval(f"localStorage.setItem('theme', '{theme}'); ['motion', 'example-speed', 'fx']"
                  ".forEach(k => localStorage.removeItem(k)); sessionStorage.clear(); " + ("" if start else PRACTICE) + "1")
        self.dt.call("Page.navigate", url=url)
        time.sleep(1.5)
        self.ready()
        if briefing:
            self.click("briefing-btn", 0.5)

    def at(self, hash_, query=""):
        """The address of a screen: the server, an optional query, then the # route."""
        return self.url.rstrip("/") + "/" + (f"?{query}" if query else "") + hash_

    def reload(self, wait_s=1.5):
        self.dt.call("Page.reload", ignoreCache=True)
        time.sleep(wait_s)
        self.ready()

    def ready(self):
        """Wait until the screen is drawn and, on a level, the level has arrived."""
        if not self.wait_for("""document.readyState === 'complete' && !!document.querySelector('#root > *') && window.__pending === 0
              && (!!document.getElementById('screen-start') || !/^#\\/(instructor\\/)?\\w+\\/\\d+$/.test(location.hash)
                  || !!document.querySelector('#command-panel .command'))"""):
            print("       the page was not ready after 20 s")

    def type(self, lines):
        """Type lines into the terminal (they queue) and wait until they have all run and
        their packets have landed. Returns the status line."""
        want = self.eval("document.querySelectorAll('#term-out .term-echo').length") + len(lines)
        for line in lines:
            self.send(line)
        self.settle(want)
        return self.eval("document.getElementById('status-line').textContent")

    def send(self, line):
        """Submit a line without waiting for what it does."""
        self.eval("(() => { const i = document.getElementById('term-input'); i.value = %s;"
                  " document.getElementById('term-form').requestSubmit(); return 1; })()" % json.dumps(line))

    def settle(self, echoes=0):
        """Wait until that many commands are in the terminal and no packet has moved for a while."""
        self.eval("""(async () => { const t0 = performance.now(); let quiet = 0;
          while (performance.now() - t0 < 40000 && quiet < 9) {
            await new Promise(r => setTimeout(r, 50));
            const busy = document.querySelectorAll('#term-out .term-echo').length < %d 
              || window.__pending > 0 || document.querySelector('#layer-packets > *');
            quiet = busy ? 0 : quiet + 1; }
          return 1; })()""" % echoes)

    def close_summary(self):
        """Wait for the end-of-level card and close it, staying in the level."""
        self.wait_for("document.getElementById('summary-card').open", 6)
        self.click("summary-close", 0.3)

    def click(self, element_id, wait_s):
        self.eval(f"document.getElementById('{element_id}').click(); 1")
        time.sleep(wait_s)

    def wait_for(self, expr, timeout_s=20):
        """Poll until a JS expression is truthy; returns whether it became so."""
        end = time.time() + timeout_s
        while time.time() < end:
            if self.eval(expr):
                return True
            time.sleep(0.2)
        return False

    KEYS = {"Enter": 13, "Tab": 9, "Escape": 27, "ArrowLeft": 37, "ArrowRight": 39}

    def key(self, name, shift=False, wait_s=0.3):
        """Press a key as the browser would get it from a keyboard."""
        code = self.KEYS[name]
        extra = {"text": chr(13)} if name == "Enter" else {}
        for kind in ("rawKeyDown" if not extra else "keyDown", "keyUp"):
            self.dt.call("Input.dispatchKeyEvent", type=kind, key=name, code=name,
                         windowsVirtualKeyCode=code, modifiers=8 if shift else 0, **(extra if kind != "keyUp" else {}))
        time.sleep(wait_s)

    def text(self, s, wait_s=0.3):
        """Type text into whatever has focus."""
        self.dt.call("Input.insertText", text=s)
        time.sleep(wait_s)

    def mouse(self, x, y):
        self.dt.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
        time.sleep(0.25)


def launch(browser):
    path = browser or next((p for p in CANDIDATES if os.path.exists(p)), None) \
        or shutil.which("msedge") or shutil.which("google-chrome") or shutil.which("chromium")
    if not path:
        sys.exit("No Edge or Chrome found; pass --browser PATH")
    profile = tempfile.mkdtemp(prefix="capture-profile-")
    proc = subprocess.Popen([path, "--headless=new", f"--remote-debugging-port={PORT}",
                             f"--user-data-dir={profile}", "--no-first-run", "--disable-extensions",
                             "--hide-scrollbars", "about:blank"])
    for _ in range(50):
        try:
            pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list"))
            target = next(p for p in pages if p["type"] == "page")
            break
        except Exception:
            time.sleep(0.2)
    else:
        proc.kill()
        sys.exit("Browser did not start")
    dt = DevTools(target["webSocketDebuggerUrl"])
    dt.call("Page.enable")
    dt.call("Network.enable")
    dt.call("Network.setCacheDisabled", cacheDisabled=True)
    return proc, dt, profile


# ----- states: start, mid-attack, goal reached, Level 3's rejection -----------------

def run_states(page, out):
    for theme in THEMES:
        for w, h in ((1280, 720), (1920, 1080)):
            page.open(theme, w, h)
            big = w == 1920
            page.shot(os.path.join(out, f"{theme}-{w}x{h}-1-start.png"))
            if big:
                page.shot(os.path.join(out, f"{theme}-closeup-1-start-drawer-open.png"), ".map-panel")
            page.click("briefing-close", 0.5)
            for name, lines in (("2-mid-attack", SOLUTION[:4]), ("3-goal", SOLUTION[4:])):
                print(" status:", ascii(page.type(lines)))
                if name == "3-goal":
                    page.close_summary()
                page.shot(os.path.join(out, f"{theme}-{w}x{h}-{name}.png"))
                if big:
                    page.shot(os.path.join(out, f"{theme}-closeup-{name}.png"), ".map-panel")
            page.open(theme, w, h, briefing=False, at="#/arp/3")
            page.type(WRONG_WAY)
            page.shot(os.path.join(out, f"{theme}-{w}x{h}-4-rejected.png"))
            if big:
                page.shot(os.path.join(out, f"{theme}-closeup-4-rejected.png"), ".map-panel")
            for n, level in enumerate((TCP_LEVEL, TCP_LEVEL_2, TCP_LEVEL_3), start=1):
                page.open(theme, w, h, briefing=False, at=f"#/tcp/{n}")
                page.shot(os.path.join(out, f"{theme}-{w}x{h}-tcp{n}-1-start.png"))
                page.type(level.solution[:1])
                page.shot(os.path.join(out, f"{theme}-{w}x{h}-tcp{n}-2-mid-attack.png"))
                page.type(level.solution[1:])
                page.close_summary()
                page.shot(os.path.join(out, f"{theme}-{w}x{h}-tcp{n}-3-goal.png"))
    return 0


# ----- details: the host tooltip only shows what has been discovered --------------

IP = r"/\b\d+\.\d+\.\d+\.\d+\b/"
# The gateway's addresses, which every level hides until they are discovered.
GATEWAY_HIDDEN = r"!/\b10\.0\.0\.1\b|aa:aa:aa:aa:aa:01/.test(document.documentElement.outerHTML)"


def run_details(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    def tip():
        return page.eval("(() => { const t = document.getElementById('map-tip'); return t.hidden ? null : t.innerText; })()")

    def hover(host):
        r = page.rect(f"#node-{host} .node-plate")
        page.mouse(r["x"] + r["width"] / 2, r["y"] + r["height"] / 2)
        return tip() or ""

    def away():
        page.mouse(5, 5)

    def clean(what):
        check(page.eval(GATEWAY_HIDDEN), f"{what}: the gateway's addresses are nowhere in the page")

    def inside_map():
        return page.eval("""(() => { const t = document.getElementById('map-tip').getBoundingClientRect();
          const w = document.querySelector('.map-wrap').getBoundingClientRect();
          return t.left >= w.left && t.right <= w.right && t.top >= w.top && t.bottom <= w.bottom; })()""")

    for theme in THEMES:
        print(theme)
        page.open(theme, 1280, 720)

        hover("gateway")
        check(page.eval("""(() => document.getElementById('map-tip').getBoundingClientRect().left >=
          document.getElementById('briefing-drawer').getBoundingClientRect().right)()"""), "tooltip clear of the open drawer")
        check(inside_map(), "tooltip inside the map area (drawer open)")
        away()
        page.click("briefing-close", 0.5)

        # Your own address and the victim's are given; the gateway is for you to find.
        clean("start")
        t = hover("attacker")
        check("10.0.0.9" in t and "aa:aa:aa:aa:aa:09" in t and "captured" in t and "your ARP table" in t,
              "start: YOU shows your address, ARP table and captured count")
        t = hover("victim")
        check("10.0.0.5" in t and "teaching view" in t, "start: the victim shows its address and its ARP table (teaching view)")
        clean("start, victim's tooltip open")
        t = hover("server")
        check("203.0.113.7" in t and "MAC" not in t, "start: the server shows its IP and no MAC (it is not on this network)")
        t = hover("gateway")
        check("Not discovered yet." in t and page.eval(f"!{IP}.test(document.getElementById('map-tip').innerText)"),
              "start: the gateway says not discovered, without an address")
        clean("start, gateway's tooltip open")
        page.shot(os.path.join(out, f"{theme}-1280x720-tip-1-undiscovered.png"))
        page.shot(os.path.join(out, f"{theme}-closeup-tip-1-undiscovered.png"), ".map-panel")

        # Keyboard focus and Esc (move the pointer away first so a hover tooltip isn't counted).
        away()
        check(page.eval("document.getElementById('map-tip').hidden"), "pointer away: tooltip closed")
        r = page.eval("""(() => { document.getElementById('node-gateway').focus();
          const open = !document.getElementById('map-tip').hidden;
          const linked = document.getElementById('node-gateway').getAttribute('aria-describedby') === 'map-tip';
          document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}));
          return {open, linked, closed: document.getElementById('map-tip').hidden}; })()""")
        check(r["open"] and r["linked"], "focus opens the tooltip, linked by aria-describedby")
        check(r["closed"], "Esc closes the tooltip")
        check(page.eval("document.querySelectorAll('#map [title], #map title').length === 0"), "no native titles on the map")

        # Finding the gateway: the open tooltip refreshes from the new snapshot.
        hover("gateway")
        page.type(SCOUT)
        t = tip() or ""
        check("10.0.0.1" in t and "aa:aa:aa:aa:aa:01" in t, "traceroute and ping: the open gateway tooltip refreshed with its IP and MAC")
        check(inside_map(), "gateway tooltip inside the map area")
        page.shot(os.path.join(out, f"{theme}-1280x720-tip-2-discovered.png"))
        page.shot(os.path.join(out, f"{theme}-closeup-tip-2-discovered.png"), ".map-panel")
        t = hover("attacker")
        check("10.0.0.1" in t and "dynamic" in t, "YOU: your own table now has the gateway, as a dynamic entry")

        # Reset hides it again.
        away()
        page.click("reset-btn", 1.0)
        clean("reset")
        check("Not discovered yet." in hover("gateway"), "reset: the gateway is hidden again")
        away()

        # Tap toggles on touch.
        page.dt.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=1)
        r = page.rect("#node-gateway .node-plate")
        pt = [{"x": r["x"] + r["width"] / 2, "y": r["y"] + r["height"] / 2}]
        for n in range(2):
            page.dt.call("Input.dispatchTouchEvent", type="touchStart", touchPoints=pt)
            page.dt.call("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
            time.sleep(0.4)
            if n == 0:
                t = tip()
                check(t is not None and "Not discovered yet." in t, "tap opens the gateway tooltip")
        check(tip() is None, "second tap closes it")
        page.dt.call("Emulation.setTouchEmulationEnabled", enabled=False)

        # A locked entry says so.
        page.open(theme, 1280, 720, briefing=False, at="#/arp/3")
        clean("level 3 start")
        check("static (locked)" in hover("victim"), "level 3: the victim's entry is static (locked)")
        away()

    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- layout: only the victim's card, legend of present states, coach slot ---------

# The cable states the legend lists.
LEGEND = "[...document.querySelectorAll('.legend [data-state]')].map(e => e.dataset.state).join(',')"
# The size on screen of the map's smallest text (19 units).
MAP_TEXT_PX = """(() => { const m = document.getElementById('map'), b = m.getBoundingClientRect();
  const [, , w, h] = m.getAttribute('viewBox').split(' ').map(Number); return 19 * Math.min(b.width / w, b.height / h); })()"""

# Whether the given elements sit flat in their panel: no fill of their own, no side
# borders and no rounded box (dividers above or below are fine).
FLAT = """[%s].every(s => { const e = document.querySelector(s); if (!e) return false;
  const c = getComputedStyle(e);
  return /rgba\\(0, 0, 0, 0\\)|transparent/.test(c.backgroundColor) && parseFloat(c.borderLeftWidth) === 0
    && parseFloat(c.borderRightWidth) === 0 && parseFloat(c.borderTopLeftRadius) === 0 && c.boxShadow === 'none'; })"""


# Interface parts that use red for text, a border or a fill. Red is kept for Reset (and
# for the blocked-reply marker on the map, which is not part of the interface).
RED_PARTS = """(() => { const probe = document.createElement('i'); document.body.appendChild(probe);
  probe.style.color = 'var(--red)'; const red = getComputedStyle(probe).color; probe.remove();
  return [...document.querySelectorAll('body *')].filter(e => {
    const c = getComputedStyle(e);
    return !e.closest('#map') && [c.color, c.borderTopColor, c.backgroundColor].includes(red); })
    .map(e => e.id || e.className); })()"""


def run_layout(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    term_h = "document.getElementById('term').getBoundingClientRect().height"
    legend = LEGEND
    for theme in THEMES:
        print(theme)
        page.open(theme, 1280, 720)
        page.click("briefing-close", 0.5)
        h0 = page.eval(term_h)
        check(page.eval("document.getElementById('coach').hidden"), "start: coach slot hidden")
        check(page.eval("document.getElementById('coach').getBoundingClientRect().height === 0"), "start: coach slot takes no space")
        check(page.eval("[...document.querySelectorAll('#layer-badges .badge')].map(e => e.id).join()") == "badge-victim,badge-gateway",
              "the victim's and the gateway's ARP cards are on the map, not your own")
        check(page.eval("!!document.getElementById('captured-counter')"), "captured counter beside YOU")
        check(page.eval("!document.querySelector('.teaching')"), "no teaching-view tag")
        check(page.eval(legend) == "normal", "start: legend shows normal only")
        page.shot(os.path.join(out, f"{theme}-1280x720-1-start.png"))

        page.type(SCOUT)
        check(not page.eval("document.getElementById('coach').hidden"), "a command: coach shows feedback")
        page.type([ATTACK])
        check(page.eval(legend) == "normal,poisoned", f"mid-attack: legend shows normal, poisoned ({page.eval(legend)})")
        page.shot(os.path.join(out, f"{theme}-1280x720-2-mid-attack.png"))
        page.type(SOLUTION[4:])
        page.close_summary()
        check(page.eval(legend) == "normal,intercepted", f"goal: legend shows normal, intercepted ({page.eval(legend)})")
        check("captured: 1" in page.eval("document.getElementById('captured-counter').textContent"), "goal: counter shows 1")
        page.shot(os.path.join(out, f"{theme}-1280x720-3-goal.png"))
        page.shot(os.path.join(out, f"{theme}-closeup-terminal-coach.png"), ".terminal-panel")
        # No coloured left-edge stripes anywhere: no element whose left border is
        # thicker than its right one, and no bar drawn at the left of a changed ARP row.
        page.eval("[...document.querySelectorAll('#log details')].forEach(d => d.open = true); 1")
        stripes = page.eval("""[...document.querySelectorAll('body *')].filter(el => {
            const c = getComputedStyle(el); const l = parseFloat(c.borderLeftWidth), r = parseFloat(c.borderRightWidth);
            return c.borderLeftStyle !== 'none' && l > r; }).map(el => el.id || el.className.baseVal || el.className)""")
        check(stripes == [] and page.eval("!document.querySelector('.row-changed-bar')"),
              "no left-edge accent stripes (log rows, event rows, coach card, ARP card)" + (f": {stripes[:5]}" if stripes else ""))
        chrome = page.eval(RED_PARTS)
        check(chrome == ["reset-btn"], f"red is only on Reset at the goal ({chrome})")
        # Drawn marks, not glyphs: no ✓ ✗ ▸ ○ as text, and the log's expanders, the goal
        # line's tick and the goal steps are drawn.
        check(page.eval("""!/[\u2713\u2717\u25B8\u25CB]/.test(document.body.textContent)
            && [...document.querySelectorAll('summary.log-line')].every(s => getComputedStyle(s, '::before').content === 'none'
                && !!s.querySelector('svg.log-chevron path'))
            && !!document.querySelector('#goal-line svg.goal-mark path')
            && document.querySelectorAll('#goal-steps li svg.goal-mark').length === document.querySelectorAll('#goal-steps li').length"""),
              "drawn marks: no glyph icons; chevrons, the goal tick and the step marks are drawn")
        # Square corners everywhere but the CRT screen itself and the glass over it.
        radii = page.eval("""(() => { const seen = new Set();
            for (const e of document.querySelectorAll('body *:not(#screen, .glass)')) {
              const r = parseFloat(getComputedStyle(e).borderTopLeftRadius); if (r) seen.add(r); }
            for (const e of document.querySelectorAll('#map rect[rx]')) seen.add(+e.getAttribute('rx'));
            return [...seen].sort((a, b) => a - b); })()""")
        check(radii == [], f"square corners everywhere ({radii})")
        # Glows and filters belong to the CRT screen only (crt.css), and never blur text to read.
        glows = page.eval("""[...document.querySelectorAll('body *:not(.crt *)')].filter(e => {
            const c = getComputedStyle(e);
            return (c.filter !== 'none' && !c.filter.includes('#crt-')) || /rgba?\\([^)]*\\) 0px 0px [1-9][^,]*px(?! inset)$/.test(c.boxShadow); })
          .map(e => e.id || (e.className.baseVal ?? e.className))""")
        check(glows == [], "no box glows or stray filters" + (f": {glows[:5]}" if glows else ""))
        wobbly = page.eval("""['#term', '#log', '#status-line'].filter(s => {
            for (let e = document.querySelector(s); e.id !== 'screen'; e = e.parentElement)
              if (getComputedStyle(e).filter !== 'none') return true;
            return false; })""")
        check(wobbly == [], f"terminal, log and status text stay out of the wobble ({wobbly})")
        r = page.eval("""(() => { const css = (s) => getComputedStyle(document.querySelector(s));
            return {curve: css('#screen').filter.includes('#crt-'), inside: !!document.querySelector('#screen > .crt'),
              clicks: [css('.crt').pointerEvents, css('.glass').pointerEvents]}; })()""")
        check(r == {"curve": True, "inside": True, "clicks": ["none", "none"]},
              f"the screen is curved with its layers inside, and clicks go through them ({r})")
        moving = """(async () => { const at = () => document.querySelector('.signal').getAttribute('stroke-dashoffset');
            const a = at(); await new Promise(r => setTimeout(r, 300)); return at() !== a; })()"""
        check(page.eval(moving), "effects on: the signal runs along the cables")
        page.eval("document.documentElement.setAttribute('data-motion', 'reduce'); 1")
        time.sleep(0.2)
        check(not page.eval(moving) and page.eval("getComputedStyle(document.getElementById('screen')).filter !== 'none'"),
              "reduced motion: nothing moves, the curve stays")
        page.eval("document.documentElement.setAttribute('data-motion', 'full'); 1")
        page.click("fx-btn", 0.2)
        check(not page.eval(moving) and page.eval("getComputedStyle(document.getElementById('screen')).filter === 'none'"
              " && getComputedStyle(document.querySelector('.glass')).display === 'none'"), "FX button: effects off, flat and still")
        page.click("fx-btn", 0.2)
        check(page.eval(moving), "FX button: effects on again")
        # Type: one monospace face throughout, the map included, and it has loaded.
        fonts = page.eval("""(() => [...document.querySelectorAll('body, .map-panel h2, #status-line, #log .log-text, '
            + '#node-victim .node-role, #node-victim .node-addr, #term')]
          .filter(e => !/^"?VCR OSD Mono/.test(getComputedStyle(e).fontFamily) || !document.fonts.check("16px VCR OSD Mono")).map(e => e.id || e.tagName))()""")
        check(fonts == [], "type: the pixel font throughout, loaded" + (f": {fonts}" if fonts else ""))
        page.eval("[...document.querySelectorAll('#log details')].forEach(d => d.open = false);"
                  " const l = document.getElementById('log'); l.scrollTop = l.scrollHeight; 1")
        time.sleep(0.2)
        page.shot(os.path.join(out, f"{theme}-closeup-event-log.png"), ".log-panel")

        check(page.eval(FLAT % "'#coach'"), "no card in a card: the coach slot is set off by dividers, not boxed")
        page.eval("document.querySelector('#coach .coach-close').click(); 1")
        time.sleep(0.3)
        check(abs(page.eval(term_h) - h0) < 0.5, "dismissed: terminal back to its full height")
        page.click("reset-btn", 1.0)
        page.click("example-btn", 0.4)
        page.click("example-confirm", 1.0)
        check(page.eval(FLAT % "'#replay-banner', '#stepper'"), "no card in a card: the example's banner and stepper are not boxed")
        chrome = page.eval(RED_PARTS)
        check(chrome == ["reset-btn"], f"red is only on Reset in the worked example ({chrome})")
        page.shot(os.path.join(out, f"{theme}-1280x720-4-example.png"))

        # Sizes: the 1440x1024 design is scaled to fit and keeps its shape, so the shares
        # are the same at every size. ``empty`` is the share of the map's area that its
        # drawing (kept in proportion) does not cover.
        for w, h in ((1920, 1080), (1280, 720)):
            page.open(theme, w, h, briefing=False)
            r = page.eval("""(() => {
              const m = document.getElementById('map').getBoundingClientRect();
              const [, , vw, vh] = document.getElementById('map').getAttribute('viewBox').split(' ').map(Number);
              const s = Math.min(m.width / vw, m.height / vh);
              const de = document.documentElement, root = document.getElementById('root').getBoundingClientRect();
              return {shape: root.width / root.height, full: Math.max(root.width / innerWidth, root.height / innerHeight),
                      log: document.querySelector('.log-panel').getBoundingClientRect().height / root.height,
                      empty: 1 - (vw * s * vh * s) / (m.width * m.height), term: document.getElementById('term').getBoundingClientRect().width,
                      fits: de.scrollWidth <= innerWidth && de.scrollHeight <= innerHeight}; })()""")
            where = f"{w}x{h}"
            check(abs(r["shape"] - 1440 / 1024) < 0.01 and abs(r["full"] - 1) < 0.01,
                  f"{where}: the design keeps its shape and is as large as fits ({r['shape']:.3f}, {r['full']:.3f})")
            check(0.18 <= r["log"] <= 0.21 and r["empty"] < 0.3,
                  f"{where}: the level's proportions (log {r['log']:.3f}, map {r['empty']:.3f} empty)")
            check(r["term"] >= 360, f"{where}: the terminal keeps a usable width ({r['term']:.0f}px)")
            check(r["fits"], f"{where}: the level fits the window")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- hints: graded hints in the coach slot ----------------------------------------

def run_hints(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    coach = "document.getElementById('coach')"
    label = f"{coach}.querySelector('.coach-label')?.textContent || ''"
    used = "[...document.querySelectorAll('#log .log-line')].filter(e => e.textContent.includes('Hint used')).map(e => e.textContent)"
    addr = r"/\d{1,3}(\.\d{1,3}){3}|([0-9a-f]{2}:){2,}/i"
    for theme in THEMES:
        print(theme)
        page.open(theme, 1280, 720)
        page.click("briefing-close", 0.5)
        check(not page.eval("document.getElementById('hint-btn').disabled"), "start: Hint button enabled")
        page.click("hint-btn", 0.4)
        check(page.eval(label) == "Hint 1 of 3", "Hint opens level 1")
        check("one machine on its own network" in page.eval(f"{coach}.innerText"), "level 1 is step 1's nudge")
        check(any("Hint used (step 1, level 1)" in t for t in page.eval(used)), "log: Hint used (step 1, level 1)")
        check(page.eval(f"!{addr}.test({coach}.innerText)"), "level 1: no IP or MAC in the hint")
        page.shot(os.path.join(out, f"{theme}-1280x720-hint-level1.png"))

        page.click("next-hint-btn", 0.4)
        check(page.eval(label) == "Hint 2 of 3", "Next hint shows Hint 2 of 3")
        check(any("Hint used (step 1, level 2)" in t for t in page.eval(used)), "log: Hint used (step 1, level 2)")
        page.eval(f"{coach}.querySelector('.coach-close').click(); 1")
        time.sleep(0.3)
        check(page.eval(f"{coach}.hidden"), "Dismiss hides the hint")
        page.click("hint-btn", 0.4)
        check(page.eval(label) == "Hint 2 of 3", "Hint again re-opens level 2")
        check(len(page.eval(used)) == 2, "re-opening does not log or record again")

        page.click("next-hint-btn", 0.4)
        check(page.eval(label) == "Hint 3 of 3", "Next hint shows Hint 3 of 3")
        check(page.eval(f"{coach}.querySelector('code')?.textContent") == "arp-reply --to <victim-ip> --claim <router-ip>",
              "level 3: the shape of the command, as code")
        check(page.eval("!document.getElementById('next-hint-btn')"), "level 3: no Next hint button")
        check("Last hint" in page.eval(f"{coach}.innerText") and page.eval("!!document.getElementById('hint-example-btn')"),
              "level 3: last-hint note and worked-example offer")
        check(page.eval(f"!{addr}.test({coach}.innerText)"), "level 3: no IP or MAC in the hint")
        check(page.eval(f"{coach}.scrollHeight <= {coach}.clientHeight + 1"), "level 3: card fits without scrolling")
        page.shot(os.path.join(out, f"{theme}-1280x720-hint-level3.png"))
        page.shot(os.path.join(out, f"{theme}-closeup-hint-level3.png"), ".terminal-panel")

        page.type(SOLUTION[:1])
        check(page.eval(label) == "Hint 3 of 3", "a command keeps the hint while its step is unmet")
        page.type(SOLUTION[1:4])
        check(page.eval(label) == "Last command", "step met: the coach shows the feedback instead")
        page.click("hint-btn", 0.4)
        check(page.eval(label) == "Hint 1 of 1" and "Nothing arrives until" in page.eval(f"{coach}.innerText"),
              "Hint now opens step 2, which has one hint")
        check(any("Hint used (step 2, level 1)" in t for t in page.eval(used)), "log: Hint used (step 2, level 1)")
        page.type(SOLUTION[4:])
        page.close_summary()
        check(page.eval("document.getElementById('goal-line').classList.contains('met')")
              and page.eval("document.getElementById('hint-btn').disabled"), "goal met: Hint button disabled")
        page.click("reset-btn", 1)
        page.click("hint-btn", 0.4)
        check(page.eval(label) == "Hint 1 of 3" and "one machine on its own network" in page.eval(f"{coach}.innerText"),
              "reset: Hint starts again at step 1, level 1")

        # A level without a worked example does not offer one.
        page.open(theme, 1280, 720, briefing=False, at="#/arp/3")
        page.click("hint-btn", 0.4)
        while page.eval("!!document.getElementById('next-hint-btn')"):
            page.click("next-hint-btn", 0.4)
        check("Last hint" in page.eval(f"{coach}.innerText") and page.eval(
            "!document.getElementById('hint-example-btn') && !document.getElementById('example-btn')"),
            "a level without a worked example offers none, on the last hint or beside it")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- worked example: confirm, stepper, captions, exit clean-up --------------------

# Presses Next and samples the step every 25 ms: the banner, the step's echo line (text
# and whether it is still being typed) and how many output lines follow it.
PACE_PROBE = """(async () => {
  document.getElementById('walk-next').click();
  const t0 = performance.now(), out = [];
  const before = document.querySelectorAll('#term-out > div').length;
  while (performance.now() - t0 < %d) {
    const lines = [...document.querySelectorAll('#term-out > div')].slice(before);
    const i = lines.findIndex(l => l.querySelector('.prompt'));
    const echo = i < 0 ? null : lines[i];
    out.push({t: Math.round(performance.now() - t0),
      pos: document.getElementById('walk-pos')?.textContent, title: document.getElementById('walk-title')?.textContent,
      echo: echo ? echo.textContent.replace(echo.querySelector('.prompt').textContent, '').trim() : null,
      typing: !!(echo && echo.classList.contains('typing')), out: i < 0 ? 0 : lines.length - i - 1});
    await new Promise(r => setTimeout(r, 25));
  }
  return out; })()"""

# How long the next packet is on the cable, and its label.
TRIP_PROBE = """(async () => {
  const dot = () => document.querySelector('#layer-packets .packet-dot');
  const t0 = performance.now();
  while (!dot() && performance.now() - t0 < 15000) await new Promise(r => setTimeout(r, 20));
  const label = document.querySelector('#layer-packets .packet-label')?.textContent || '';
  const t1 = performance.now();
  while (dot() && performance.now() - t1 < 10000) await new Promise(r => setTimeout(r, 20));
  return {label, ms: Math.round(performance.now() - t1)}; })()"""


def run_example(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    state = f"fetch('/api/state', {SESSION}).then(r => r.text())"
    pos = "(document.getElementById('walk-pos')?.textContent || '')"
    term = "document.getElementById('term-out').innerText"
    examples_in_term = f"({term}.match(/\\[example\\] attacker#/g) || []).length"
    examples_in_log = "[...document.querySelectorAll('#log .log-cmd')].filter(e => e.textContent.startsWith('EXAMPLE')).length"
    dialog_open = "document.getElementById('example-dialog').open"
    title = "(document.getElementById('walk-title')?.textContent || '')"
    caption = "(document.getElementById('replay-text')?.textContent || '')"
    checked = "document.querySelector('.speed [aria-checked=\"true\"]')?.id || ''"
    first_line = SOLUTION[0]
    of = f"of {len(SOLUTION)}"

    def done_at(n):
        return f"{pos} === 'Step {n} {of}' && document.getElementById('walk-next')?.disabled === false"

    def step_to(n):
        page.click("walk-next", 0.1)
        return page.wait_for(done_at(n), 40)

    def shows(host, text):
        return page.eval(f"document.querySelector('#node-{host}').textContent.includes({json.dumps(text)})")

    def tip(host):
        page.eval(f"document.getElementById('node-{host}').focus(); 1")
        time.sleep(0.2)
        t = page.eval("document.getElementById('map-tip').hidden ? '' : document.getElementById('map-tip').innerText")
        page.eval("document.activeElement.blur(); 1")
        return t or ""

    def run_gating():
        """Discovery in the worked example: the gateway starts hidden, as in a new game."""
        page.click("example-btn", 0.4)
        page.click("example-confirm", 1.0)
        check(page.eval(GATEWAY_HIDDEN) and shows("gateway", "IP ?") and "Not discovered" in tip("gateway"),
              "example ready: the gateway's addresses are nowhere in the page")
        page.click("speed-normal", 0.1)
        check(step_to(1), "step 1 (traceroute) done")
        check(shows("gateway", "10.0.0.1") and "10.0.0.1" in tip("gateway"), "after step 1: the gateway shows its address, tooltip too")
        check(page.eval("!!document.querySelector('#node-gateway .spot-ring')"), "after step 1: the gateway is highlighted")
        check("first hop is 10.0.0.1" in page.eval("document.getElementById('coach').innerText"), "after step 1: the card says what it found")
        page.click("walk-back", 0.5)
        check(shows("gateway", "IP ?") and "Not discovered" in tip("gateway"), "Back to the start: the gateway is hidden again")
        page.click("walk-exit", 1.0)
        check(page.eval(GATEWAY_HIDDEN), "exit: nothing the example revealed is left in the page")
        check(page.eval(state) == fresh, "the example did not change the live game")

    for theme in THEMES:
        print(theme)
        page.open(theme, 1280, 720)
        page.click("briefing-close", 0.5)
        fresh = page.eval(state)
        run_gating()
        page.type(["ping 10.0.0.5"])
        before = page.eval(state)

        page.click("example-btn", 0.4)
        check(page.eval(dialog_open), "Worked Example asks to confirm first")
        check("full solution" in page.eval("document.getElementById('example-dialog').innerText"), "dialog says it shows the full solution")
        page.shot(os.path.join(out, f"{theme}-1280x720-1-confirm.png"))
        page.click("example-cancel", 0.4)
        check(not page.eval(dialog_open) and page.eval("!document.getElementById('stepper')"), "Cancel closes it and starts nothing")

        page.click("example-btn", 0.4)
        page.click("example-confirm", 1.0)
        check(page.eval("!!document.querySelector('#replay-banner:not([hidden]) .walk-head')"), "banner: the large step banner")
        check(page.eval(title) == "Worked example" and page.eval(pos) == f"Ready: {len(SOLUTION)} steps",
              f"banner: Worked example, Ready ({page.eval(pos)})")
        check("Press Play" in page.eval(caption), "banner says how to start")
        check(page.eval("document.getElementById('coach').hidden"), "no coach card before the first step")
        check(page.eval(checked) == "speed-slow", "speed: Slow by default")
        check(page.eval("document.getElementById('walk-auto')?.textContent") == "Play", "Play button")
        check(page.eval("document.getElementById('term-input').disabled"), "terminal is read-only")
        check(page.eval("[...document.querySelectorAll('#command-panel button')].every(b => b.disabled)"), "the command list is off too")
        check(page.eval("document.getElementById('hint-btn').disabled && document.getElementById('example-btn').disabled"),
              "Hint and Worked Example disabled during the example")
        check(page.eval("document.getElementById('walk-back').disabled"), "Back disabled at the start")

        # Step 1 at Slow: the banner holds, the command is typed, a pause, then the output.
        tl = page.eval(PACE_PROBE % 6000)
        echo_at = next((x["t"] for x in tl if x["echo"] is not None), None)
        partial = [x for x in tl if x["echo"] is not None and x["typing"] and 0 < len(x["echo"]) < len(first_line)]
        typed_at = next((x["t"] for x in tl if x["echo"] == first_line and not x["typing"]), None)
        out_at = [next((x["t"] for x in tl if x["out"] >= k), None) for k in (1, 2)]
        first = next(x for x in tl if x["t"] >= 100)
        check(first["pos"] == f"Step 1 {of}" and first["title"] == "Find the way out" and first["echo"] is None,
              "step 1: banner shows at once, before the command")
        check(echo_at is not None and echo_at >= 1300, f"step 1: banner held before typing ({echo_at} ms)")
        check(len(partial) >= 5, "step 1: the command is typed a character at a time")
        each = None if None in (typed_at, echo_at) else (typed_at - echo_at) / len(first_line)
        check(each is not None and 30 <= each <= 85, f"step 1: a steady typing pace ({each} ms a character)")
        check(None not in out_at and typed_at is not None and out_at[0] - typed_at >= 850, f"step 1: a pause before the output ({out_at} ms)")
        check(None not in out_at and out_at[1] - out_at[0] >= 180, f"step 1: output lines about 250 ms apart ({out_at})")
        check(page.wait_for(done_at(1), 30), "step 1 done")

        page.click("speed-normal", 0.1)
        check(step_to(2) and step_to(3), "steps 2 and 3 done")
        check(page.eval(examples_in_term) == 3 and page.eval(examples_in_log) == 3, "3 example commands in the terminal and the log")
        page.click("speed-slow", 0.1)

        # Step 4: the typed command explained, the forged reply labelled, the table before and after.
        page.click("walk-next", 0.1)
        check(page.eval(title) == "Answer for the gateway", "step 4: title Answer for the gateway")
        check(page.eval("document.getElementById('map').classList.contains('spotlit') && !!document.querySelector('#node-victim .spot-ring')"),
              "step 4: spotlight on the victim")
        check(page.wait_for("!!document.getElementById('coach-notes')", 10), "step 4: notes on the typed command")
        notes = page.eval("document.getElementById('coach-notes')?.innerText || ''")
        check("the victim" in notes and "the IP I say is mine" in notes, "step 4: who gets the reply, and the IP I say is mine")
        trip = page.eval(TRIP_PROBE)
        check(trip["label"] == "I am 10.0.0.1, at ..:09", f"step 4: the packet says what it claims ({trip['label']})")
        check(trip["ms"] >= 1700, f"step 4: packet at half speed ({trip['ms']} ms on the cable)")
        check(page.wait_for(done_at(4), 20), "step 4 done")
        change = page.eval("document.getElementById('coach-change')?.innerText || ''")
        check("before" in change and "10.0.0.1 → ..:01" in change and "after" in change and "10.0.0.1 → ..:09" in change,
              "step 4: victim's ARP entry shown before -> after")
        check(page.eval("!!document.querySelector('#badge-victim .spot-ring')"), "step 4: the victim's ARP card is outlined")
        check(page.eval("""(() => { const g = document.querySelector('#node-gateway');
            return +getComputedStyle(g.querySelector('.node-icon')).opacity < 0.5
              && +getComputedStyle(g.querySelector('.node-addr')).opacity === 1; })()"""),
              "step 4: the rest of the map dimmed, its text not")
        page.shot(os.path.join(out, f"{theme}-1280x720-step4-after.png"))
        px = page.eval(MAP_TEXT_PX)
        check(px >= 10.5, f"step 4: the banner leaves the map's smallest text readable ({px:.1f}px)")

        page.click("walk-back", 0.5)
        check(page.eval(pos) == f"Step 3 {of}" and page.eval(title) == "Look at your own table", "Back goes to step 3")
        check(page.eval(examples_in_term) == 3 and page.eval(examples_in_log) == 3, "Back removes step 4's terminal and log lines")
        check(page.eval(LEGEND) == "normal", "Back redraws step 3's map (not poisoned)")

        # Normal is quicker; then the last step: the login now goes to the attacker.
        page.click("speed-normal", 0.1)
        check(page.eval(checked) == "speed-normal", "speed: Normal selected")
        t0 = time.time()
        check(step_to(4), "Normal reaches step 4 again")
        check(time.time() - t0 < 7, f"Normal is quicker ({time.time() - t0:.1f} s for step 4)")

        # Step-by-step: no Play, and nothing moves on by itself.
        page.click("speed-step", 0.3)
        check(page.eval("!document.getElementById('walk-auto')"), "Step-by-step: no Play button")
        time.sleep(3)
        check(page.eval(pos) == f"Step 4 {of}", "Step-by-step: stays on step 4")
        page.click("speed-normal", 0.1)

        page.click("walk-auto", 0.3)
        check(page.eval("document.getElementById('walk-auto')?.textContent") == "Pause", "Play turns into Pause")
        check(page.wait_for("!!document.querySelector('#layer-packets .packet-dot')", 15), "step 5: the login on the map")
        page.shot(os.path.join(out, f"{theme}-1280x720-step5-mid.png"))
        check(page.wait_for(f"{pos} === 'Step 5 {of}' && !!document.getElementById('walk-try')", 40), "Play runs to the last step")
        check("captured: 1" in page.eval("document.getElementById('captured-counter').textContent"), "end: captured 1 on the map")
        check(page.eval("document.querySelector('#packets').innerText").count("password=tulip") == 1, "end: the login is in the packet list")
        check("try it yourself" in page.eval(caption), f"end: banner says try it yourself ({page.eval(caption)!r})")
        check(not page.eval("document.getElementById('summary-card').open"), "end: the example does not open the summary card")
        page.shot(os.path.join(out, f"{theme}-1280x720-3-end.png"))

        page.click("walk-exit", 1.0)
        check(page.eval("!document.getElementById('stepper') && document.getElementById('replay-banner').hidden"), "exit: stepper and banner gone")
        check(page.eval(examples_in_term) == 0 and "worked example" not in page.eval(term), "exit: example lines removed from the terminal")
        check(page.eval(examples_in_log) == 0, "exit: EXAMPLE lines removed from the log")
        check(page.eval(f"[...document.querySelectorAll('#log .log-text')].some(e => e.textContent === 'Worked example viewed ({len(SOLUTION)} steps)')"),
              "exit: log line Worked example viewed")
        check(page.eval(GATEWAY_HIDDEN), "exit: no gateway address anywhere in the page")
        check(page.eval(state) == before, "/api/state identical before and after the example")
        check(not page.eval("document.getElementById('term-input').disabled"), "exit: terminal usable again")

        # The last hint offers the worked example.
        page.click("hint-btn", 0.3)
        page.click("next-hint-btn", 0.3)
        page.click("next-hint-btn", 0.3)
        check(page.eval("!!document.getElementById('hint-example-btn')"), "hint 3 offers the worked example")
        page.click("hint-example-btn", 0.4)
        check(page.eval(dialog_open), "the offer opens the confirm dialog")
        page.shot(os.path.join(out, f"{theme}-closeup-hint3-offer.png"), ".terminal-panel")
        page.click("example-cancel", 0.3)

        # Leaving in the middle of a slow step stops it at once.
        page.click("example-btn", 0.3)
        page.click("example-confirm", 1.0)
        page.click("walk-next", 0.6)
        page.click("walk-exit", 0.1)
        check(page.wait_for("!document.getElementById('stepper')", 1.5), "exit in the middle of a step is immediate")
        time.sleep(2.5)
        check(page.eval(examples_in_term) == 0 and page.eval(GATEWAY_HIDDEN), "nothing from the stopped step turns up later")
        check(page.eval(f"[...document.querySelectorAll('#log .log-text')].some(e => e.textContent === 'Worked example viewed (1 {of} steps)')"),
              "partial view logged as 1 step")

        # Reset and try it yourself.
        page.click("example-btn", 0.3)
        page.click("example-confirm", 1.0)
        page.click("speed-normal", 0.1)
        page.click("walk-auto", 0.3)
        page.wait_for("!!document.getElementById('walk-try')", 90)
        page.click("walk-try", 1.5)
        check(page.eval("!document.getElementById('stepper')") and "Type help for commands." in page.eval(term)
              and page.eval(examples_in_term) == 0, "Reset and try it yourself starts a fresh game")
        check(page.eval(GATEWAY_HIDDEN) and shows("gateway", "IP ?"), "fresh game: the gateway is hidden again")

    # Reduced motion: Step-by-step by default, nothing typed, no pulse.
    print("reduced motion")
    page.dt.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    page.open("dark", 1280, 720)
    page.click("briefing-close", 0.5)
    page.click("example-btn", 0.4)
    page.click("example-confirm", 1.0)
    check(page.eval(checked) == "speed-step" and page.eval("!document.getElementById('walk-auto')"),
          "reduced motion: Step-by-step by default, no Play")
    tl = page.eval(PACE_PROBE % 1500)
    check(not any(x["typing"] for x in tl), "reduced motion: the command is not typed out")
    check(first_line in (tl[0]["echo"], tl[1]["echo"]), "reduced motion: the command shows at once")
    page.wait_for(done_at(1), 15)
    check(page.eval("getComputedStyle(document.querySelector('#node-gateway .spot-ring')).animationName") == "none",
          "reduced motion: the outline does not pulse")
    page.click("walk-exit", 1.0)
    page.dt.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "no-preference"}])
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- packets: glow, trail and arrival ring; reduced motion ------------------------

# Submits a line, then reads the packets layer at the given times (ms after the packet appears).
SAMPLE = """(async () => {
  const i = document.getElementById('term-input');
  i.value = %s; document.getElementById('term-form').requestSubmit();
  const sent = performance.now(), out = [];
  while (!document.querySelector('#layer-packets .packet-dot') && performance.now() - sent < 5000)
    await new Promise(r => requestAnimationFrame(r));
  const t0 = performance.now();
  for (const at of %s) {
    await new Promise(r => setTimeout(r, Math.max(0, at - (performance.now() - t0))));
    const layer = document.getElementById('layer-packets'), dot = layer.querySelector('.packet-dot');
    out.push({at, dot: dot ? ['x', 'y'].map(k => +dot.getAttribute(k) + +dot.getAttribute('width') / 2) : null,
              ghosts: [...layer.querySelectorAll('.packet-ghost')].map(g => +g.getAttribute('fill-opacity')),
              round: layer.querySelectorAll('circle, ellipse, [rx]').length,
              fill: dot ? getComputedStyle(dot).fill : '',
              ring: !!layer.querySelector('.packet-ring'), mark: !!layer.querySelector('.packet-mark')});
  }
  return out; })()"""


# What Level 5 must never show: the plain text, and the scrambled bytes that stand for it.
HIDDEN = [text for a in LEVELS[5].scheduled for t in (a.payload, a.reply) for text in (t, scramble(t))]
LEAKS = "%s.filter(t => document.documentElement.outerHTML.includes(t))" % json.dumps(HIDDEN)


def run_packets(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    victim_port = [256, 131]  # where packets land beside the victim: 10 units in from its cable's end (packets.js)
    green, white = "rgb(64, 255, 0)", "rgb(255, 255, 255)"
    for theme in THEMES:
        print(theme)
        page.dt.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "no-preference"}])
        page.open(theme, 1280, 720)
        page.click("briefing-close", 0.5)
        page.type(SCOUT)

        s = page.eval(SAMPLE % (json.dumps(ATTACK), "[300, 600, 1200]"))
        a, b, end = s
        check(a["dot"] and b["dot"] and a["dot"] != b["dot"], "the ARP packet moves along the cable")
        check(a["fill"] == green and not any(x["round"] for x in s), f"it is a green square, nothing round ({a['fill']})")
        check(sorted(a["ghosts"]) == [0.35, 0.6], f"two trailing squares, at 60% and 35% ({a['ghosts']})")
        check(end["dot"] is None and end["ring"], "on arrival the square goes and an outline spreads out")
        time.sleep(1.5)

        # Mid-flight screenshots: the victim's login going to the attacker, then the forged reply.
        page.send("wait")
        time.sleep(0.5)
        page.shot(os.path.join(out, f"{theme}-1280x720-traffic-mid-flight.png"))
        page.shot(os.path.join(out, f"{theme}-closeup-traffic-mid-flight.png"), ".map-panel")
        time.sleep(2.5)
        page.click("reset-btn", 1.0)
        page.type(SCOUT)
        s = page.eval(SAMPLE % (json.dumps("wait"), "[400]"))
        check(s[0]["fill"] == white, f"normal traffic is a white square ({s[0]['fill']})")
        time.sleep(1.5)
        page.send(ATTACK)
        time.sleep(0.5)
        page.shot(os.path.join(out, f"{theme}-closeup-arp-mid-flight.png"), ".map-panel")
        time.sleep(2.5)

        # Reduced motion: no travel, no trail, no outline; the square waits at its destination.
        page.dt.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
        page.click("reset-btn", 1.0)
        page.type(SCOUT)
        s = page.eval(SAMPLE % (json.dumps(ATTACK), "[120, 380, 700]"))
        a, b, end = s
        check(a["dot"] == victim_port and b["dot"] == victim_port, "reduced motion: the square stays at the victim")
        check(a["ghosts"] == [] and b["ghosts"] == [], "reduced motion: no trail")
        check(not any(x["ring"] for x in s), "reduced motion: no arrival ring")
        check(end["dot"] is None and end["mark"], "reduced motion: then the outcome mark shows")
        time.sleep(1.0)
        check(page.eval("document.getElementById('status-line').textContent").lower().find("poison") >= 0,
              "reduced motion: the map still updates")
        page.dt.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "no-preference"}])

        # Level 5: the packet's label says encrypted, on the way to you and passed on.
        page.open(theme, 1280, 720, briefing=False, at="#/arp/5")
        page.type(LEVELS[5].solution[:2])
        page.eval("""(() => { window.__labels = new Set(); const layer = document.getElementById('layer-packets');
          new MutationObserver(() => layer.querySelectorAll('text').forEach(t => t.textContent.trim() && window.__labels.add(t.textContent.trim())))
            .observe(layer, {childList: true, subtree: true, characterData: true}); return 1; })()""")
        page.send("wait")
        page.wait_for("window.__labels.size > 0", 6)
        page.shot(os.path.join(out, f"{theme}-closeup-encrypted-mid-flight.png"), ".map-panel")
        page.settle()
        labels = page.eval("[...window.__labels]")
        check(labels == ["encrypted", "captured", "delivered"], f"Level 5: the packets say encrypted, then what became of them ({labels})")
        check(page.eval(LEAKS) == [], "Level 5: no plain text or ciphertext anywhere on the page")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- defence: Level 3's panel, lock and rejection --------------------------------

def run_defence(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    log_text = "[...document.querySelectorAll('#log .log-line')].map(e => e.textContent).join('\\n')"
    status = "document.getElementById('status-line').textContent"
    for theme in THEMES:
        print(theme)
        for n in (1, 2):
            page.open(theme, 1280, 720, briefing=False, at=f"#/arp/{n}")
            check(page.eval("!document.getElementById('defence-panel') && !document.querySelector('#map .lock-icon')"),
                  f"level {n}: no defence, so no panel and no lock")
        page.open(theme, 1280, 720, briefing=False, at="#/arp/5")
        check(page.eval("document.getElementById('defence-label').textContent") == "protect"
              and page.eval("!document.querySelector('#map .lock-icon')"), "level 5: the defence protects, and locks no ARP entry")
        page.open(theme, 1280, 720, briefing=False, at="#/arp/4")
        check(page.eval("document.getElementById('defence-label').textContent") == "detect"
              and page.eval("!document.querySelector('#map .lock-icon')"), "level 4: the defence detects, and locks no ARP entry")
        page.open(theme, 1280, 720, briefing=False, at="#/arp/3")
        r = page.eval("""(() => ({name: document.getElementById('defence-name')?.textContent,
          label: document.getElementById('defence-label')?.textContent, line: document.getElementById('defence-line')?.textContent,
          controls: document.querySelectorAll('#defence-panel button, #defence-panel input').length}))()""")
        d = LEVELS[3].defence
        check(r == {"name": d.name, "label": d.label, "line": d.line, "controls": 0},
              f"level 3: the panel has the defence's name, its label and one line, and nothing to switch ({r})")
        check(page.eval("!!document.querySelector('#badge-victim .lock-icon')")
              and page.eval("!document.querySelector('#badge-gateway .lock-icon')"), "only the victim's entry shows the lock")
        check("Defended" in page.eval(status) and d.name in page.eval(log_text), "the status line and the log say so")
        page.shot(os.path.join(out, f"{theme}-1280x720-1-defended.png"))

        page.type(SCOUT)
        page.send(WRONG_WAY[0])
        check(page.wait_for("!!document.querySelector('#layer-packets .mark-bad')", 6), "a reply to the victim: rejected mark on the map")
        check(page.eval("(() => { const m = document.querySelector('#layer-packets .mark-bad');"
                        " return !!m && !!m.querySelector('path.mark-glyph') && !!m.querySelector('rect.blocked-box') && m.textContent === 'rejected'; })()"),
              "the rejected mark is a drawn cross in a box and the word, not a glyph")
        page.shot(os.path.join(out, f"{theme}-1280x720-2-rejected.png"))
        page.settle()
        check(page.eval("document.querySelector('#coach .coach-text').textContent").startswith("Rejected: ")
              and "Rejected: " in page.eval(log_text), "the card and the log say Rejected, and why")
        check("..:01" in page.eval("document.getElementById('badge-victim').textContent"), "victim still points at the gateway")
        page.type(["wait"])
        check("captured: 0" in page.eval("document.getElementById('captured-counter').textContent")
              and not page.eval("document.getElementById('goal-line').classList.contains('met')"), "nothing captured, goal not met")

        # A copy of this tab restarts the session's game: this page must say so,
        # not carry on in that game (which may be far along).
        page.eval("fetch('/api/reset', {method: 'POST', " + SESSION[1:] + ").then(() => 1)")
        page.type(["arp -a"])
        check("another tab" in page.eval("document.getElementById('term-out').innerText")
              and "another tab" in page.eval("document.getElementById('coach').innerText"),
              "game replaced elsewhere: the terminal and the card say so")
        page.click("reset-btn", 1.5)
        check("another tab" not in page.eval("document.getElementById('term-out').innerText") and "Defended" in page.eval(status),
              "Reset starts a fresh defended game here")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- terminal: the newest line and the prompt stay in view ------------------------

# Both the last output line and the prompt line lie fully inside the terminal's box.
TERM_IN_VIEW = """(() => {
  const box = document.getElementById('term').getBoundingClientRect();
  const last = document.getElementById('term-out').lastElementChild;
  const inside = (el) => { const r = el.getBoundingClientRect(); return r.top >= box.top - 1 && r.bottom <= box.bottom + 1; };
  return {last: !!last && inside(last), prompt: inside(document.getElementById('term-form')),
          overflow: document.getElementById('term').scrollHeight > box.height + 1}; })()"""


def run_terminal(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    coach_shown = "!document.getElementById('coach').hidden"

    def in_view(what, need_overflow=True):
        time.sleep(0.4)  # let the card's layout and the resize observer settle
        v = page.eval(TERM_IN_VIEW)
        check(v["last"] and v["prompt"] and (v["overflow"] or not need_overflow), what)

    for theme in THEMES:
        print(theme)
        page.open(theme, 1280, 720)
        page.click("briefing-close", 0.5)
        page.type(["help", "help", "arp -a"])
        check(page.eval(coach_shown), "arp -a: coach card shown")
        in_view("coach card appears: newest line and prompt in view")
        page.eval("document.querySelector('#coach .coach-close').click(); 1")
        in_view("coach card dismissed: newest line and prompt in view")
        page.type(SOLUTION[:1])
        in_view("traceroute: newest line and prompt in view")
        page.click("hint-btn", 0.3)
        page.click("next-hint-btn", 0.3)
        page.click("next-hint-btn", 0.3)
        in_view("tallest card (hint 3): newest line and prompt in view")

        page.open(theme, 1280, 720, briefing=False, at="#/arp/3")
        page.type(["help", *SCOUT])
        page.send(ATTACK)
        time.sleep(0.2)
        check(page.eval("!!document.querySelector('#layer-packets .packet-dot')"), "level 3: the reply is still moving")
        in_view("level 3, reply mid-animation: newest line and prompt in view")
        page.settle()
        check(page.eval(coach_shown) and "Rejected" in page.eval("document.getElementById('coach').innerText"),
              "level 3: the rejection is in the coach card")
        in_view("level 3, reply rejected: newest line and prompt in view")
        page.shot(os.path.join(out, f"{theme}-1280x720-rejected.png"))
        page.shot(os.path.join(out, f"{theme}-closeup-rejected.png"), ".terminal-panel")

        page.dt.call("Emulation.setDeviceMetricsOverride", width=1280, height=600, deviceScaleFactor=1, mobile=False)
        in_view("window resized smaller: newest line and prompt in view")
        page.dt.call("Emulation.setDeviceMetricsOverride", width=1280, height=720, deviceScaleFactor=1, mobile=False)
        in_view("window resized back: newest line and prompt in view")

        # Scrolling up to read is respected until the next command.
        page.eval("document.getElementById('term').scrollTop = 0; 1")
        time.sleep(0.3)
        page.eval("document.querySelector('#coach .coach-close')?.click(); 1")
        time.sleep(0.4)
        check(page.eval("document.getElementById('term').scrollTop") == 0, "scrolled up: stays where the student put it")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- coach: the card and the newest log line always agree -------------------------

# Submits a line, then every 40 ms until the packets have landed compares the coach
# card's text with the newest command line in the log.
AGREE = """(async () => {
  const card = () => (document.querySelector('#coach .coach-text')?.textContent || '');
  const logged = () => { const cmds = [...document.querySelectorAll('#log .log-cmd')];
    const li = cmds.length ? cmds[cmds.length - 1].closest('li') : null;
    return li ? li.querySelector('.log-text').textContent : ''; };
  const i = document.getElementById('term-input');
  i.value = %s; document.getElementById('term-form').requestSubmit();
  const t0 = performance.now(), samples = [];
  let quiet = 0, moved = false;
  while (performance.now() - t0 < 15000 && quiet < 10) {
    const moving = !!document.querySelector('#layer-packets .packet-dot, #layer-packets .packet-mark');
    moved = moved || moving;
    samples.push({t: Math.round(performance.now() - t0), card: card(), log: logged(), moving});
    quiet = (!moving && samples.length > 5) ? quiet + 1 : 0;
    await new Promise(r => setTimeout(r, 40));
  }
  return {samples, moved}; })()"""


def run_coach(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    def agree(line, animated):
        r = page.eval(AGREE % json.dumps(line))
        bad = [x for x in r["samples"] if x["card"] != x["log"]]
        if bad:
            print(f"       first mismatch at {bad[0]['t']} ms: card={bad[0]['card']!r} log={bad[0]['log']!r}")
        check(not bad and r["samples"][-1]["card"], f"{line[:28]!r}: card matches the log line in all {len(r['samples'])} samples")
        if animated:
            check(r["moved"] and any(x["moving"] and x["card"] and x["card"] == x["log"] for x in r["samples"]),
                  f"{line[:28]!r}: card already shows the result while the packet moves")

    for theme in THEMES:
        print(theme)
        page.open(theme, 1280, 720)
        page.click("briefing-close", 0.5)
        for line, animated in (("arp -a", False), (SOLUTION[0], True), (ATTACK, True), ("nmap", False), ("wait", True)):
            agree(line, animated)
        page.open(theme, 1280, 720, briefing=False, at="#/arp/3")
        agree(ATTACK, True)
        page.shot(os.path.join(out, f"{theme}-1280x720-rejected-card-and-log.png"))
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- marks: packets, rings and outcome marks never cover a host's text -----------

# Submits a line and, every 30 ms until the packets have landed, checks every shape in
# the packets layer against the role, IP and MAC text on the host plates.
OVERLAPS = """(async () => {
  const hit = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  const name = (el) => (el.closest('[class]').getAttribute('class')).split(' ')[0];
  const i = document.getElementById('term-input');
  i.value = %s; document.getElementById('term-form').requestSubmit();
  const t0 = performance.now(), found = new Set(), seen = new Set();
  let quiet = 0;
  while (performance.now() - t0 < 15000 && quiet < 10) {
    const shapes = [...document.querySelectorAll('#layer-packets text, #layer-packets rect, #layer-packets path')];
    const texts = [...document.querySelectorAll('#layer-nodes .node-addr, #layer-nodes .node-role')];
    for (const sh of shapes) {
      seen.add(name(sh));
      const a = sh.getBoundingClientRect();
      for (const t of texts) {
        if (hit(a, t.getBoundingClientRect())) {
          found.add(`${name(sh)} over ${t.closest('[data-host]').dataset.host} "${t.textContent}"`);
        }
      }
    }
    quiet = shapes.length ? 0 : quiet + 1;
    await new Promise(r => setTimeout(r, 30));
  }
  return {overlaps: [...found], seen: [...seen]}; })()"""


def run_marks(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    def clear(line, what, expect):
        r = page.eval(OVERLAPS % json.dumps(line))
        for o in r["overlaps"]:
            print("       " + o)
        check(set(expect) <= set(r["seen"]), f"{what}: saw {', '.join(sorted(r['seen']))}")
        check(not r["overlaps"], f"{what}: nothing covers a host's role, IP or MAC")

    for theme in THEMES:
        print(theme)
        page.dt.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "no-preference"}])
        page.open(theme, 1280, 720)
        page.click("briefing-close", 0.5)
        for line in SOLUTION:
            marks = ["packet-dot", "packet-ring"] if line != "arp -a" else []
            clear(line, line, marks + (["packet-mark"] if line in (ATTACK, "wait") else []))
        page.open(theme, 1280, 720, briefing=False, at="#/arp/2")
        for line in (*LEVELS[2].solution[1:4], "forward off", "wait"):
            clear(line, f"level 2, {line}", ["packet-dot", "packet-mark"] if line != "forward off" else [])

        page.open(theme, 1280, 720, briefing=False, at="#/arp/3")
        page.send(ATTACK)
        page.wait_for("!!document.querySelector('#layer-packets .packet-ring')", 4)
        page.shot(os.path.join(out, f"{theme}-1280x720-rejected-ring.png"))
        page.wait_for("!!document.querySelector('#layer-packets .mark-bad')", 4)
        page.shot(os.path.join(out, f"{theme}-closeup-rejected.png"), ".map-panel")
        page.settle()
        clear(ATTACK, "level 3, a reply to the victim (rejected)", ["packet-dot", "packet-ring", "packet-mark"])
        clear("wait", "level 3, wait (delivered)", ["packet-dot", "packet-ring", "packet-mark"])

        page.dt.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
        page.click("reset-btn", 1.2)
        clear(ATTACK, "reduced motion, rejected", ["packet-dot", "packet-mark"])
        page.dt.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "no-preference"}])
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- tour: the scenario card and the interface tour -----------------------------

# What the page looks like straight after a reset: the terminal's two opening lines and
# every log line stamped T+00:00.
FRESH = """(() => {
  const term = [...document.querySelectorAll('#term-out > *')].map(e => e.textContent);
  const times = [...document.querySelectorAll('#log .log-time')].map(e => e.textContent);
  return {term, times, fresh: term.length === 2 && times.length > 0 && times.every(t => t === 'T+00:00')}; })()"""


# The game as the student sees it: the terminal's lines, the log's lines and the status.
GAME_STATE = """(() => ({
  term: [...document.querySelectorAll('#term-out > *')].map(e => e.textContent),
  log: [...document.querySelectorAll('#log .log-line')].map(e => e.textContent),
  status: document.getElementById('status-line').textContent,
  goal: document.getElementById('goal-line').textContent}))()"""


# Where the tour is: its step, the spotlight and the card, and whether they behave.
TOUR = """(() => {
  const t = document.getElementById('tour');
  if (!t) return null;
  const s = document.getElementById('tour-spot').getBoundingClientRect();
  const c = document.getElementById('tour-card').getBoundingClientRect();
  const vw = innerWidth, vh = innerHeight;
  const inside = (r) => r.left >= 0 && r.top >= 0 && r.right <= vw && r.bottom <= vh;
  const overlap = c.left < s.right && s.left < c.right && c.top < s.bottom && s.top < c.bottom;
  const a = document.activeElement;
  // What a click would land on: in the dim, and in the middle of the spotlight.
  const dimHit = document.elementFromPoint(Math.max(2, s.left - 4), Math.max(2, s.top - 4));
  const holeHit = document.elementFromPoint(s.left + s.width / 2, s.top + s.height / 2);
  return {step: t.dataset.step, count: document.getElementById('tour-count').textContent,
    spotIn: inside(s), cardIn: inside(c), overlap,
    focusIn: !!(a && (a.closest('#tour-card') || a.id === 'term-input' || a.closest('#map'))),
    focus: a ? (a.id || a.tagName) : null,
    dimBlocks: !!(dimHit && dimHit.closest('#tour')),
    holeBlocks: !!(holeHit && holeHit.classList.contains('tour-block')),
    waiting: !!document.getElementById('tour-skip-step'),
    modal: document.getElementById('tour-card').getAttribute('aria-modal'),
    // Buttons keep the page's own press feedback (off under reduced motion).
    transitions: [...t.querySelectorAll('*'), t].filter(e => e.tagName !== 'BUTTON').some(e => {
      const st = getComputedStyle(e);
      return parseFloat(st.transitionDuration) > 0 || st.animationName !== 'none'; })};
})()"""

# Which steps get a screenshot (1-based, as the counter shows them).
TOUR_SHOTS = {1, 2, 4, 5, 7}
TOUR_ORDER = ["goal", "map", "hosts", "arp-card", "terminal", "keys", "log"]


def run_tour(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    def card_open():
        return page.eval("document.getElementById('intro-dialog').open")

    def dom_clean():
        return page.eval(GATEWAY_HIDDEN)

    for theme in THEMES:
        print(theme)
        page.open(theme, 1280, 720, briefing=False, intro=True)
        check(card_open(), "first load: the scenario card is open")
        r = page.eval("""(() => ({
          title: document.getElementById('intro-title').textContent,
          text: document.getElementById('intro-text').textContent,
          safe: document.querySelector('.intro-safe').textContent,
          drawer: document.getElementById('briefing-drawer').classList.contains('closed'),
          focus: document.activeElement && document.activeElement.id }))()""")
        check(r["title"] and r["text"] == LEVELS[1].intro.text and "real network" in r["safe"],
              "card: title, the level's introduction and the safety line")
        check(r["drawer"], "first load: the briefing drawer stays closed")
        check(r["focus"] == "intro-tour", f"card: focus on Show me around ({r['focus']})")
        r = page.eval("""(() => ({ask: document.getElementById('intro-ask')?.textContent,
          buttons: [...document.querySelectorAll('#intro-dialog button')].map(b => b.textContent)}))()""")
        check(r["ask"] == "Would you like a quick guide to the screen before you start?"
              and r["buttons"] == ["No, start", "Yes, show me around"],
              f"first level of the session: the card asks whether you want a guide ({r})")
        check(dom_clean(), "card: no undiscovered address anywhere in the page")
        page.shot(os.path.join(out, f"{theme}-1280x720-0-scenario-card.png"))

        time.sleep(1.5)  # let the clock run, so a restart shows
        page.click("intro-start", 1.2)
        r = page.eval(FRESH)
        check(not card_open(), "No, start closes the card")
        check(r["fresh"], f"No, start: the level starts afresh at T+00:00 ({r['times']}, {len(r['term'])} terminal lines)")
        check(page.eval("document.activeElement && document.activeElement.id") == "term-input", "No, start: focus in the terminal")
        r = page.eval("({seen: sessionStorage.getItem('intro.seen'), local: Object.keys(localStorage).filter(k => k.startsWith('intro'))})")
        check(r == {"seen": '["arp-1"]', "local": []}, f"seen is kept for this session only, in sessionStorage ({r})")

        page.reload()
        check(not card_open(), "seen in this session: the card does not come back on reload")
        # Going back to the level from level selection in the same session: no card.
        page.eval("location.hash = '#/arp'; 1")
        time.sleep(0.6)
        page.click("play-arp-1", 1.5)
        check(not card_open(), "seen in this session: no card when the level is opened again")
        # A new session (a new tab, or the next student): the card and the guide again.
        # The old localStorage flag, which kept the card away for good, is removed and ignored.
        page.eval("sessionStorage.clear(); " + PRACTICE + "localStorage.setItem('intro.v1', 'seen'); 1")
        page.reload()
        check(card_open() and page.eval("!!document.getElementById('intro-tour')")
              and page.eval("localStorage.getItem('intro.v1')") is None,
              "new session: the card and the guide come back (old flag removed)")
        page.click("intro-start", 1.0)
        # A level opened after another one in the same session: the scenario, Start only.
        page.eval("sessionStorage.setItem('intro.seen', JSON.stringify(['other-1'])); 1")
        page.reload()
        r = page.eval("""(() => ({open: document.getElementById('intro-dialog').open, ask: !!document.getElementById('intro-ask'),
          buttons: [...document.querySelectorAll('#intro-dialog button')].map(b => b.textContent),
          focus: document.activeElement.id}))()""")
        check(r == {"open": True, "ask": False, "buttons": ["Start"], "focus": "intro-start"},
              f"a later level in the session: the scenario with Start only, no guide offered ({r})")
        page.shot(os.path.join(out, f"{theme}-1280x720-0-scenario-card-later-level.png"))
        page.click("intro-start", 1.0)
        page.dt.call("Page.navigate", url=page.at("#/arp/1", "tour=1"))
        time.sleep(1.5)
        check(card_open(), "?tour=1 shows the card again")
        page.key("Escape", wait_s=1.2)
        check(not card_open() and page.eval(FRESH)["fresh"], "Esc on the card skips it, level fresh")
        # The tour, by keyboard only, at two sizes.
        for w, h in ((1280, 720), (1920, 1080)):
            page.open(theme, w, h, briefing=False, intro=True)
            page.key("Tab", wait_s=0.1)  # from Skip back round to Show me around
            page.key("Tab", wait_s=0.1)
            if page.eval("document.activeElement.id") != "intro-tour":
                page.eval("document.getElementById('intro-tour').focus(); 1")
            page.key("Enter", wait_s=0.8)
            seen, n = [], 0
            for _ in range(20):
                r = page.eval(TOUR)
                if r is None:
                    break
                n += 1
                where = f"{w}x{h} step {r['count']} {r['step']}"
                seen.append(r["step"])
                check(r["spotIn"] and r["cardIn"], f"{where}: spotlight and card inside the viewport")
                check(not r["overlap"], f"{where}: the card does not cover the spotlight")
                check(r["dimBlocks"], f"{where}: a click on the dim is caught by the tour")
                if not r["waiting"]:
                    check(r["holeBlocks"], f"{where}: a click in the spotlight is caught too (not interactive)")
                check(not r["transitions"], f"{where}: no transitions or animations (buttons aside)")
                check(dom_clean(), f"{where}: no undiscovered address in the page")
                if w == 1280 and int(r["count"].split("/")[0]) in TOUR_SHOTS:
                    page.shot(os.path.join(out, f"{theme}-1280x720-step-{r['count'].split('/')[0].strip()}-{r['step']}.png"))
                if n == 1:
                    # Tab stays in the card; Right goes on and Left comes back.
                    for _ in range(5):
                        page.key("Tab", wait_s=0.05)
                    r2 = page.eval(TOUR)
                    check(r2["focusIn"], f"{where}: Tab keeps focus in the tour ({r2['focus']})")
                    page.eval("document.getElementById('tour-card').focus(); 1")
                    page.key("ArrowRight", wait_s=0.4)
                    page.key("ArrowLeft", wait_s=0.4)
                    check(page.eval(TOUR)["step"] == r["step"], f"{where}: Right then Left comes back to the same step")
                if r["waiting"]:
                    nxt = page.eval("document.getElementById('tour-next').disabled")
                    check(nxt and r["modal"] == "false", f"{where}: waits (Next off, the target usable)")
                    if w == 1280:
                        # Do it by keyboard: Tab goes to the target first.
                        page.eval("document.getElementById('tour-card').focus(); 1")
                        page.key("Tab", wait_s=0.4)
                        if r["step"] == "terminal":
                            check(page.eval("document.activeElement.id") == "term-input", f"{where}: Tab reaches the terminal")
                            page.text("help")
                            page.key("Enter", wait_s=1.5)
                        else:
                            check(page.eval("!document.getElementById('map-tip').hidden"), f"{where}: Tab to a host opens its details")
                            page.key("Escape", wait_s=0.4)
                            check(page.eval("!!document.getElementById('tour') && document.getElementById('map-tip').hidden"),
                                  f"{where}: Esc closes the details first, the tour stays")
                        r3 = page.eval(TOUR)
                        check(r3 and not r3["waiting"] and not page.eval("document.getElementById('tour-next').disabled"),
                              f"{where}: done by keyboard, Next is on")
                        if r["step"] == "terminal":
                            check(page.eval("document.activeElement.id") == "tour-next", f"{where}: focus moves to Next after help")
                            page.shot(os.path.join(out, f"{theme}-1280x720-step-5-terminal-after-help.png"))
                    else:
                        page.eval("document.getElementById('tour-skip-step').focus(); 1")
                        page.key("Enter", wait_s=0.6)
                        r3 = page.eval(TOUR)
                        check(r3 and r3["step"] != r["step"], f"{where}: Skip this step goes on")
                        continue
                page.eval("document.getElementById('tour-card').focus(); 1")
                page.key("Enter", wait_s=0.6)
            check(seen == TOUR_ORDER, f"{w}x{h}: every step, in order ({', '.join(seen)})")
            check(page.eval("!document.getElementById('tour')"), f"{w}x{h}: Enter through every step ends the tour ({n} steps)")
            r = page.eval(FRESH)
            check(r["fresh"], f"{w}x{h}: after the tour the level is fresh at T+00:00 ({r['times']})")
            check(page.eval("document.activeElement && document.activeElement.id") == "term-input",
                  f"{w}x{h}: after the tour focus is in the terminal")

        # The briefing's link and the "?" button: the read-only tour, from a game under
        # way. Every step is Next only (nothing can be clicked or typed), and when it ends
        # nothing has changed: the terminal, the log and the game are as they were, the
        # briefing is as it was, and focus goes back to what started it.
        for start, w, h in (("tour-again", 1280, 720), ("help-btn", 1280, 720), ("help-btn", 1920, 1080)):
            page.open(theme, w, h, briefing=start == "tour-again")
            page.type(SCOUT)
            before = page.eval(GAME_STATE)
            if start == "help-btn":
                r = page.eval("""(() => { const b = document.getElementById('help-btn'); const t = document.getElementById('theme-btn');
                  return {name: b.getAttribute('aria-label'), text: b.textContent.trim(),
                          beside: b.parentElement.nextElementSibling === t,
                          inBar: !!b.closest('.topbar')}; })()""")
                check(r == {"name": "How this works", "text": "?", "beside": True, "inBar": True},
                      f"{w}x{h}: a ? button named How this works, next to the theme button ({r})")
                page.eval("document.getElementById('help-btn').focus(); 1")
                page.key("Tab", wait_s=0.1)
                page.key("Tab", shift=True, wait_s=0.2)
                tip = page.eval("(() => { const t = document.querySelector('#help-btn + .tip-bubble'); "
                                "return getComputedStyle(t).display !== 'none' ? t.textContent : null; })()")
                check(tip == "How this works", f"{w}x{h}: focus on ? shows its tooltip ({tip})")
                page.shot(os.path.join(out, f"{theme}-{w}x{h}-level-help.png"))
            page.click(start, 0.8)
            r = page.eval(TOUR)
            check(r is not None and r["step"] == "goal" and r["spotIn"] and not r["overlap"],
                  f"{start} {w}x{h}: the tour starts at step 1, laid out")
            steps, blocked, waits = [], [], []
            for _ in range(20):
                r = page.eval(TOUR)
                if r is None:
                    break
                steps.append(r["step"])
                blocked.append(r["holeBlocks"] and r["dimBlocks"])
                waits.append(r["waiting"])
                label = page.eval("document.getElementById('tour-next').textContent")
                page.click("tour-next", 0.4)
            check(steps == TOUR_ORDER and not any(waits) and all(blocked),
                  f"{start} {w}x{h}: every step Next only, the page blocked ({steps}, waits {waits})")
            check(label == "Done", f"{start} {w}x{h}: the last button says Done ({label})")
            time.sleep(0.8)
            after = page.eval(GAME_STATE)
            check(after == before, f"{start} {w}x{h}: terminal, log and game unchanged after the tour")
            r = page.eval("({focus: document.activeElement.id, open: !document.getElementById('briefing-drawer').classList.contains('closed')})")
            check(r == {"focus": start, "open": start == "tour-again"},
                  f"{start} {w}x{h}: focus back on {start}, the briefing as it was ({r})")
        # Esc ends the read-only tour early, changing nothing either.
        page.open(theme, 1280, 720, briefing=False)
        page.type(["arp -a"])
        before = page.eval(GAME_STATE)
        page.click("help-btn", 0.8)
        page.click("tour-next", 0.4)
        page.key("Escape", wait_s=1.0)
        check(page.eval("!document.getElementById('tour')") and page.eval(GAME_STATE) == before
              and page.eval("document.activeElement.id") == "help-btn",
              "?: Esc ends the tour, nothing changed, focus back on ?")

        # A level with a defence has one more step, for its panel.
        page.open(theme, 1280, 720, briefing=False, at="#/arp/3")
        page.click("help-btn", 0.8)
        steps = []
        while page.eval(TOUR):
            r = page.eval(TOUR)
            steps.append(r["step"])
            check(r["spotIn"] and r["cardIn"] and not r["overlap"], f"level 3, {r['step']}: laid out")
            if r["step"] in ("keys", "defence"):
                page.shot(os.path.join(out, f"{theme}-1280x720-level3-{r['step']}.png"))
            page.click("tour-next", 0.4)
        check(steps == [*TOUR_ORDER, "defence"], f"level 3: the tour ends with the defence panel ({steps})")

        # Reduced motion: nothing in the card or the tour moves, buttons included.
        page.dt.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
        page.open(theme, 1280, 720, briefing=False, intro=True)
        still = """(() => [...document.querySelectorAll('#intro-dialog, #intro-dialog *, #tour, #tour *')].filter(e => {
          const st = getComputedStyle(e);
          return parseFloat(st.transitionDuration) > 0 || st.animationName !== 'none'; }).map(e => e.id || e.tagName))()"""
        moving = page.eval(still)
        check(moving == [], f"reduced motion: the scenario card does not move ({moving})")
        page.click("intro-tour", 0.8)
        moving = []
        for _ in TOUR_ORDER:
            moving += page.eval(still)
            page.click("tour-skip-step" if page.eval(TOUR)["waiting"] else "tour-next", 0.4)
        check(moving == [], f"reduced motion: no step of the tour moves ({sorted(set(moving))})")
        check(page.eval("!document.getElementById('tour')"), "reduced motion: the tour still ends")
        page.dt.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "no-preference"}])

        # A mouse hover finishes the hosts step; then Esc skips the tour from there.
        page.open(theme, 1280, 720, briefing=False, intro=True)
        page.click("intro-tour", 0.8)
        page.click("tour-next", 0.4)
        page.click("tour-next", 0.4)
        check(page.eval(TOUR)["step"] == "hosts", "mouse: on the hosts step")
        r = page.rect("#node-gateway .node-plate")
        page.mouse(r["x"] + r["width"] / 2, r["y"] + r["height"] / 2)
        check(not page.eval(TOUR)["waiting"], "mouse: hovering a host finishes the step")
        check(page.eval("(() => { const t = document.getElementById('map-tip'); return !t.hidden && !/10\.0\.0\.1\b/.test(t.innerText); })()"),
              "mouse: its details show, still without the undiscovered address")
        page.mouse(5, 5)
        page.key("Escape", wait_s=1.2)
        check(page.eval("!document.getElementById('tour')") and page.eval(FRESH)["fresh"], "Esc skips the tour, level fresh")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- navigation: Home, the breadcrumb and leaving a level -----------------------

def run_navigation(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    def asking():
        return page.eval("document.getElementById('leave-dialog').open")

    def log_has(text):
        return page.eval(f"[...document.querySelectorAll('#log .log-line')].some(l => l.textContent.includes({json.dumps(text)}))")

    for theme in THEMES:
        print(theme)
        for w, h in ((1280, 720), (1920, 1080)):
            page.open(theme, w, h, briefing=False)
            page.shot(os.path.join(out, f"{theme}-{w}x{h}-level-top-bar.png"))
            r = page.eval("""(() => ({
              home: !!document.querySelector('#home-link[href="#/"]'),
              crumbs: [...document.querySelectorAll('#page-title a')].map(a => a.getAttribute('href')),
              current: document.querySelector('#page-title [aria-current="page"]')?.textContent,
              fits: (t => [...t.querySelectorAll('*')].every(e => e.getBoundingClientRect().right <= t.getBoundingClientRect().right)
                && document.getElementById('goal-line').getBoundingClientRect().left >= document.getElementById('fx-btn').getBoundingClientRect().right)(document.querySelector('.topbar')) }))()""")
            check(r["home"], f"{w}x{h}: Home icon links to the menu")
            check(r["crumbs"] == ["#/arp"] and r["current"] == "Level 1",
                  f"{w}x{h}: breadcrumb ARP > Level 1 ({r['crumbs']}, {r['current']})")
            order = page.eval("""[...document.querySelectorAll('.topbar a, .topbar button:not([hidden]), .topbar #goal-line')]
              .map(e => e.id || e.className).join(' ')""")
            check(order.startswith("home-link crumb-module goal-line") and order.index("goal-line") < order.index("briefing-btn") < order.index("help-btn") and "theme-btn" not in order,
                  f"{w}x{h}: top bar order Home, breadcrumb ... Goal, Briefing, ?; no theme button ({order})")
            check(r["fits"], f"{w}x{h}: the top bar fits without overflow")
        page.shot(os.path.join(out, f"{theme}-closeup-top-bar.png"), ".topbar")

        # Nothing typed yet: leaving does not ask.
        page.open(theme, 1280, 720, briefing=False)
        page.click("home-link", 0.8)
        check(not asking(), "nothing typed: Home leaves without asking")

        # Commands typed, goal not met: Home and the breadcrumb ask first.
        page.open(theme, 1280, 720, briefing=False)
        page.type(["arp -a"])
        page.click("home-link", 0.6)
        check(asking() and page.eval("location.hash") == "#/arp/1", "under way: Home asks first and stays on the level")
        page.click("leave-cancel", 0.6)
        check(not asking() and page.eval("location.hash") == "#/arp/1" and log_has("arp -a"),
              "Cancel keeps the game (log still has arp -a)")
        page.eval("document.getElementById('crumb-module').click(); 1")
        time.sleep(0.6)
        check(asking(), "under way: the breadcrumb asks first too")
        page.click("leave-confirm", 1.5)
        check(not asking() and page.eval("location.hash") == "#/arp" and page.eval("!!document.getElementById('screen-levels')"),
              "Leave level: goes where the link pointed (ARP's level selection)")
        page.click("play-arp-1", 2.0)
        check(not log_has("arp -a"), "the game was left: the level starts again")

        # Goal met: progress is recorded, so leaving does not ask.
        page.open(theme, 1280, 720, briefing=False)
        page.type(SOLUTION)
        page.close_summary()
        check(page.eval("document.getElementById('goal-line').classList.contains('met')"), "won the level")
        r = page.eval("""(() => { const g = document.getElementById('goal-now'), t = document.querySelector('.topbar');
          return {h: g.getBoundingClientRect().height, fs: parseFloat(getComputedStyle(g).fontSize),
                  fits: g.getBoundingClientRect().right <= t.getBoundingClientRect().right
                    && g.getBoundingClientRect().left >= document.getElementById('fx-btn').getBoundingClientRect().right}; })()""")
        check(r["h"] < r["fs"] * 2 and r["fits"], f"goal reached at 1280x720: the goal stays on one line ({r})")
        page.click("home-link", 0.8)
        check(not asking() and page.eval("location.hash") == "#/", "goal met: Home leaves without asking")
        r = page.eval("({title: document.title, focus: document.activeElement.id, text: document.activeElement.textContent})")
        check(r["focus"] == "page-title" and " ".join(r["text"].split()) == "Network Security Playground"
              and r["title"] == "Network Security Playground",
              f"to the menu: focus on its heading, page title updated ({r})")

        # Deep link straight to the level: focus in the terminal, title names the level.
        page.open(theme, 1280, 720, briefing=False)
        r = page.eval("({title: document.title, focus: document.activeElement.id})")
        check(r["focus"] == "term-input" and r["title"].startswith("ARP Level 1"),
              f"deep link to the level: terminal focused, title names the level ({r})")
        # Play goes to module selection, not into a level; each screen focuses its heading
        # and names itself in the page title.
        page.open(theme, 1280, 720, at="#/")
        page.click("menu-play", 1.0)
        r = page.eval("({hash: location.hash, title: document.title, focus: document.activeElement.id, text: document.activeElement.textContent})")
        check(r["hash"] == "#/modules" and r["focus"] == "page-title" and r["text"] == "Choose your module:"
              and r["title"].startswith("Choose your module"),
              f"Play opens module selection: focus on its heading, page title updated ({r})")
        page.click("module-arp", 1.0)
        r = page.eval("({hash: location.hash, title: document.title, focus: document.activeElement.id, text: document.activeElement.textContent})")
        check(r["hash"] == "#/arp" and r["focus"] == "page-title" and r["text"] == "Level Selection"
              and r["title"].startswith("Level Selection"),
              f"ARP opens level selection: focus on its heading, page title updated ({r})")
        page.click("play-arp-1", 2.0)
        r = page.eval("({hash: location.hash, title: document.title, focus: document.activeElement.id})")
        check(r["hash"] == "#/arp/1" and r["focus"] == "page-title" and r["title"].startswith("ARP Level 1"),
              f"play opens the level: focus on the level's heading, title names the level ({r})")
        for to, screen in (("#/arp", "levels"), ("#/modules", "modules"), ("#/", "menu")):
            page.eval("history.back(); 1")
            time.sleep(1.0)
            check(page.eval("location.hash") == to and page.eval(f"!!document.getElementById('screen-{screen}')"),
                  f"browser Back (nothing typed) returns to {to}")
        # Browser Back while a game is under way asks first too, and Cancel stays.
        page.open(theme, 1280, 720, at="#/arp")
        page.click("play-arp-1", 2.0)
        page.type(["arp -a"])
        page.eval("history.back(); 1")
        time.sleep(0.8)
        check(asking() and page.eval("location.hash") == "#/arp/1", "under way: browser Back asks first and stays")
        page.click("leave-cancel", 0.5)
        check(log_has("arp -a"), "Cancel keeps the game")
        page.eval("history.back(); 1")
        time.sleep(0.8)
        page.click("leave-confirm", 1.0)
        check(page.eval("location.hash") == "#/arp", "Leave level after browser Back goes back to level selection")

        # Every screen: deep link sets its page title; arriving from another screen focuses
        # its heading; Home always reaches the menu with focus on its heading.
        screens = (("#/", "menu", "Network Security Playground"),
                   ("#/modules", "modules", "Choose your module · Network Security Playground"),
                   ("#/arp", "levels", "Level Selection · Network Security Playground"),
                   ("#/settings", "settings", "Settings · Network Security Playground"))
        for addr, name, title in screens:
            page.open(theme, 1280, 720, at=addr)
            time.sleep(0.4)
            r = page.eval("({doc: document.title, screen: !!document.getElementById('screen-%s')})" % name)
            check(r["screen"] and r["doc"] == title, f"deep link {addr}: {name} screen, page title {r['doc']!r}")
            if name != "menu":
                page.click("home-link", 0.6)
                r = page.eval("({hash: location.hash, focus: document.activeElement.id, doc: document.title})")
                check(r == {"hash": "#/", "focus": "page-title", "doc": "Network Security Playground"},
                      f"Home from {name}: the menu, focus on its heading ({r})")
        page.open(theme, 1280, 720, at="#/")
        page.click("menu-settings", 0.6)
        r = page.eval("({hash: location.hash, focus: document.activeElement.id, text: document.activeElement.textContent})")
        check(r == {"hash": "#/settings", "focus": "page-title", "text": "Settings"}, f"menu to Settings: focus on its heading ({r})")
        page.click("back-link", 0.6)
        check(page.eval("location.hash") == "#/" and page.eval("document.activeElement.id") == "page-title",
              "Settings Back: the menu, focus on its heading")
        # Progress lives in this session only (sessionStorage), never in localStorage.
        page.open(theme, 1280, 720, briefing=False)
        page.type(SOLUTION)
        page.close_summary()
        r = page.eval("({session: sessionStorage.getItem('progress.v1'), local: Object.keys(localStorage)})")
        check(r["session"] == '["arp-1"]' and not any("progress" in k for k in r["local"]),
              f"progress is kept in sessionStorage only ({r})")

        # Addresses that cannot be played lead somewhere that can.
        for addr, to in (("#/arp/7", "#/arp"), ("#/tcp/4", "#/tcp"), ("#/dns", "#/modules"), ("#/nowhere/1", "#/modules")):
            page.open(theme, 1280, 720, at=addr)
            time.sleep(0.5)
            check(page.eval("location.hash") == to, f"{addr} leads to {to} ({page.eval('location.hash')})")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- screens: module selection, level selection and settings -------------------

def same_text(lines, expected):
    """Whether the page's lines are the expected ones; the styles show many in capitals."""
    return lines == [line.lower() for line in expected]


SCREEN_FRAME = """(() => {
  const b = (id) => document.getElementById(id);
  const box = (e) => e.getBoundingClientRect();
  const de = document.documentElement;
  const home = b('home-link'), back = b('back-link'), root = box(b('root'));
  const nearTop = (e) => (box(e).top - root.top) / root.height < 0.13;
  return {
    lines: document.body.innerText.split('\\n').map(l => l.trim().toLowerCase()).filter(Boolean),
    title: b('page-title').textContent, doc: document.title,
    home: home && home.getAttribute('href'), back: back && back.getAttribute('href'),
    homeLeft: home && (box(home).left - root.left) / root.width < 0.06 && nearTop(home),
    backRight: back && (root.right - box(back).right) / root.width < 0.06 && nearTop(back),
    fits: de.scrollWidth <= innerWidth && de.scrollHeight <= innerHeight,
    placeholder: document.body.innerText.includes('[placeholder'),
    decoration: document.querySelectorAll('main svg:not(.mark, .pixel-icon), main img').length,
  }; })()"""


def soon_checks(page, check, item_id, where):
    """A not-built item: disabled, its tooltip hidden until hover or focus, inert when pressed."""
    r = page.eval(f"""(() => {{ const e = document.getElementById('{item_id}'); const t = document.getElementById(e.getAttribute('aria-describedby'));
        return {{disabled: e.getAttribute('aria-disabled') === 'true' && !e.getAttribute('href'),
                 tip: t && t.textContent, shown: getComputedStyle(t).display !== 'none'}}; }})()""")
    check(r["disabled"] and r["tip"] == "Coming soon" and not r["shown"],
          f"{where}: {item_id} disabled, Coming soon only as its (hidden) description ({r})")
    page.eval(f"document.getElementById('{item_id}').focus(); 1")
    page.key("Tab", wait_s=0.1)
    page.key("Tab", shift=True, wait_s=0.2)
    shown = page.eval(f"getComputedStyle(document.getElementById('{item_id}-tip')).display !== 'none'")
    check(shown and page.eval("document.activeElement.id") == item_id, f"{where}: focus on {item_id} shows its tooltip")
    before = page.eval("location.hash")
    page.key("Enter", wait_s=0.3)
    page.eval(f"document.getElementById('{item_id}').click(); 1")
    time.sleep(0.3)
    check(page.eval("location.hash") == before, f"{where}: {item_id} does nothing when pressed")


def run_screens(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    def frame(where, heading, back):
        r = page.eval(SCREEN_FRAME)
        check(r["title"] == heading and r["doc"] == f"{heading.rstrip(':')} · Network Security Playground",
              f"{where}: heading and page title ({r['title']!r}, {r['doc']!r})")
        check(r["home"] == "#/" and r["homeLeft"] and r["back"] == back and r["backRight"],
              f"{where}: Home icon top left, Back top right to {back}")
        check(r["fits"] and not r["placeholder"] and r["decoration"] == 0,
              f"{where}: fits, no placeholder text, no illustrations")
        return r

    for theme in THEMES:
        print(theme)
        for w, h in ((1280, 720), (1920, 1080)):
            where = f"modules {w}x{h}"
            page.open(theme, w, h, at="#/modules")
            time.sleep(0.4)
            page.shot(os.path.join(out, f"{theme}-{w}x{h}-modules.png"))
            r = frame(where, "Choose your module:", "#/")
            check(same_text(r["lines"], ["Module select", "Back", "Choose your", "module:", "ARP", "DNS", "TCP", "Firewall"]),
                  f"{where}: only the window title, the heading and four tiles ({r['lines']})")
            r = page.eval("""(() => { const t = ['arp', 'dns', 'tcp', 'firewall'].map(m => document.getElementById('module-' + m));
              const bx = t.map(e => e.getBoundingClientRect());
              return {row: bx.every((b, i) => Math.abs(b.top - bx[0].top) < 1 && (i === 0 || b.left > bx[i - 1].right)),
                      same: new Set(bx.map(b => Math.round(b.width) + 'x' + Math.round(b.height))).size === 1,
                      to: t.map(e => e.getAttribute('href')), edge: t.map(e => getComputedStyle(e).borderTopColor)}; })()""")
            check(r["row"] and r["same"], f"{where}: four tiles of one size in a row")
            check(r["to"] == ["#/arp", None, "#/tcp", None] and r["edge"][0] == r["edge"][2] != r["edge"][1] == r["edge"][3],
                  f"{where}: ARP and TCP are active, the others dimmed ({r['to']})")
            for m in ("dns", "firewall"):
                soon_checks(page, check, f"module-{m}", where)
        page.open(theme, 1280, 720, at="#/modules")
        page.mouse(10, 10)
        r = page.rect("#module-dns")
        page.mouse(r["x"] + r["width"] / 2, r["y"] + r["height"] / 2)
        check(page.eval("getComputedStyle(document.getElementById('module-dns-tip')).display !== 'none'"),
              "modules: hover on DNS shows its tooltip")
        page.shot(os.path.join(out, f"{theme}-1280x720-modules-tooltip.png"))
        page.mouse(10, 10)
        page.click("back-link", 0.6)
        check(page.eval("location.hash") == "#/" and page.eval("document.activeElement.id") == "page-title",
              "modules: Back goes to the menu, focus on its heading")

        # Level selection, before and after winning ARP Level 1 in this session.
        for w, h in ((1280, 720), (1920, 1080)):
            for won in (False, True):
                where = f"levels {w}x{h}" + (" completed" if won else "")
                page.open(theme, w, h, at="#/arp")
                page.eval("sessionStorage.setItem('progress.v1', JSON.stringify(%s)); 1" % ('["arp-1"]' if won else "[]"))
                page.reload(1.0)
                page.shot(os.path.join(out, f"{theme}-{w}x{h}-levels{'-completed' if won else ''}.png"))
                r = frame(where, "Level Selection", "#/modules")
                check(same_text(r["lines"], ["Level select", "Back", "Level", "Selection", "Level 1: Who's the Router?",
                                             *(["(completed)"] if won else []),
                                             "Answer for the gateway and read what the victim sends.",
                                             "Level 2: In the Middle", "Intercept both directions, then cut the connection.",
                                             "Level 3: Around the Lock", "The victim's entry is locked. Get a reply anyway.",
                                             "Level 4: Stored Records", "A monitor watches every ARP reply. Capture the traffic anyway.",
                                             "Level 5: Can't Read It", "Intercept encrypted traffic. What can you still do?",
                                             "Level 6: The Whole Office", "Three workstations, each protected differently. Get past them all."]),
                      f"{where}: six cards, real text only ({r['lines']})")
                r = page.eval("""(() => { const c = [1, 2, 3, 4, 5, 6].map(n => 'arp-' + n).map(i => document.getElementById('level-' + i).getBoundingClientRect());
                  const p = document.getElementById('play-arp-1');
                  const row = (l) => l.every((b, i) => Math.abs(b.top - l[0].top) < 1 && (i === 0 || b.left > l[i - 1].right));
                  return {three: row(c.slice(0, 3)), below: row(c.slice(3)) && c[3].top > c[0].bottom
                            && [0, 1, 2].every(i => Math.abs(c[i].left - c[i + 3].left) < 2),
                          inside: ['.level-name', '.level-blurb'].every(q => [...document.querySelectorAll('.level-card ' + q)].every(e => {
                            const p = e.closest('.level-card').getBoundingClientRect(), t = document.createRange(); t.selectNode(e.firstChild);
                            const b = t.getBoundingClientRect(); return b.left >= p.left && b.right <= p.right && b.bottom <= p.bottom; })),
                          play: p.getAttribute('href'), name: p.getAttribute('aria-label'),
                          square: Math.abs(p.getBoundingClientRect().width - p.getBoundingClientRect().height) < 1,
                          done: getComputedStyle(document.getElementById('level-arp-1')).borderTopColor === 'rgb(64, 255, 0)',
                          tick: !!document.querySelector('#level-arp-1 .level-done')}; })()""")
                check(r["three"] and r["below"] and r["inside"], f"{where}: two rows of three cards, in line, text inside them")
                check(r["play"] == "#/arp/1" and r["name"] == "Play Level 1: Who's the Router?" and r["square"],
                      f"{where}: a square play button opens Level 1 ({r['name']})")
                check(r["tick"] == won and r["done"] == won, f"{where}: tick and green border only once completed ({r['tick']}, {r['done']})")
                r = page.eval("[2, 3, 4, 5, 6].map(n => document.getElementById('play-arp-' + n)?.getAttribute('href'))")
                check(r == ["#/arp/2", "#/arp/3", "#/arp/4", "#/arp/5", "#/arp/6"], f"{where}: Levels 2 to 6 can be played too ({r})")
        # The TCP module: three levels to play, the others still to come.
        page.open(theme, 1280, 720, at="#/tcp")
        page.shot(os.path.join(out, f"{theme}-1280x720-levels-tcp.png"))
        r = frame("tcp levels", "Level Selection", "#/modules")
        check(same_text(r["lines"], ["Level select", "Back", "Level", "Selection", "Level 1: The Half-Open Door",
                                     "Fill the server's queue and refuse the next customer.", "Level 2: Spoofed Sources",
                                     "The server blocks greedy sources. Fill it anyway.", "Level 3: Past the Cookies",
                                     "The server survives a flood. Find another way to overload it.", "Level 4", "Level 5"]),
              f"tcp levels: five cards ({r['lines']})")
        check(page.eval("[...document.querySelectorAll('.level-card a')].map(e => e.getAttribute('href'))") == ["#/tcp/1", "#/tcp/2", "#/tcp/3"],
              "tcp levels: only Levels 1 to 3 can be played")
        # Winning the level puts the tick there; resetting the session takes it away.
        page.open(theme, 1280, 720, briefing=False)
        page.eval("sessionStorage.removeItem('progress.v1'); 1")
        page.type(SOLUTION)
        page.close_summary()
        page.click("crumb-module", 1.0)
        check(page.eval("location.hash") == "#/arp" and page.eval("!!document.querySelector('#level-arp-1 .level-done')"),
              "winning ARP Level 1 ticks it on level selection")
        page.click("back-link", 0.6)
        check(page.eval("location.hash") == "#/modules", "levels: Back goes to module selection")

        # Settings: only the approved settings, and each one does what it says.
        media = lambda motion, scheme="dark": page.dt.call("Emulation.setEmulatedMedia", features=[
            {"name": "prefers-reduced-motion", "value": motion}, {"name": "prefers-color-scheme", "value": scheme}])
        media("no-preference")
        for w, h in ((1280, 720), (1920, 1080)):
            where = f"settings {w}x{h}"
            page.open(theme, w, h, at="#/settings")
            time.sleep(0.4)
            page.shot(os.path.join(out, f"{theme}-{w}x{h}-settings.png"))
            r = frame(where, "Settings", "#/")
            check(same_text(r["lines"], ["Settings", "Back", "Settings", "Motion", "System", "Reduced", "Full",
                                         "Following your system's setting (full motion).", "Worked example speed", "Slow", "Normal",
                                         "Step by step", "Replay the introduction", "Reset progress",
                                         "This is a simulation: nothing here touches a real network."]),
                  f"{where}: motion, example speed, introduction, progress and the note, nothing else ({r['lines']})")
            check(page.eval("document.getElementById('set-theme-' + localStorage.getItem('theme')).checked"),
                  f"{where}: the saved theme is selected")
        sel = lambda id_: page.eval(f"document.getElementById('{id_}').click(); 1")
        attr = lambda a: page.eval(f"document.documentElement.getAttribute('{a}')")
        # Theme: not offered (there is one theme), but the setting itself still works:
        # explicit choices, and System follows the system's colour scheme.
        check(page.eval("document.getElementById('set-theme-dark').getClientRects().length") == 0, "theme: the choice is not shown")
        sel("set-theme-light")
        check(attr("data-theme") == "light", "theme: Light applies at once")
        media("no-preference", "dark")
        sel("set-theme-system")
        check(attr("data-theme") == "dark" and page.eval("localStorage.getItem('theme')") is None, "theme: System follows the system (dark)")
        media("no-preference", "light")
        time.sleep(0.2)
        check(attr("data-theme") == "light", "theme: System follows a change of the system setting")
        media("no-preference", "dark")
        # Motion: an explicit choice wins over the system's, and the note says so.
        sel("set-motion-reduce")
        page.reload(1.0)
        check(attr("data-motion") == "reduce" and "instead of your system" in page.eval("document.getElementById('set-motion-note').textContent"),
              "motion: Reduced applies (system allows motion) and the note says the choice is used")
        check(page.eval("getComputedStyle(document.getElementById('reset-progress')).transitionDuration") == "0s",
              "motion: Reduced stops button transitions")
        check("always goes step by step" in page.eval("document.body.innerText"), "speed: the note explains reduced motion means step by step")
        media("reduce")
        sel("set-motion-full")
        page.reload(1.0)
        check(attr("data-motion") == "full", "motion: Full applies even when the system asks for reduced motion")
        sel("set-motion-system")
        check(attr("data-motion") == "reduce" and page.eval("localStorage.getItem('motion')") is None, "motion: System follows the system")
        media("no-preference")
        time.sleep(0.2)
        # Worked example speed: the level's worked example starts at the chosen speed.
        sel("set-speed-normal")
        page.eval("location.hash = '#/arp/1'; 1")
        time.sleep(2.0)
        page.click("example-btn", 0.4)
        page.click("example-confirm", 1.0)
        check(page.eval("document.querySelector('.speed [aria-checked=\"true\"]')?.id") == "speed-normal",
              "speed: the worked example starts at the chosen speed (Normal)")
        # Reset progress clears this session's ticks.
        page.open(theme, 1280, 720, at="#/settings")
        page.eval("sessionStorage.setItem('progress.v1', JSON.stringify(['arp-1'])); 1")
        page.click("reset-progress", 0.3)
        check(page.eval("sessionStorage.getItem('progress.v1')") is None
              and "Progress reset" in page.eval("document.querySelector('.setting-status').textContent"),
              "Reset progress clears completed levels and says so")
        # Replay the introduction: ARP Level 1 with the tour running, the interactive one
        # (its terminal step waits for help), which starts the level afresh at the end.
        page.eval("sessionStorage.setItem('intro.seen', JSON.stringify(['arp-1'])); 1")
        page.click("replay-intro", 2.5)
        r = page.eval("({hash: location.hash, step: document.getElementById('tour')?.dataset.step, "
                      "card: !!document.getElementById('intro-dialog')?.open})")
        check(r == {"hash": "#/arp/1", "step": "goal", "card": False},
              f"Replay the introduction opens ARP Level 1 with the tour running ({r})")
        waits = []
        for _ in range(20):
            if page.eval("!document.getElementById('tour')"):
                break
            waits.append(page.eval("!!document.getElementById('tour-skip-step')"))
            page.click("tour-skip-step" if waits[-1] else "tour-next", 0.4)
        time.sleep(1.2)
        check(any(waits) and page.eval("document.activeElement.id") == "term-input",
              "the replayed introduction keeps its interactive steps and ends in the level")
        page.reload(1.5)
        check(page.eval("!document.getElementById('tour') && !document.getElementById('intro-dialog')?.open"),
              "the request is answered once: a reload does not start the tour again")
        # Keyboard: every control is reachable and shows a focus ring.
        page.open(theme, 1280, 720, at="#/settings")
        page.eval("document.body.focus(); document.activeElement.blur(); 1")
        ids, rings = [], []
        for _ in range(8):
            page.key("Tab", wait_s=0.1)
            r = page.eval("(() => { const a = document.activeElement; const s = getComputedStyle(a); "
                          "return {id: a.id, ring: s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2}; })()")
            ids.append(r["id"])
            rings.append(r["ring"])
        check(ids[:6] == ["home-link", "back-link", "set-motion-system", "set-speed-slow",
                          "replay-intro", "reset-progress"] and all(rings[:6]),
              f"settings: Tab reaches every setting with a ring ({ids})")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- levels: each level's start, and its solution played to the end --------------

def run_levels(page, out):
    """Every level at its start and played to the end with its recorded solution."""
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    cut_off = """(() => { const bad = [];
      // Text that sticks out of its box: a panel, or a command's own half of the list.
      const text = (box, e) => { const p = box.getBoundingClientRect(), r = document.createRange(); r.selectNodeContents(e);
        const q = r.getBoundingClientRect();
        if (!e.getClientRects().length || !q.width) return; // not shown
        if (q.right > p.right || q.left < p.left || q.top < p.top || q.bottom > p.bottom) bad.push(e.textContent); };
      for (const s of ['.topbar', '#defence-panel', '#monitor-panel', '#map', '.controls']) { const box = document.querySelector(s);
        if (box) box.querySelectorAll('h1, h2, h3, p, button, li span:not(.sr-only), #monitor-panel li, text, .chip').forEach(e => text(box, e)); }
      text(document.querySelector('.map-foot'), document.getElementById('status-line'));
      document.querySelectorAll('.command code, .command span').forEach(e => { text(e.closest('li'), e); text(document.getElementById('command-panel'), e); });
      const hit = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
      const texts = [...document.querySelectorAll('#layer-badges text, #layer-nodes text, #captured-counter text')]
        .filter(t => t.textContent.trim());
      texts.forEach((a, i) => texts.slice(i + 1).forEach(b => {
        const p = a.getBoundingClientRect(), q = b.getBoundingClientRect();
        const s = (r) => ({left: r.left + 1, right: r.right - 1, top: r.top + 3, bottom: r.bottom - 3});
        if (hit(s(p), s(q))) bad.push(`${a.textContent} / ${b.textContent}`); }));
      return bad; })()"""
    goal_now = "document.getElementById('goal-now').textContent"
    ticks = "[...document.querySelectorAll('#goal-ticks li')].map(e => e.classList.contains('met'))"
    for n, level in LEVELS.items():
        print(level.title)
        for w, h in ((1920, 1080), (1280, 720)):
            page.open("dark", w, h, briefing=False, at=f"#/arp/{n}")
            page.shot(os.path.join(out, f"level{n}-{w}x{h}-start.png"))
            bad = page.eval(cut_off)
            check(bad == [], f"{w}x{h}: nothing cut off or overlapping at the start ({bad})")
        if n == 5:
            page.open("dark", 1280, 720, briefing=False, intro=True, at="#/arp/5")
            check(page.eval("document.getElementById('briefing-card').open"), "the briefing card comes first")
            page.shot(os.path.join(out, "level5-1280x720-briefing.png"))
            page.open("dark", 1280, 720, briefing=False, at="#/arp/5")
        check(page.eval(goal_now) == f"Goal: {level.goal_steps[0].text}" and page.eval(ticks) == [False] * len(level.goal_steps),
              f"the first goal step is shown ({page.eval(goal_now)!r})")
        r = page.eval("[...document.querySelectorAll('#command-panel .command')].map(b => b.querySelector('code').textContent)")
        shown = [t.split()[0] for t in r]
        check(shown == list(level.allowed), f"the command list has the level's commands, in order ({shown})")
        check(page.eval("[...document.querySelectorAll('#command-panel .command span')].every(s => s.textContent.length > 5)"),
              "each with a line about it")
        # Picking a command fills in its template and selects the first gap, without running it.
        echoes = page.eval("document.querySelectorAll('#term-out .term-echo').length")
        for name, text, gap in (("arp-reply", "arp-reply --to <ip> --claim <ip>", "<ip>"), ("wait", "wait", ""), ("help", "help", "")):
            page.click(f"cmd-{name}", 0.2)
            r = page.eval("(() => { const i = document.getElementById('term-input');"
                          " return {v: i.value, gap: i.value.slice(i.selectionStart, i.selectionEnd), focus: document.activeElement === i}; })()")
            check(r == {"v": text, "gap": gap, "focus": True}, f"picking {name} puts it in the terminal, ready to type ({r})")
        check(page.eval("document.querySelectorAll('#term-out .term-echo').length") == echoes, "picking runs nothing")
        page.eval("document.getElementById('term-input').value = ''; 1")
        r = page.eval("document.getElementById('own-address').textContent")
        check("10.0.0.9" in r and "aa:aa:aa:aa:aa:09" in r, f"your own IP and MAC are beside the terminal ({r})")

        seen = [page.eval(goal_now)]
        for line in level.solution:
            page.type([line])
            if page.eval(goal_now) != seen[-1]:
                seen.append(page.eval(goal_now))
        wanted = [f"Goal: {s.text}" for s in level.goal_steps] + ["Goal reached"]
        check(seen == wanted, f"the goal moves on as steps are done ({seen})")
        check(all(page.eval(ticks)), "every step is ticked at the end")
        check(page.wait_for("document.getElementById('summary-card').open", 6), "the solution wins: the summary card opens")
        if n == 5:
            page.shot(os.path.join(out, "level5-1280x720-summary.png"))
        page.click("summary-close", 0.3)
        page.shot(os.path.join(out, f"level{n}-1280x720-won.png"))
        if n == 5:
            locks = page.eval("[...document.querySelectorAll('#packets .is-encrypted .packet-payload')].map(td => !!td.querySelector('.packet-locked svg'))")
            check(locks == [True, True], f"both captured frames show a lock ({locks})")
            check(page.eval(LEAKS) == [], "no plain text or ciphertext anywhere on the page")
            page.shot(os.path.join(out, "level5-closeup-packets.png"), "#packet-panel")
        bad = page.eval(cut_off)
        check(bad == [], f"nothing cut off or overlapping at the end ({bad})")
        page.click("summary-btn", 0.4)
        page.click("summary-continue", 1.5)
        later = [m for m in LEVELS if m > n]
        to = f"#/arp/{later[0]}" if later else "#/arp"
        check(page.eval("location.hash") == to, f"Continue goes on to {to} without asking ({page.eval('location.hash')})")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- cards: the briefing before a level and the summary after it ------------------

def run_cards(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    is_open = "document.getElementById('%s').open"
    fits = """(() => { const r = document.getElementById('%s').getBoundingClientRect();
      return r.top >= 0 && r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight; })()"""
    watch = "window.__sent = []; const f0 = window.fetch; window.fetch = (u, o) => { if (String(u).includes('/api/event')) window.__sent.push(JSON.parse(o.body).type); return f0(u, o); }; 1"
    for n, level in LEVELS.items():
        print(level.title)
        for w, h in ((1920, 1080), (1280, 720)):
            page.open("dark", w, h, briefing=False, intro=True, at=f"#/arp/{n}")
            if not level.briefing:
                check(not page.eval(is_open % "briefing-card") and page.eval(is_open % "intro-dialog"),
                      f"{w}x{h}: no briefing, so the scenario card comes first")
                continue
            check(page.eval(is_open % "briefing-card") and not page.eval(is_open % "intro-dialog"),
                  f"{w}x{h}: the briefing card comes before the scenario card")
            text = page.eval("document.getElementById('briefing-card-text').textContent.trim()")
            check(text == level.briefing, f"{w}x{h}: with the level's briefing ({text!r})")
            check(page.eval(fits % "briefing-card") and page.eval("document.activeElement.id") == "briefing-card-go",
                  f"{w}x{h}: it fits, focus on its button")
            page.shot(os.path.join(out, f"level{n}-{w}x{h}-briefing.png"))
            page.key("Enter", wait_s=0.5)
            check(not page.eval(is_open % "briefing-card") and page.eval(is_open % "intro-dialog"),
                  f"{w}x{h}: the button goes on to the scenario card")
        page.click("intro-start", 1.0)
        page.reload()
        check(not page.eval(is_open % "briefing-card") and not page.eval(is_open % "intro-dialog"), "both are shown once")
        page.eval(watch)
        page.type(level.solution)
        check(page.wait_for(is_open % "summary-card", 6), "the summary opens after the winning command")
        s = level.summary
        rows = page.eval("[...document.querySelectorAll('#summary-rows > div')].map(d => [d.querySelector('dt').textContent, d.querySelector('dd').textContent])")
        labels = [label for label, _ in rows]
        order = [x for x in labels if x in ("Attack", "Defence", "Weakness type", "Cost", "In practice")]
        bonus = [level.bonus.label] if level.bonus else []
        check(labels[-1:] == (bonus or ["In practice"]) and labels.count("Quiet") == len(bonus), f"and the bonus only where there is one ({labels})")
        check(order == ["Attack", "Defence", "Weakness type", "Cost", "In practice"], f"its five fields, in order ({labels})")
        got = dict(rows)
        plain = lambda t: (t or "none").replace("`", "")
        check(got["Attack"] == plain(s.attack) and got["Defence"] == plain(s.defence) and got["Weakness type"] == plain(s.weakness)
              and got["Cost"] == plain(s.cost) and got["In practice"] == plain(s.practice),
              f"with the level's texts, \"none\" where there is nothing ({got})")
        check(page.eval("document.getElementById('summary-next').textContent") == f"Next: {s.next}", "then the Next line")
        check(page.eval(fits % "summary-card") and page.eval("document.activeElement.id") == "summary-continue", "it fits, focus on Continue")
        page.shot(os.path.join(out, f"level{n}-1280x720-summary.png"))
        check(page.eval("window.__sent") == ["summary_open"], f"opening it is noted once for the log ({page.eval('window.__sent')})")
        page.key("Escape", wait_s=0.4)
        check(not page.eval(is_open % "summary-card") and page.eval("!!document.getElementById('summary-btn')"),
              "Esc closes it, and a Summary button stays in the top bar")
        page.click("summary-btn", 0.4)
        check(page.eval(is_open % "summary-card"), "the button opens it again")
        page.click("summary-close", 0.3)
        page.click("reset-btn", 1.0)
        check(page.eval("!document.getElementById('summary-btn') && !document.getElementById('summary-card').open"), "Reset takes it away")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- packetpanel: what your machine saw -------------------------------------------

def run_packetpanel(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    rows = """[...document.querySelectorAll('#packets tbody tr')].map(tr => ({cells: [...tr.children].map(td => td.innerText.trim().toLowerCase()),
      broadcast: tr.classList.contains('is-broadcast'), taken: tr.classList.contains('is-taken'), locked: tr.classList.contains('is-encrypted')}))"""
    page.open("dark", 1280, 720, briefing=False, at="#/arp/2")
    check(page.eval(rows) == [] and "Nothing yet" in page.eval("document.querySelector('.packet-empty').textContent"),
          "start: empty, and says why")
    page.type(["wait"])
    check(page.eval(rows) == [], "the victim's traffic does not reach you before the attack")
    page.type(["ping 10.0.0.1"])
    r = page.eval(rows)
    check([x["cells"][0] for x in r] == [str(i + 1) for i in range(len(r))] and len(r) >= 4, f"frames are numbered in time order ({len(r)})")
    check(r[0]["broadcast"] and "broadcast" in r[0]["cells"][2] and r[0]["cells"][3] == "arp" and not any(x["broadcast"] for x in r[1:]),
          f"the ARP question is marked as a broadcast ({r[0]['cells']})")
    check(any(x["cells"][3] == "icmp" for x in r), "the ping is there")
    page.shot(os.path.join(out, "closeup-1-ping.png"), "#packet-panel")
    page.type([*LEVELS[2].solution[1:4]])
    r = page.eval(rows)
    taken = [x["cells"] for x in r if x["taken"]]
    check(len(taken) == 2 and all("forwarded" in c[4] for c in taken), f"both captured frames, and that you passed them on ({taken})")
    check(taken and taken[0][1] == "10.0.0.5" and taken[0][2] == "203.0.113.7" and taken[1][1] == "203.0.113.7",
          "with who sent them and to whom")
    s = page.eval("(() => { const b = document.querySelector('.packet-scroll'); return b.scrollTop + b.clientHeight >= b.scrollHeight - 2; })()")
    check(s, "the newest frame is in view")
    page.type(["forward off", "wait"])
    page.close_summary()
    r = page.eval(rows)
    check(r[-1]["taken"] and "forwarded" not in r[-1]["cells"][4] and "dropped" in r[-1]["cells"][4],
          f"with forwarding off the frame says it was dropped ({r[-1]['cells']})")
    page.shot(os.path.join(out, "level2-1280x720-packets.png"))
    page.shot(os.path.join(out, "closeup-2-captured.png"), "#packet-panel")
    page.click("reset-btn", 1.0)
    check(page.eval(rows) == [], "Reset empties the list")

    # Level 5, for real: what you capture is encrypted; the packets of your own ping are not.
    page.open("dark", 1280, 720, briefing=False, at="#/arp/5")
    page.type([*LEVELS[5].solution, "ping 10.0.0.1"])
    page.close_summary()
    r = page.eval(rows)
    locked = [x["cells"] for x in r if x["locked"]]
    check([c[3] for c in locked] == ["http", "http"] and not any(x["locked"] for x in r if x["cells"][3] != "http"),
          f"Level 5: the captured frames are locked, and no others ({locked})")
    check(len(locked) == 2 and [c[4].split() for c in locked] == [["encrypted", "forwarded"], ["encrypted", "dropped"]]
          and page.eval("document.querySelectorAll('#packets .packet-locked svg').length") == 2,
          "a lock and what you did with it, and no payload")
    check(page.eval(LEAKS) == [], "no plain text or ciphertext anywhere on the page")
    page.shot(os.path.join(out, "closeup-3-encrypted.png"), "#packet-panel")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- monitor: Level 4's records and alarms ------------------------------------------

def run_monitor(page, out):
    """Level 4: the monitor's records and alarms, in the panel and in the terminal."""
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    level = LEVELS[4]
    attack = level.solution[1]
    alarm = "10.0.0.1 was ..:01, now ..:09"
    panel = """(() => { const items = (id) => [...document.querySelectorAll('#' + id + ' li')].map(e => e.textContent);
      return {records: items('monitor-records'), alarms: items('monitor-alarms')}; })()"""
    terminal = "document.getElementById('term-out').textContent"
    # Where the panel is, whether its text stays inside it, and the size of the map's smallest text.
    look = """(() => { const m = document.getElementById('monitor-panel').getBoundingClientRect(), d = document.getElementById('defence-panel').getBoundingClientRect();
      const inside = [...document.querySelectorAll('#monitor-panel h3, #monitor-panel li')].every(e => { const r = e.getBoundingClientRect();
        return r.left >= m.left && r.right <= m.right && r.top >= m.top && r.bottom <= m.bottom; });
      const map = document.getElementById('map'), k = map.getScreenCTM().a;
      return {under: Math.abs(m.top - d.bottom) < 4 && m.left === d.left, inside, height: Math.round(m.height),
              text: Math.min(...[...map.querySelectorAll('text')].map(t => parseFloat(getComputedStyle(t).fontSize) * k))}; })()"""
    page.open("dark", 1280, 720, briefing=False, at="#/arp/1")
    check(page.eval("!document.getElementById('monitor-panel')"), "level 1: no monitor, so no panel")
    for w, h in ((1920, 1080), (1280, 720)):
        where = f"{w}x{h}"
        page.open("dark", w, h, briefing=False, at="#/arp/4")
        start = page.eval(look)
        check(start["under"] and start["inside"], f"{where}: the panel is right under the defence, its text inside it ({start})")
        check(start["text"] >= 10, f"{where}: it leaves the map room: no text on it is under 10 px ({start['text']:.1f})")
        r = page.eval(panel)
        check(r == {"records": ["? ?", "10.0.0.5 ..:05", "10.0.0.9 ..:09"], "alarms": ["none"]},
              f"{where}: three records, the undiscovered one hidden, and no alarms ({r})")
        page.shot(os.path.join(out, f"{where}-1-start.png"))

        page.type(["wait"])
        check(page.eval(panel)["alarms"] == ["none"] and "ALARM" not in page.eval(terminal), f"{where}: ordinary traffic raises no alarm")
        page.type(level.solution[:1])
        r = page.eval(panel)
        check(r == {"records": ["10.0.0.1 ..:01", "10.0.0.5 ..:05", "10.0.0.9 ..:09"], "alarms": ["none"]},
              f"{where}: the gateway's genuine answer raises no alarm, and its record can be read now ({r})")

        page.type([attack])
        r = page.eval(panel)
        check(r["alarms"] == [alarm], f"{where}: the forged reply raises the alarm in the panel ({r['alarms']})")
        check("Monitor: ALARM. 10.0.0.1 was aa:aa:aa:aa:aa:01, now aa:aa:aa:aa:aa:09." in page.eval(terminal),
              f"{where}: and in the terminal, in full")
        check("Alarm" in page.eval("document.getElementById('status-line').textContent"), f"{where}: the status line says so")
        check("..:09" in page.eval("document.getElementById('badge-victim').textContent"), f"{where}: the victim's entry changed all the same")
        page.shot(os.path.join(out, f"{where}-2-alarm.png"))
        page.type(["explain"])
        check("ALARM: pairing changed" in page.eval(terminal), f"{where}: explain shows the monitor's check")
        page.type([attack])
        check(page.eval(panel)["alarms"] == [alarm], f"{where}: the same reply again raises no second alarm")

        page.type(level.solution[2:])
        check(page.wait_for("document.getElementById('summary-card').open", 6), f"{where}: the traffic is captured and the level is won")
        page.shot(os.path.join(out, f"{where}-3-summary.png"))
        page.click("summary-close", 0.3)
        page.type(["arp-reply --to 10.0.0.1 --claim 10.0.0.5"])
        r, end = page.eval(panel), page.eval(look)
        check(r["alarms"] == [alarm, "10.0.0.5 was ..:05, now ..:09"], f"{where}: another change is added after the first ({r['alarms']})")
        check(end["inside"] and end["height"] == start["height"], f"{where}: both alarms fit, and the panel keeps its height ({end})")
        page.shot(os.path.join(out, f"{where}-4-two-alarms.png"))
        page.click("reset-btn", 1.0)
        check(page.eval(panel)["alarms"] == ["none"], f"{where}: Reset clears the alarms")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- office: Level 6's three workstations -------------------------------------------

def run_office(page, out):
    """Level 6: its map, its two defences, nmap, and both recorded solutions played to the end."""
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    level = LEVELS[6]
    secret = [t for a in level.scheduled if a.encrypted for t in (a.payload, a.reply)]
    leaks = "%s.filter(t => document.documentElement.outerHTML.includes(t))" % json.dumps(secret + [scramble(t) for t in secret])
    terminal = "document.getElementById('term-out').textContent"
    ticks = "[...document.querySelectorAll('#goal-ticks li')].map(e => e.classList.contains('met'))"
    table = "document.getElementById('badge-%s').textContent"
    smallest = """(() => { const map = document.getElementById('map'), k = map.getScreenCTM().a;
      return Math.min(...[...map.querySelectorAll('text')].map(t => parseFloat(getComputedStyle(t).fontSize) * k)); })()"""
    # Texts on the map that touch another one or leave the drawing.
    crowded = """(() => { const map = document.getElementById('map'), m = map.getBoundingClientRect(), bad = [];
      const texts = [...map.querySelectorAll('text')].filter(t => t.textContent.trim() && t.getBoundingClientRect().width > 0);
      const box = (t) => { const r = t.getBoundingClientRect(); return {l: r.left + 1, r: r.right - 1, t: r.top + r.height * 0.25, b: r.bottom - r.height * 0.25}; };
      texts.forEach((t, i) => { const a = box(t);
        if (a.l < m.left - 1 || a.r > m.right + 1 || a.t < m.top || a.b > m.bottom) bad.push(t.textContent + ' (outside)');
        texts.slice(i + 1).forEach(u => { const b = box(u);
          if (a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b) bad.push(t.textContent + ' / ' + u.textContent); }); });
      return bad; })()"""
    quiet = "[...document.querySelectorAll('#summary-rows > div')].filter(d => d.querySelector('dt').textContent === 'Quiet').map(d => d.querySelector('dd').textContent)"
    stations = ("reception", "intranet", "accounts")

    for w, h in ((1920, 1080), (1280, 720)):
        where = f"{w}x{h}"
        page.open("dark", w, h, briefing=False, at="#/arp/4")
        least = page.eval(smallest)
        page.open("dark", w, h, briefing=False, intro=True, at="#/arp/6")
        check(page.eval("document.getElementById('intro-dialog').open") and not page.eval("document.getElementById('briefing-card').open"),
              f"{where}: the scenario card comes first, with no briefing card")
        check(level.intro.text in page.eval("document.getElementById('intro-dialog').textContent"), f"{where}: with the level's text")
        page.shot(os.path.join(out, f"{where}-1-scenario.png"))

        page.open("dark", w, h, briefing=False, at="#/arp/6")
        size = page.eval(smallest)
        check(size >= least - 0.05, f"{where}: the map's smallest text is no smaller than Level 4's ({size:.1f} px, {least:.1f} px)")
        r = page.eval("[...document.querySelectorAll('#defence-panel li')].map(li => ['h3', '.chip', 'p'].map(q => li.querySelector(q).textContent))")
        check(r == [[d.name, d.label, d.line] for d in level.defences], f"{where}: both defences are in the panel ({r})")
        page_text = page.eval("document.documentElement.outerHTML")
        check(not any(ip in page_text for ip in ("10.0.0.11", "10.0.0.12", "10.0.0.13")), f"{where}: no workstation's address is in the page yet")
        page.shot(os.path.join(out, f"{where}-2-start.png"))
        page.type(["wait"])
        check(level.nothing_poisoned in page.eval("document.getElementById('coach').textContent"), f"{where}: waiting too early says why nothing was captured")
        page.type(["wait"])
        check("unseen traffic" in page.eval(terminal) and "blue42" not in page.eval("document.documentElement.outerHTML"),
              f"{where}: the login passes by without being shown")
        page.shot(os.path.join(out, f"{where}-2-unseen.png"))
        page.click("reset-btn", 1.0)

        page.type(level.solution[:1])
        text = page.eval(terminal)
        check("Nmap done: 256 IP addresses (5 hosts up)" in text and "203.0.113.7" not in text.split("nmap -sn")[-1], f"{where}: nmap finds the five hosts on the LAN")
        rows = page.eval("Object.fromEntries(%s.map(n => [n, document.getElementById('badge-' + n).textContent]))" % json.dumps([*stations, "gateway"]))
        check("static" in rows["reception"] and all("dynamic" in rows[n] and "static" not in rows[n] for n in ("intranet", "accounts", "gateway")),
              f"{where}: four tables, each with its type; only Reception's entry is static")
        check(page.eval(crowded) == [], f"{where}: no text on the map touches another or leaves it ({page.eval(crowded)})")
        page.shot(os.path.join(out, f"{where}-3-discovered.png"))
        page.shot(os.path.join(out, f"{where}-3-map.png"), ".map-panel")
        page.send("arp-reply --to 10.0.0.11 --claim 10.0.0.1")
        check(page.wait_for("!!document.querySelector('#layer-packets .mark-bad')", 8), f"{where}: the forged reply to Reception gets a red mark")
        check(page.eval(crowded) == [], f"{where}: the mark's word covers nothing ({page.eval(crowded)})")
        page.shot(os.path.join(out, f"{where}-4-rejected.png"), ".map-panel")
        page.settle()
        check("Rejected: Reception's entry" in page.eval("document.getElementById('coach').textContent") and "..:01" in page.eval(table % "reception"),
              f"{where}: it is rejected, and Reception's entry stays")

        page.type(level.solution[1:4])
        check(all("..:09" in page.eval(table % n) for n in ("intranet", "accounts", "gateway")) and page.eval(crowded) == [],
              f"{where}: three tables poisoned, the map still clear ({page.eval(crowded)})")
        page.shot(os.path.join(out, f"{where}-5-poisoned.png"))
        page.type(level.solution[4:7])
        check(page.eval(ticks) == [True, True, False], f"{where}: after three waits the first two steps are done ({page.eval(ticks)})")
        r = page.eval("document.getElementById('packets').textContent")
        check("visitors today: 3" in r and "pw=blue42" in r and page.eval("document.querySelectorAll('#packets .is-encrypted').length") == 1,
              f"{where}: Reception's reply and the login can be read, Accounts' request is locked")
        page.type(level.solution[7:])
        check(page.wait_for("document.getElementById('summary-card').open", 8), f"{where}: the recorded solution wins")
        check(page.eval(quiet) == [level.bonus.no], f"{where}: Quiet says no ({page.eval(quiet)})")
        page.shot(os.path.join(out, f"{where}-6-summary-not-quiet.png"))
        page.click("summary-close", 0.3)
        check(page.eval(crowded) == [], f"{where}: the map is clear at the end ({page.eval(crowded)})")
        page.shot(os.path.join(out, f"{where}-7-won.png"))
        check(page.eval(leaks) == [], f"{where}: nothing of Accounts' traffic, plain or scrambled, is in the page")

        page.click("reset-btn", 1.0)
        page.type(QUIET_SOLUTION[:6])
        check(page.eval(ticks) == [False, False, True], f"{where}: the quiet way cuts Accounts off first ({page.eval(ticks)})")
        page.type(QUIET_SOLUTION[6:])
        check(page.wait_for("document.getElementById('summary-card').open", 8), f"{where}: the quiet solution wins")
        check(page.eval(quiet) == [level.bonus.yes], f"{where}: Quiet says yes ({page.eval(quiet)})")
        check(page.eval("(() => { const r = document.getElementById('summary-card').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()"),
              f"{where}: the summary fits with the extra row")
        page.shot(os.path.join(out, f"{where}-8-summary-quiet.png"))
        check(page.eval(leaks) == [], f"{where}: and again nothing of Accounts' traffic is in the page")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- tcp: TCP Level 1, from the first look to the end -------------------------------

# Shared with tcp2.
SHOP_SMALLEST = """(() => { const map = document.getElementById('map'), k = map.getScreenCTM().a;
      return Math.min(...[...map.querySelectorAll('text')].map(t => parseFloat(getComputedStyle(t).fontSize) * k)); })()"""
# Text that touches other text on the map, leaves its panel, or is cut off by it; panels that overlap.
# A text's box is taller than its letters, so a little of it is let off at the top and bottom.
SHOP_CROWDED = """(() => { const bad = [], hit = (a, b) => a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b;
      const box = (e, slack) => { const r = document.createRange(); r.selectNodeContents(e); const q = r.getBoundingClientRect();
        return {l: q.left + 1, r: q.right - 1, t: q.top + q.height * slack, b: q.bottom - q.height * slack, w: q.width}; };
      const none = (what, list) => list.forEach((a, i) => list.slice(i + 1).forEach(b => {
        if (hit(a[1], b[1])) bad.push(`${what}: ${a[0]} / ${b[0]}`); }));
      const inside = (outer, e, slack) => { const o = document.querySelector(outer).getBoundingClientRect(), q = box(e, slack);
        if (q.w && (q.l < o.left || q.r > o.right || q.t < o.top || q.b > o.bottom)) bad.push(`outside ${outer}: ${e.textContent}`); };
      const texts = [...document.querySelectorAll('#map text')].filter(t => t.textContent.trim() && t.getBoundingClientRect().width);
      texts.forEach(t => inside('#map', t, 0.25));
      none('map', texts.map(t => [t.textContent, box(t, 0.25)]));
      document.querySelectorAll('#defence-panel h3, #defence-panel p').forEach(e => inside('#defence-panel', e, 0));
      document.querySelectorAll('#link-panel h3, #link-panel p').forEach(e => inside('#link-panel', e, 0));
      const slots = [...document.querySelectorAll('.queue-slots li')];
      document.querySelectorAll('.queue-panel h3, .queue-panel h4, .queue-panel p, .queue-panel li').forEach(e => inside('.queue-panel', e, 0));
      slots.forEach(e => { if (e.scrollWidth > e.clientWidth || e.scrollHeight > e.clientHeight) bad.push('cut off: ' + e.textContent); });
      document.querySelectorAll('.command code, .command span').forEach(e => inside('#command-panel', e, 0));
      none('commands', [...document.querySelectorAll('.command code, .command span')].map(e => [e.textContent, box(e, 0.2)]));
      document.querySelectorAll('.topbar h1, #goal-now').forEach(e => inside('.topbar', e, 0.1));
      inside('.map-foot', document.getElementById('status-line'), 0);
      document.querySelectorAll('#packets tbody tr').forEach(tr => none('packets', [...tr.children].map(td => [td.textContent, box(td, 0.1)])));
      none('panels', [...document.querySelectorAll('.map-panel, .queue-panel, #command-panel, .terminal-box, #packet-panel, .log-panel')]
        .map(e => { const r = e.getBoundingClientRect(); return [e.id || e.className, {l: r.left + 1, r: r.right - 1, t: r.top + 1, b: r.bottom - 1}]; }));
      return bad; })()"""
SHOP_QUEUE = """(() => { const p = document.getElementById('queue-server'); return {
      used: p.querySelector('.queue-used').textContent, slots: [...p.querySelectorAll('.queue-slots li')].map(e => e.innerText.replace(/\\s+/g, ' ').trim()),
      full: p.classList.contains('is-full')}; })()"""
SHOP_PACKETS = """[...document.querySelectorAll('#packets tbody tr')].map(tr => [...tr.children].map(td => td.innerText.replace(/\\s+/g, ' ').trim()))"""
SHOP_CABLES = "[...document.querySelectorAll('.cable')].map(e => e.getAttribute('class').match(/cable-(\\w+)/)[1])"
SHOP_WORDS = "[...document.querySelectorAll('#layer-packets .packet-mark, #layer-packets .packet-label')].map(e => e.textContent.trim())"

def run_tcp(page, out):
    """TCP Level 1: a normal handshake, the flood, the queue filling, the refusal and what is said after it."""
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    level = TCP_LEVEL
    flood, wait = level.solution
    connect = "connect --to 203.0.113.7 --port 80"
    won = "Status: Goal reached: the server refused the customer"
    status = "document.getElementById('status-line').textContent"
    smallest, crowded, queue, packets, states, words = SHOP_SMALLEST, SHOP_CROWDED, SHOP_QUEUE, SHOP_PACKETS, SHOP_CABLES, SHOP_WORDS

    def look(where):
        size, bad = page.eval(smallest), page.eval(crowded)
        check(size >= 10.7 - 0.05, f"{where}: no map text is under 10.7 px ({size:.2f})")
        check(bad == [], f"{where}: nothing overlaps or is cut off ({bad})")

    def moving(line, wanted, shot):
        """Run a line; whether ``wanted`` was written on the map while its packets moved, clear of the hosts."""
        page.send(line)
        seen = page.wait_for(f"{words}.some(t => t.includes({json.dumps(wanted)}))", 8)
        bad = page.eval(crowded)
        page.shot(os.path.join(out, shot), ".map-panel")
        page.settle()
        check(seen, f"{where}: the map says {wanted!r} as the packets move")
        check(bad == [], f"{where}: and it covers nothing ({bad})")

    for w, h in ((1920, 1080), (1280, 720)):
        where = f"{w}x{h}"
        page.open("dark", w, h, briefing=False, intro=True, at="#/tcp/1")
        check(page.eval("document.getElementById('intro-dialog').open") and not page.eval("document.getElementById('briefing-card').open"),
              f"{where}: the level opens on its scenario card, with no briefing card")
        check(level.intro.text == page.eval("document.getElementById('intro-text').textContent"), f"{where}: with the level's text")
        page.shot(os.path.join(out, f"{where}-1-scenario.png"))

        page.open("dark", w, h, briefing=False, at="#/tcp/1")
        r = page.eval("[...document.querySelectorAll('#command-panel .command code')].map(e => e.textContent.split(' ')[0])")
        check(r == list(level.allowed), f"{where}: the list has the level's commands only ({r})")
        check(page.eval("!document.getElementById('captured-counter')"), f"{where}: no captured count beside YOU")
        check(page.eval(queue) == {"used": "0 of 8 used", "slots": ["empty"] * 8, "full": False}, f"{where}: eight empty slots ({page.eval(queue)})")
        check(page.eval(states).count("waiting") == 2 and page.eval(LEGEND) == "waiting", f"{where}: the customer's cables are waiting, and the legend says so")
        check(page.eval(status) == "Status: The customer has not connected to the server yet", f"{where}: the status line at the start ({page.eval(status)!r})")
        look(f"{where}, start")
        page.shot(os.path.join(out, f"{where}-2-start.png"))

        page.type([connect])
        r = page.eval(packets)
        check([x[1:4] for x in r] == [
            ["192.0.2.9", "203.0.113.7", "TCP SYN port 80 seq 1000"],
            ["203.0.113.7", "192.0.2.9", "TCP SYN/ACK port 80 seq 5000000 ack 1001"],
            ["192.0.2.9", "203.0.113.7", "TCP ACK port 80 seq 1001 ack 5000001"]], f"{where}: a connection is three rows, with their numbers ({r})")
        check(page.eval("(() => { const b = document.querySelector('.packet-scroll'); return b.scrollHeight - b.clientHeight; })()") <= 2,
              f"{where}: all three can be read without scrolling")
        page.shot(os.path.join(out, f"{where}-3-handshake.png"))
        look(f"{where}, connected")

        moving(flood, "SYN x12", f"{where}-4-flood.png")
        r = page.eval(packets)
        check(len([x for x in r if "SYN port" in x[3]]) == 2 and r[3][3] == "TCP SYN port 80 x12 seq 1000",
              f"{where}: the flood is one row, x12 ({r[3]})")
        check(page.eval(queue) == {"used": "8 of 8 used", "slots": ["192.0.2.9 age 0"] * 8, "full": True}, f"{where}: it fills the queue ({page.eval(queue)})")
        look(f"{where}, flooded")
        page.shot(os.path.join(out, f"{where}-5-full.png"))

        moving(wait, "dropped", f"{where}-6-dropped.png")
        check(page.wait_for("document.getElementById('summary-card').open", 6), f"{where}: the wait wins the level")
        check(page.eval("(() => { const r = document.getElementById('summary-card').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()"),
              f"{where}: the summary fits")
        page.shot(os.path.join(out, f"{where}-7-summary.png"))
        page.click("summary-close", 0.3)
        check(page.eval(queue) == {"used": "8 of 8 used", "slots": ["192.0.2.9 age 1"] * 8, "full": True}, f"{where}: the queue is still 8 of 8, a tick older ({page.eval(queue)})")
        check(page.eval(states).count("refused") == 2 and page.eval(LEGEND) == "refused" and page.eval("[...document.querySelectorAll('#layer-tags text')].map(e => e.textContent)") == ["refused"],
              f"{where}: the customer's cables show the refusal, named once")
        check(page.eval("document.getElementById('goal-now').textContent") == "Goal reached" and page.eval("[...document.querySelectorAll('#goal-ticks .met')].length") == 1,
              f"{where}: the goal is complete")
        check(page.eval(status) == won, f"{where}: the status line says how ({page.eval(status)!r})")
        look(f"{where}, won")
        page.shot(os.path.join(out, f"{where}-8-won.png"))

        page.type([wait] * 3)
        check(page.eval(queue)["used"] == "0 of 8 used" and page.eval(states).count("connected") == 2 and page.eval(LEGEND) == "connected",
              f"{where}: the queue empties and the customer gets in")
        check(page.eval(status) == won and page.eval("document.getElementById('goal-now').textContent") == "Goal reached" and page.eval("!!document.getElementById('summary-btn')"),
              f"{where}: the level still reads as won ({page.eval(status)!r})")
        look(f"{where}, afterwards")
        page.shot(os.path.join(out, f"{where}-9-afterwards.png"))

        # A flood that is too small, and a port nobody listens on.
        page.click("reset-btn", 1.0)
        page.type([flood.replace("12", "3")])
        check(page.eval(queue)["slots"] == ["192.0.2.9 age 0"] * 3 + ["empty"] * 5, f"{where}: three SYNs use three slots")
        moving(wait, "connected", f"{where}-10-connected.png")
        check(page.eval(status) == "Status: The customer is connected to the server" and not page.eval("document.getElementById('summary-card').open"),
              f"{where}: and the customer still gets in ({page.eval(status)!r})")
        moving(connect.replace("80", "443"), "refused", f"{where}-11-refused.png")

    # Claimed sources belong to a later level, but the page can show them: the addresses are
    # changed on their way to the page, to the longest ones there are.
    where = "1280x720"
    page.type([flood + " --from random"])
    check("There is no --from here." in page.eval("document.getElementById('term-out').textContent") and "--from" not in page.eval("document.getElementById('command-panel').textContent"),
          "--from is neither listed nor taken")
    page.open("dark", 1280, 720, briefing=False, at="#/tcp/1")
    page.eval("""(() => { const f = window.fetch;
      window.fetch = async (u, o) => { const r = await f(u, o); if (!String(u).includes('/api/command')) return r;
        const body = await r.json(), snap = body.snapshot;
        snap.frames = snap.frames.filter(x => x.count).map(x => ({...x, src: '198.18.100.100', sources: x.count}));
        snap.tcp[0].half_open.forEach((e, i) => { e.ip = `198.18.100.10${i}`; });
        return new Response(JSON.stringify(body), {status: r.status, headers: {'Content-Type': 'application/json'}}); };
      return 1; })()""")
    page.type([flood])
    r, q = page.eval(packets), page.eval(queue)
    check([x[1:4] for x in r] == [["12 sources", "203.0.113.7", "TCP SYN port 80 x12 seq 1000"]] and q["slots"] == [f"198.18.100.10{i} age 0" for i in range(8)],
          f"many sources are one row and eight different slots ({r}, {q['slots']})")
    look("many sources")
    page.shot(os.path.join(out, f"{where}-12-sources.png"))

    # An outcome the page does not know is drawn without a mark: the answer is changed on its way to the page.
    page.open("dark", 1280, 720, briefing=False, at="#/tcp/1")
    page.eval("""(() => { const f = window.fetch; window.__marks = 0; window.__errors = 0;
      window.addEventListener('error', () => window.__errors++); window.addEventListener('unhandledrejection', () => window.__errors++);
      new MutationObserver(() => { window.__marks += document.querySelectorAll('#layer-packets .packet-mark').length; })
        .observe(document.getElementById('layer-packets'), {childList: true, subtree: true});
      window.fetch = async (u, o) => { const r = await f(u, o); if (!String(u).includes('/api/command')) return r;
        const body = await r.json(); window.__changed = body.animations.length;
        body.animations.forEach(a => { a.outcome = 'something_new'; });
        return new Response(JSON.stringify(body), {status: r.status, headers: {'Content-Type': 'application/json'}}); };
      return 1; })()""")
    page.type([wait])
    r = page.eval("({changed: window.__changed, marks: window.__marks, errors: window.__errors})")
    check(r["changed"] > 0 and r["marks"] == 0 and r["errors"] == 0, f"an unknown outcome draws no mark and breaks nothing ({r})")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- tcp2: TCP Level 2, the blocklist and the two ways round it -----------------------

def run_tcp2(page, out):
    """TCP Level 2: the old flood gets you blocked, then both ways to win, at both sizes."""
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    level = TCP_LEVEL_2
    flood, wait = level.solution
    own = flood.replace(" --from random", "")
    status = "document.getElementById('status-line').textContent"
    won = "Status: Goal reached: the server refused the customer"
    blocks = """(() => { const b = document.querySelector('.queue-blocks'); return {
      limit: b.querySelector('p').textContent, blocked: [...b.querySelectorAll('ul .chip')].map(e => e.textContent), none: b.innerText.toLowerCase().includes('none')}; })()"""
    rows = "Object.fromEntries([...document.querySelectorAll('#summary-rows > div')].map(d => [d.querySelector('dt').textContent, d.querySelector('dd').textContent]))"
    fits = "(() => { const r = document.getElementById('%s').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()"
    coach = "document.getElementById('coach').textContent"

    def look(what):
        size, bad = page.eval(SHOP_SMALLEST), page.eval(SHOP_CROWDED)
        check(size >= 10.7 - 0.05, f"{where}, {what}: no map text is under 10.7 px ({size:.2f})")
        check(bad == [], f"{where}, {what}: nothing overlaps or is cut off ({bad})")

    def moving(line, wanted, box, shot):
        """Run a line: the mark must say ``wanted``, with a boxed cross on the cable only for a blocked packet."""
        page.send(line)
        seen = page.wait_for("[...document.querySelectorAll('#layer-packets .packet-mark')].some(t => t.textContent.trim() === %s)" % json.dumps(wanted), 8)
        boxed = page.eval("!!document.querySelector('#layer-packets .blocked-cross')")
        size, bad = page.eval(SHOP_SMALLEST), page.eval(SHOP_CROWDED)
        page.shot(os.path.join(out, shot), ".map-panel")
        page.settle()
        check(size >= 10.7 - 0.05, f"{where}: it is no smaller than 10.7 px either ({size:.2f})")
        check(seen and boxed == box, f"{where}: the map says {wanted!r}, {'with' if box else 'without'} a boxed cross on the cable")
        check(bad == [], f"{where}: and it covers nothing ({bad})")

    def summary(bonus, shot):
        check(page.wait_for("document.getElementById('summary-card').open", 6), f"{where}: the level is won")
        r, s = page.eval(rows), level.summary
        check([r["Attack"], r["Defence"], r["Weakness type"], r["Cost"], r["In practice"]] == [s.attack, s.defence, s.weakness, s.cost, s.practice],
              f"{where}: the summary has the level's texts")
        check(r[level.bonus.label] == bonus, f"{where}: and the bonus ({r[level.bonus.label]!r})")
        check(page.eval(fits % "summary-card"), f"{where}: it fits")
        page.shot(os.path.join(out, shot))
        page.click("summary-close", 0.3)
        check(page.eval(status) == won, f"{where}: the status line says how it was won ({page.eval(status)!r})")

    for w, h in ((1920, 1080), (1280, 720)):
        where = f"{w}x{h}"
        page.open("dark", w, h, briefing=False, intro=True, at="#/tcp/2")
        check(page.eval("document.getElementById('briefing-card').open") and page.eval("document.getElementById('briefing-card-text').textContent.trim()") == level.briefing,
              f"{where}: the level opens on its briefing card, with the level's text")
        check(page.eval(fits % "briefing-card"), f"{where}: which fits")
        page.shot(os.path.join(out, f"{where}-1-briefing.png"))
        page.click("briefing-card-go", 0.5)
        check(page.eval("document.getElementById('intro-dialog').open") and page.eval("document.getElementById('intro-text').textContent") == level.intro.text,
              f"{where}: then the scenario card")
        page.shot(os.path.join(out, f"{where}-2-scenario.png"))

        page.open("dark", w, h, briefing=False, at="#/tcp/2")
        r = page.eval("['defence-name', 'defence-label', 'defence-line'].map(i => document.getElementById(i).textContent)")
        check(r == [level.defence.name, "prevent", level.defence.line], f"{where}: the defence panel names it, with its label ({r})")
        r = page.eval("""(() => { const d = document.getElementById('defence-panel').getBoundingClientRect(), q = document.getElementById('queue-server').getBoundingClientRect();
          return Math.abs(q.top - d.bottom) < 4 && q.left === d.left; })()""")
        check(r, f"{where}: the queue is joined to it, right underneath")
        check(page.eval(blocks) == {"limit": "Blocks an address after 4 half-open connections", "blocked": [], "none": True}, f"{where}: the limit in words, nobody blocked ({page.eval(blocks)})")
        r = page.eval("document.querySelector('#cmd-send-syn code').textContent")
        check(r == "send-syn --to <ip> --port <n> [--from <ip>|random] [--count <n>]", f"{where}: send-syn shows --from here ({r})")
        check(page.eval(status) == f"Status: {level.defence.status}", f"{where}: the status line is the defence's ({page.eval(status)!r})")
        look("start")
        height = page.eval("document.querySelector('.map-panel').getBoundingClientRect().height")
        page.shot(os.path.join(out, f"{where}-3-start.png"))

        # The attack of Level 1.
        moving(own, "blocked", True, f"{where}-4-blocked.png")
        q = page.eval(SHOP_QUEUE)
        check(q["used"] == "4 of 8 used" and q["slots"] == ["192.0.2.9 age 0"] * 4 + ["empty"] * 4, f"{where}: your own flood gets four places ({q})")
        check(page.eval(blocks)["blocked"] == ["192.0.2.9"], f"{where}: and your address on the blocklist ({page.eval(blocks)})")
        check("has blocked your address" in page.eval(coach) and "dropped 8 SYNs because of the block" in page.eval(coach), f"{where}: the card says so ({page.eval(coach)!r})")
        check("kept 4 and dropped 8 (your address is blocked)" in page.eval("document.getElementById('term-out').textContent"), f"{where}: and so does the terminal")
        check(page.eval("document.querySelector('.map-panel').getBoundingClientRect().height") == height, f"{where}: the map keeps its size")
        look("blocked")
        page.shot(os.path.join(out, f"{where}-5-own-flood.png"))
        page.type([wait])
        check(page.eval(status) == "Status: The customer is connected to the server" and page.eval("document.getElementById('goal-now').textContent") != "Goal reached",
              f"{where}: the customer still gets in ({page.eval(status)!r})")
        page.type([wait] * 2)
        check(page.eval(SHOP_QUEUE)["used"] == "0 of 8 used" and page.eval(blocks)["blocked"] == ["192.0.2.9"], f"{where}: the block stays when the queue has emptied")
        page.type([flood, wait])
        summary(level.bonus.no, f"{where}-6-summary-blocked.png")

        # A different source for every packet.
        page.click("reset-btn", 1.0)
        check(page.eval(blocks)["none"], f"{where}: Reset clears the blocklist")
        page.send(flood)
        check(page.wait_for("!!document.querySelector('#layer-packets .packet-label')", 5) and page.eval(SHOP_SMALLEST) >= 10.65 and page.eval(SHOP_CROWDED) == [],
              f"{where}: the label of the moving flood is large enough and covers nothing")
        page.shot(os.path.join(out, f"{where}-7-moving.png"), ".map-panel")
        page.settle()
        r, q = page.eval(SHOP_PACKETS), page.eval(SHOP_QUEUE)
        check([x[1:4] for x in r] == [["12 sources", "203.0.113.7", "TCP SYN port 80 x12 seq 1000"]], f"{where}: the packet panel shows 12 sources, x12 ({r})")
        check(q["used"] == "8 of 8 used" and len(set(q["slots"])) == 8 and page.eval(blocks)["blocked"] == [], f"{where}: eight addresses fill the queue, none is blocked ({q['slots']})")
        look("random sources")
        page.shot(os.path.join(out, f"{where}-7-random.png"))
        moving(wait, "dropped", False, f"{where}-8-dropped.png")
        summary(level.bonus.yes, f"{where}-9-summary-random.png")
        look("won")

        # The customer's own address.
        page.click("reset-btn", 1.0)
        page.type(CUSTOMER_SOLUTION[:1])
        check(page.eval(blocks)["blocked"] == ["203.0.113.30"], f"{where}: claiming the customer's address gets the customer blocked ({page.eval(blocks)})")
        moving(wait, "blocked", True, f"{where}-10-customer-blocked.png")
        summary(level.bonus.yes, f"{where}-11-summary-customer.png")
        look("customer blocked")

        # More blocked addresses than there is room for, the longest there are.
        page.click("reset-btn", 1.0)
        for n in range(5):
            page.type([f"{own.replace('12', '5')} --from 198.18.100.10{n}", *[wait] * 3])
        r = page.eval(blocks)
        check(r["blocked"] == ["198.18.100.104", "198.18.100.103", "198.18.100.102"] and "and 2 more" in page.eval("document.querySelector('.queue-blocks').textContent"),
              f"{where}: of five blocked addresses it shows the last three ({r['blocked']})")
        check(page.eval("document.querySelector('.map-panel').getBoundingClientRect().height") == height, f"{where}: on the same line")
        look("many blocked")
        page.shot(os.path.join(out, f"{where}-12-many-blocked.png"))
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- tcp3: TCP Level 3, SYN cookies, the links and the ping that gets past them ------

def run_tcp3(page, out):
    """TCP Level 3: the old flood stops at your own link, then one ping wins, at both sizes."""
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    level = TCP_LEVEL_3
    ping, wait = level.solution
    flood = OLD_FLOOD[0]
    status = "document.getElementById('status-line').textContent"
    coach = "document.getElementById('coach').textContent"
    terminal = "document.getElementById('term-out').textContent"
    rows = "[...document.querySelectorAll('#summary-rows > div')].map(d => [d.querySelector('dt').textContent, d.querySelector('dd').textContent])"
    fits = "(() => { const r = document.getElementById('%s').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()"
    links = """[...document.querySelectorAll('#link-panel li')].map(e => [e.querySelector('h3').textContent, e.querySelectorAll('.is-used').length,
      e.querySelectorAll('.link-cells span').length, e.querySelector('p').textContent, e.classList.contains('is-full')])"""
    empty = [["server's link", 0, 6, "0 of 6 packets this tick", False], ["Your link", 0, 3, "0 of 3 packets this tick", False]]
    height = "document.querySelector('.map-panel').getBoundingClientRect().height"

    def look(what):
        size, bad = page.eval(SHOP_SMALLEST), page.eval(SHOP_CROWDED)
        check(size >= 10.7 - 0.05, f"{where}, {what}: no map text is under 10.7 px ({size:.2f})")
        check(bad == [], f"{where}, {what}: nothing overlaps or is cut off ({bad})")

    def full_link(shot):
        """While the packets move: the mark of a full link, which is not that of a full queue or a block."""
        seen = page.wait_for("!!document.querySelector('#layer-packets .mark-lost')", 8)
        r = page.eval("[document.querySelector('#layer-packets .mark-lost')?.textContent, !!document.querySelector('#layer-packets .full-cells'), !!document.querySelector('#layer-packets .blocked-cross')]")
        size, bad = page.eval(SHOP_SMALLEST), page.eval(SHOP_CROWDED)
        page.shot(os.path.join(out, shot), ".map-panel")
        check(seen and r == ["link full", True, False], f"{where}: the map says 'link full', with filled cells on the cable and no cross ({r})")
        check(size >= 10.7 - 0.05 and bad == [], f"{where}: large enough, and it covers nothing ({size:.2f}, {bad})")
        page.settle()

    for w, h in ((1920, 1080), (1280, 720)):
        where = f"{w}x{h}"
        page.open("dark", w, h, briefing=False, intro=True, at="#/tcp/3")
        check(page.eval("document.getElementById('briefing-card').open") and page.eval("document.getElementById('briefing-card-text').textContent.trim()") == level.briefing,
              f"{where}: the level opens on its briefing card, with the level's text")
        check(page.eval(fits % "briefing-card"), f"{where}: which fits")
        page.shot(os.path.join(out, f"{where}-1-briefing.png"))
        page.click("briefing-card-go", 0.5)
        check(page.eval("document.getElementById('intro-dialog').open") and page.eval("document.getElementById('intro-text').textContent") == level.intro.text,
              f"{where}: then the scenario card")
        page.shot(os.path.join(out, f"{where}-2-scenario.png"))

        page.open("dark", w, h, briefing=False, at="#/tcp/3")
        r = page.eval("['defence-name', 'defence-label', 'defence-line'].map(i => document.getElementById(i).textContent)")
        check(r == [level.defence.name, "prevent", level.defence.line], f"{where}: the defence panel names it, with its label ({r})")
        check(page.eval("document.getElementById('queue-server').textContent") == "The server keeps no half-open connections" and page.eval("!document.querySelector('.queue-slots')"),
              f"{where}: the queue panel says that nothing is kept, and has no slots")
        check(page.eval(links) == empty, f"{where}: both links are empty, as cells and in words ({page.eval(links)})")
        r = page.eval("[...document.querySelectorAll('#node-amplifier text')].map(e => e.textContent)")
        check(r == ["Amplifier", "198.51.100.0/24", "8 hosts"], f"{where}: the amplifier has its range and how many hosts it is ({r})")
        r = page.rect("#node-amplifier .node-plate")
        page.mouse(r["x"] + r["width"] / 2, r["y"] + r["height"] / 2)
        r = page.eval("document.getElementById('map-tip').innerText")
        check("198.51.100.255" in r and "198.51.100.0/24" in r and "8" in r, f"{where}: and its broadcast address in the tooltip ({r!r})")
        page.shot(os.path.join(out, f"{where}-3-tooltip.png"))
        page.mouse(2, 2)
        r = page.eval("[...document.querySelectorAll('.command code')].map(e => e.textContent)")
        check(len(r) == 6 and "send-ping --to <ip> [--from <ip>|random] [--count <n>]" in r, f"{where}: the six commands, send-ping among them ({r})")
        check(page.eval(status) == f"Status: {level.defence.status}", f"{where}: the status line is the defence's ({page.eval(status)!r})")
        look("start")
        tall = page.eval(height)
        page.shot(os.path.join(out, f"{where}-4-start.png"))

        # What won Level 2.
        page.type([flood])
        check(page.eval(links) == [["server's link", 3, 6, "3 of 6 packets this tick", False], ["Your link", 3, 3, "3 of 3 packets this tick", True]],
              f"{where}: of the old flood three packets fit your link ({page.eval(links)})")
        check("your link carries 3 packets a tick" in page.eval(terminal) and "answered 3 and kept nothing" in page.eval(terminal), f"{where}: the terminal says why")
        check("3 of 12 SYNs left your machine" in page.eval(coach) and "without keeping a record" in page.eval(coach), f"{where}: and so does the card ({page.eval(coach)!r})")
        r = page.eval(SHOP_PACKETS)
        check([x[1:4] for x in r] == [["3 sources", "203.0.113.7", "TCP SYN port 80 x3 seq 1000"]], f"{where}: one row in the packet panel ({r})")
        check(page.eval(height) == tall, f"{where}: the map keeps its size")
        look("old flood")
        page.shot(os.path.join(out, f"{where}-5-old-flood.png"))
        page.type([wait])
        check(page.eval(status) == "Status: The customer is connected to the server" and page.eval("document.getElementById('goal-now').textContent") != "Goal reached",
              f"{where}: the customer still gets in ({page.eval(status)!r})")
        check(page.eval(links) == empty, f"{where}: and the links are empty again")

        # Pings that do not help.
        page.type([ping.split(" --from")[0]])
        r = page.eval(SHOP_PACKETS)[-2:]
        check([x[1:] for x in r] == [["192.0.2.9", "198.51.100.255", "ICMP", "echo request"], ["8 sources", "192.0.2.9", "ICMP", "echo reply x8"]],
              f"{where}: without --from the replies come to you, as one row ({r})")
        check("to you, not to the server" in page.eval(coach), f"{where}: and the card says so ({page.eval(coach)!r})")
        look("own ping")
        page.shot(os.path.join(out, f"{where}-6-own-ping.png"))
        page.type([wait, ping.replace("198.51.100.255", "198.51.100.1")])
        check(page.eval(links)[0][1:4] == [1, 6, "1 of 6 packets this tick"], f"{where}: a ping to one host gets the server one reply ({page.eval(links)})")
        page.type([wait])
        check(page.eval("!document.getElementById('summary-card').open"), f"{where}: neither wins")

        # The one that does.
        before = len(page.eval(SHOP_PACKETS))
        page.send(ping)
        seen = page.wait_for("[...document.querySelectorAll('#layer-packets .packet-label')].some(e => e.textContent === 'echo reply x8')", 8)
        check(seen and page.eval(SHOP_SMALLEST) >= 10.65 and page.eval(SHOP_CROWDED) == [], f"{where}: the eight replies move as one packet, 'echo reply x8', and cover nothing")
        page.shot(os.path.join(out, f"{where}-7-replies.png"), ".map-panel")
        full_link(f"{where}-8-link-full.png")
        check(page.eval(links) == [["server's link", 6, 6, "6 of 6 packets this tick, 2 lost", True], ["Your link", 1, 3, "1 of 3 packets this tick", False]],
              f"{where}: one packet from you fills the server's link ({page.eval(links)})")
        r = page.eval(SHOP_PACKETS)
        check(len(r) == before + 1 and r[-1][1:] == ["203.0.113.7", "198.51.100.255", "ICMP", "echo request"], f"{where}: you see your request and not the replies ({r[-1]})")
        look("link full")
        page.shot(os.path.join(out, f"{where}-9-ping.png"))
        page.send(wait)
        full_link(f"{where}-10-customer-lost.png")
        check(page.wait_for("document.getElementById('summary-card').open", 6), f"{where}: the level is won")
        s = level.summary
        check(page.eval(rows) == [["Attack", s.attack], ["Defence", s.defence], ["Weakness type", s.weakness], ["Cost", s.cost], ["In practice", s.practice], ["Also in practice", s.also]],
              f"{where}: the summary has the level's texts, with two rows about practice")
        check(page.eval(fits % "summary-card"), f"{where}: it fits")
        page.shot(os.path.join(out, f"{where}-11-summary.png"))
        page.click("summary-close", 0.3)
        check(page.eval(status) == "Status: Goal reached: the server refused the customer", f"{where}: the status line says how it was won ({page.eval(status)!r})")
        look("won")
        page.type([wait])
        check(page.eval("document.getElementById('goal-now').textContent") == "Goal reached", f"{where}: it stays won when the customer gets in again")
        page.click("reset-btn", 1.0)
        check(page.eval(links) == empty, f"{where}: Reset empties the links")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- study: the levels the study profile offers ------------------------------------

def serve(profile, **settings):
    """A server of our own on a free port, with this profile and any other settings of the
    environment; returns (process, address)."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([sys.executable, "-m", "playground.server", "--port", str(port)],
                            env={**os.environ, "PLAYGROUND_PROFILE": profile, **settings},
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}/"
    for _ in range(75):
        try:
            urllib.request.urlopen(url + "api/levels", timeout=1).close()
            return proc, url
        except OSError:
            time.sleep(0.2)
    proc.kill()
    sys.exit("The server did not start")


def run_study(page, out):
    """The study's participants see its levels and are never led to another one."""
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    study = sorted(n for n in LEVELS if f"arp-{n}" in STUDY_LEVELS)
    others = sorted(set(LEVELS) - set(study))
    server, url = serve(STUDY)
    try:
        page = Page(page.dt, url)
        for w, h in ((1920, 1080), (1280, 720)):
            page.open("dark", w, h, at="#/arp")
            cards = page.eval("[...document.querySelectorAll('.level-card')].map(e => e.id)")
            check(cards == [f"level-arp-{n}" for n in study], f"{w}x{h}: a card for each study level and no other ({cards})")
            page.shot(os.path.join(out, f"{w}x{h}-levels.png"))
            page.open("dark", w, h, at="#/modules")
            check(page.eval("!document.getElementById('module-tcp')"), f"{w}x{h}: no TCP tile")
            page.open("dark", w, h, at="#/")
            choices = page.eval("[...document.querySelectorAll('.menu-actions > *')].map(e => e.id)")
            check(choices == ["menu-play", "menu-settings"], f"{w}x{h}: no Instructor Mode on the menu ({choices})")
        for n, to in zip(study, [*(f"#/arp/{m}" for m in study[1:]), "#/arp"]):
            page.open("dark", 1280, 720, briefing=False, at=f"#/arp/{n}")
            page.type(LEVELS[n].solution)
            check(page.wait_for("document.getElementById('summary-card').open", 6), f"level {n}: the solution wins")
            page.click("summary-continue", 1.5)
            check(page.eval("location.hash") == to, f"level {n}: Continue goes to {to} ({page.eval('location.hash')})")
        for n in others:
            page.open("dark", 1280, 720, at=f"#/arp/{n}")
            time.sleep(0.5)
            check(page.eval("location.hash") == "#/arp", f"#/arp/{n} leads back to the level list ({page.eval('location.hash')})")
        for addr in ("#/instructor", "#/instructor/arp/1"):
            page.open("dark", 1280, 720, at=addr)
            time.sleep(0.5)
            check(page.eval("location.hash") == "#/", f"{addr} leads to the menu ({page.eval('location.hash')})")
        for addr in ("#/tcp", "#/tcp/1", "#/tcp/2", "#/tcp/3"):
            page.open("dark", 1280, 720, at=addr)
            time.sleep(0.5)
            check(page.eval("location.hash") == "#/modules" and "TCP" not in page.eval("document.body.innerText"),
                  f"{addr} leads to the modules, with nothing about TCP ({page.eval('location.hash')})")
    finally:
        server.terminate()
        server.wait(timeout=10)
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- start: the participant code ---------------------------------------------------

STUDENT_NUMBER = "That looks like a student number. Please use the code you were given."


def run_start(page, out):
    """The start screen. No valid code is ever sent, so the checks leave the log alone."""
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    shown = "!!document.getElementById('screen-start')"
    error = "document.getElementById('start-error').textContent"
    for w, h in ((1280, 720), (1920, 1080)):
        page.open("dark", w, h, briefing=False, at="#/arp", start=True)
        check(page.eval(shown) and page.eval("document.title.startsWith('Start')"), f"{w}x{h}: a new tab asks for the code first")
        check(page.eval("document.activeElement.id") == "participant-code", "focus is in the code field")
        check(page.eval("[...document.querySelectorAll('#screen-start *')].every(e => { const r = e.getBoundingClientRect();"
                        " return r.right <= innerWidth && r.bottom <= innerHeight; })"), "everything fits")
        page.shot(os.path.join(out, f"dark-{w}x{h}-start.png"))
        page.text("ab1")
        check(page.eval("document.getElementById('participant-code').value") == "AB1", "letters are made capitals")
        page.key("Enter")
        check(page.eval(shown) and "4 to 10" in page.eval(error), "a code that is too short is refused, and says why")
        page.text("-!")
        check(page.eval(error) == "", "typing clears the message")
        page.key("Enter")
        check(page.eval(shown) and "4 to 10" in page.eval(error), "other characters are refused")
        page.shot(os.path.join(out, f"dark-{w}x{h}-refused.png"))
        sent = "window.__sent.map(([url, o]) => [url, o.body])"
        page.eval("window.__sent = []; window.fetch = (url, o) => { window.__sent.push([url, o]); return new Promise(() => {}); }; 0")
        for typed in ("S1234567", "s1234567"):
            page.eval("document.getElementById('participant-code').select()")
            page.text(typed)
            page.key("Enter")
            check(page.eval(shown) and page.eval(error) == STUDENT_NUMBER, f"{typed} is refused as a student number, and says so")
            r = page.eval(f"[{sent}, location.href.toUpperCase().includes('S1234567'), JSON.stringify([{{...sessionStorage}}, {{...localStorage}}]).includes('1234567'), document.activeElement.id]")
            check(r == [[], False, False, "participant-code"], f"it is not sent, kept or put in the address, and focus is in the field ({r})")
        check(page.eval("(e => e.scrollWidth <= e.clientWidth && [...document.querySelectorAll('#screen-start *')].every(x => { const r = x.getBoundingClientRect();"
                        " return r.right <= innerWidth && r.bottom <= innerHeight; }))(document.getElementById('start-error'))"), "the message fits")
        page.shot(os.path.join(out, f"dark-{w}x{h}-student-number.png"))
        page.text("8")
        check(page.eval(error) == "", "one more digit clears the message")
        page.key("Enter")  # caught above, so it does not reach the server
        r = page.eval(sent)
        check(page.eval(error) == "" and [json.loads(b) for _, b in r] == [{"participant": "S12345678"}], f"an S and eight digits is a code like any other ({r})")
        page.eval("sessionStorage.setItem('participant', 'S1234567')")
        page.reload()
        check(page.eval(shown), "a tab that has kept a student number is asked again")
        page.eval("sessionStorage.removeItem('participant')")
        page.reload()
        page.click("start-practice", 0.8)
        r = page.eval("({levels: !!document.getElementById('screen-levels'), focus: document.activeElement.id,"
                      " kept: sessionStorage.getItem('participant')})")
        check(r == {"levels": True, "focus": "page-title", "kept": ""}, f"practice goes on to the address that was opened ({r})")
        page.reload()
        check(not page.eval(shown), "it is asked once per tab")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- menu: the main menu ------------------------------------------------------

def run_menu(page, out):
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    for theme in THEMES:
        print(theme)
        for w, h in ((1280, 720), (1920, 1080)):
            page.open(theme, w, h, at="#/")
            time.sleep(0.5)
            page.shot(os.path.join(out, f"{theme}-{w}x{h}-menu.png"))
            r = page.eval("""(() => {
              const b = (id) => document.getElementById(id);
              const de = document.documentElement;
              const box = (e) => e.getBoundingClientRect();
              const items = ['menu-play', 'menu-settings'].map(b);
              return {
                lines: document.body.innerText.split('\\n').map(l => l.trim().toLowerCase()).filter(Boolean),
                doc: document.title,
                svgs: document.querySelectorAll('main svg, main img').length,
                play: b('menu-play').getAttribute('href'), settings: b('menu-settings').getAttribute('href'),
                choices: [...document.querySelectorAll('.menu-actions > *')].map(e => e.id),
                home: !!b('home-link'), back: !!b('back-link'),
                centred: Math.abs(box(items[0]).left + box(items[1]).right - innerWidth) < 4
                  && Math.abs(box(b('page-title')).left + box(b('page-title')).width / 2 - innerWidth / 2) < 2,
                row: items.every((e, i) => i === 0 || (box(e).left > box(items[i - 1]).right
                  && Math.abs(box(e).top - box(items[0]).top) < 1)),
                logo: !!document.querySelector('#page-title .logo[aria-hidden="true"]')
                  && document.fonts.check('16px Daydream') && document.fonts.check('16px VCR OSD Mono'),
                fits: de.scrollWidth <= innerWidth && de.scrollHeight <= innerHeight,
              }; })()""")
            where = f"{w}x{h}"
            check(same_text(r["lines"], ["Main menu", "Network Security Playground", "Play", "Settings"]),
                  f"{where}: only the window title, the heading (behind the logo) and the two choices ({r['lines']})")
            check(r["svgs"] == 0, f"{where}: no pictures on the menu")
            check(r["doc"] == "Network Security Playground", f"{where}: page title")
            check(r["centred"] and r["row"] and r["logo"], f"{where}: the logo, and the choices centred below it in a row")
            check(r["play"] == "#/modules" and r["settings"] == "#/settings", f"{where}: Play and Settings lead on")
            check(r["choices"] == ["menu-play", "menu-settings"], f"{where}: no Instructor Mode, which this server does not offer")
            check(not r["home"] and not r["back"], f"{where}: no Home icon or Back on the menu")
            check(r["fits"], f"{where}: the menu fits the window, no scrolling")

        # Keyboard: Tab goes Play, Settings, each with a visible ring.
        page.open(theme, 1280, 720, at="#/")
        page.eval("document.body.focus(); document.activeElement.blur(); 1")
        order, rings = [], []
        for _ in range(2):
            page.key("Tab", wait_s=0.15)
            r = page.eval("(() => { const a = document.activeElement; const s = getComputedStyle(a); "
                          "return {id: a.id, ring: s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2}; })()")
            order.append(r["id"])
            rings.append(r["ring"])
        check(order == ["menu-play", "menu-settings"], f"Tab order ({order})")
        check(all(rings), f"each has a visible focus ring ({rings})")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


# ----- instructor: a lecturer's own game -----------------------------------------------

# Every request the page makes and every answer it gets, from the start of each page load.
WATCH = """window.__sent = []; { const f = window.fetch; window.fetch = async (url, o = {}) => {
      const r = await f(url, o); window.__sent.push([String(url), Object.keys(o.headers || {}), await r.clone().text()]); return r; }; }"""
# What the browser keeps, apart from this tab's token.
KEPT = """JSON.stringify([Object.entries(sessionStorage).filter(([k]) => k !== 'session.token').sort(), Object.entries(localStorage).sort()])"""
# What a student has in this tab: a code, a won level, the module played last, a card that was read.
STUDENT = {"participant": "TEST01", "progress.v1": '["arp-1"]', "module.last": "tcp", "intro.seen": '["arp-1"]'}
# The traffic a lecturer must never see either, when the encryption is off.
SECRETS = [text for n in (5, 6) for a in LEVELS[n].scheduled if a.secret for t in (a.payload, a.reply) for text in (t, scramble(t))]
SECRET_LEAKS = "%s.filter(t => document.documentElement.outerHTML.includes(t))" % json.dumps(SECRETS)
# Where the map and its hosts are, to see whether any of it moves.
MAP_AT = """JSON.stringify([document.querySelector('.map-panel'), document.getElementById('command-panel'), ...document.querySelectorAll('.node-plate')]
      .map(e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(v => Math.round(v * 2) / 2); }))"""
# Panels that cover each other, stick out of the column or leave the window. Panels joined to
# the one above share its border.
PILED = """(() => { const bad = [], rem = parseFloat(getComputedStyle(document.documentElement).fontSize), at = (e) => e.getBoundingClientRect();
      const left = [...document.querySelectorAll('.stage-left > section')], stage = at(document.querySelector('.stage'));
      left.forEach((e, i) => { if (!i) return; const over = at(left[i - 1]).bottom - at(e).top;
        const joined = i > 1 && e.id !== 'command-panel'; if (over > (joined ? 0.03 * rem + 1 : 0.5)) bad.push(`${e.id} covers ${over}px above it`); });
      if (at(left[left.length - 1]).bottom > stage.bottom + 0.5) bad.push('the panels stick out of the column');
      if (at(document.querySelector('.terminal-box')).height < 1.5 * rem) bad.push('the terminal is squashed');
      const p = document.getElementById('instructor-panel'); if (p) { const r = at(p);
        if (r.right > innerWidth || r.bottom > innerHeight) bad.push(`the panel leaves the window: ${[r.right, r.bottom, innerWidth, innerHeight]}`);
        for (const q of ['.map-panel', '.terminal-box', '.controls', '.stage-left']) { const o = at(document.querySelector(q));
          if (r.left < o.right - 0.5 && o.left < r.right - 0.5 && r.top < o.bottom - 0.5 && o.top < r.bottom - 0.5) bad.push('the panel covers ' + q); }
        const page = document.getElementById('instructor-page'); if (page.scrollWidth > page.clientWidth) bad.push('the panel scrolls sideways');
        for (const b of p.querySelectorAll('button')) if (b.scrollWidth > b.clientWidth + 1) bad.push('cut off: ' + b.textContent); }
      return bad; })()"""


def run_instructor(page, out):
    """What a lecturer has, and that a student never sees it nor is changed by it."""
    failures = []

    def check(cond, what):
        print(("  ok   " if cond else "  FAIL ") + what)
        if not cond:
            failures.append(what)

    def text(selector):
        return page.eval(f"[...document.querySelectorAll({json.dumps(selector)})].map(e => e.textContent.replace(/\\s+/g, ' ').trim())")

    def idle(wait_s=0.15):
        time.sleep(wait_s)
        page.wait_for("window.__pending === 0", 10)
        time.sleep(0.1)

    def press(element_id):
        page.eval(f"document.getElementById('{element_id}').click(); 1")
        idle()

    def heard():
        """Keep what this page load sent and was answered."""
        sent.extend(page.eval("window.__sent.splice(0)") or [])

    def enter(at):
        """Open an address as a tab in which a student has played, with a participant code."""
        heard()
        page.eval(f"history.replaceState(null, '', '{at}'); 1")
        page.reload(0.8)

    def as_student():
        page.open("dark", w, h, at="#/")
        page.eval("Object.entries(%s).forEach(([k, v]) => sessionStorage.setItem(k, v)); window.__sent = []; 1" % json.dumps(STUDENT))

    def live():
        """The lecturer's live game as the server has it."""
        return page.eval(f"fetch('/api/instructor/state', {SESSION}).then(r => r.json()).then(r => JSON.stringify([r.snapshot, r.edits, r.game]))")

    def look(where):
        bad = page.eval(PILED) + page.eval(SHOP_CROWDED)
        check(bad == [], f"{where}: nothing overlaps or is cut off {bad if bad else ''}")
        px = page.eval(SHOP_SMALLEST)
        check(px >= 10.7, f"{where}: the map's smallest text is {px:.2f}px")

    every = [(m, n, level) for m, levels in (("arp", LEVELS), ("tcp", {1: TCP_LEVEL, 2: TCP_LEVEL_2, 3: TCP_LEVEL_3}))
             for n, level in levels.items()]
    sent, data = [], tempfile.mkdtemp(prefix="capture-data-")
    page.dt.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    off, off_url = serve("full", PLAYGROUND_INSTRUCTOR="", PLAYGROUND_DATA=data)
    on, on_url = serve("full", PLAYGROUND_INSTRUCTOR="1", PLAYGROUND_DATA=data)
    try:
        page = Page(page.dt, off_url)
        page.dt.call("Page.addScriptToEvaluateOnNewDocument", source=WATCH)
        for w, h in ((1280, 720), (1920, 1080)):
            size = f"{w}x{h}"
            print(size)

            # Off: nothing of it is there.
            page.url = off_url
            as_student()
            check(page.eval("!document.getElementById('menu-instructor')"), "off: no button on the menu")
            for at in ("#/instructor", "#/instructor/arp/1"):
                enter(at)
                r = page.eval("({hash: location.hash, asked: window.__sent.filter(s => s[0].includes('/api/instructor')).length, menu: !!document.getElementById('menu-play')})")
                check(r == {"hash": "#/", "asked": 0, "menu": True}, f"off: {at} leads to the menu, without asking the server ({r})")

            # On: the button, and every built level.
            page.url = on_url
            sent.clear()
            page.open("dark", w, h, at="#/")
            check(page.eval("document.getElementById('menu-instructor')?.getAttribute('href')") == "#/instructor"
                  and [t.lower() for t in text(".menu-actions > *")] == ["play", "instructor mode", "settings"], "on: the button is on the menu, between Play and Settings")
            page.shot(os.path.join(out, f"{size}-menu.png"))
            page.open("dark", w, h, at="#/instructor", start=True)
            check(page.eval("!document.getElementById('screen-start') && !!document.getElementById('screen-instructor')"),
                  "a new tab goes straight to the level selection, without the start screen")
            as_student()
            before = page.eval(KEPT)
            enter("#/instructor")
            cards = page.eval("[...document.querySelectorAll('.level-card')].map(e => [e.id, e.querySelector('.level-badge').textContent, e.querySelector('a').getAttribute('href')])")
            check(cards == [[f"level-{m}-{n}", "Course", f"#/instructor/{m}/{n}"] for m, n, _ in every]
                  and page.eval("[...document.querySelectorAll('.tier-title')].map(e => e.textContent)") == ["ARP", "TCP"],
                  f"a card for each of the {len(every)} built levels, by module, with its tier and its address")
            check(page.eval("!document.querySelector('.level-done, .is-done')"), "no ticks, though the student has won a level")
            bad = page.eval("""(() => { const bad = [], body = document.querySelector('.screen').getBoundingClientRect(), box = (e) => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect(); };
              document.querySelectorAll('.level-card').forEach(c => { const r = c.getBoundingClientRect(), p = c.querySelector('.play-button').getBoundingClientRect(); if (r.bottom > body.bottom) bad.push('off the screen: ' + c.id);
                c.querySelectorAll('.level-name, .level-blurb, .level-badge').forEach(t => { const b = box(t); if (b.left < r.left || b.right > r.right || b.bottom > r.bottom || b.top < r.top || (b.right > p.left && b.top + 2 < p.bottom && b.bottom > p.top)) bad.push(t.textContent); }); }); return bad; })()""")
            check(bad == [], f"every card is on the screen with its text inside it, clear of the button {bad if bad else ''}")
            check(text("#instructor-banner") == ["Instructor Mode. Nothing here is logged."], "the line that nothing is logged")
            page.shot(os.path.join(out, f"{size}-levels.png"))

            for m, n, level in every:
                name = f"{m.upper()} {n}"
                enter(f"#/instructor/{m}/{n}")
                r = page.eval("({banner: document.querySelector('.topbar #instructor-banner')?.textContent, back: document.getElementById('instructor-levels').getAttribute('href'),"
                              " panel: !!document.getElementById('instructor-panel'), cards: !!document.querySelector('dialog[open], .tour'), hint: !!document.querySelector('#hint-btn, #example-btn, #help-btn'),"
                              " badge: !!document.getElementById('edited-badge')})")
                check(r == {"banner": "Instructor Mode. Nothing here is logged.", "back": "#/instructor", "panel": True, "cards": False, "hint": False, "badge": False},
                      f"{name}: the line, the way back and the panel; no cards, tour or hints, and not edited ({r})")
                plain = lambda s: " ".join(s.replace("`", "").split())
                check(text(".guide-hints li") == [plain(x) for s in level.goal_steps for x in s.hints]
                      and page.eval("[...document.querySelectorAll('#instructor-solution code')].map(e => e.textContent)") == list(level.solution)
                      and text("#instructor-goal") == [level.goal_text] and text("#instructor-solution .is-next code") == [level.solution[0]],
                      f"{name}: the guide has the goal, every hint and the whole solution, from its first line")
                look(name)
                page.shot(os.path.join(out, f"{size}-{m}{n}-guide.png"))
                press("tab-network")
                switches = page.eval("[...document.querySelectorAll('.switch[id^=switch-]:not(#switch-reveal)')].map(e => [e.querySelector('.switch-name').textContent, e.querySelector('.chip')?.textContent, e.getAttribute('aria-checked')])")
                check(switches == [[d.name, d.label, "true"] for d in level.defences], f"{name}: a switch for each defence, with what kind it is, on ({switches})")
                if not level.defences:
                    continue

                # Each defence off, the others on, then all off, and back.
                at, status = page.eval(MAP_AT), text("#status-line")
                count = len(level.defences)
                seen = {}
                order = [1, 2, 1, 2] if count == 2 else [1, 1, 1]
                state = [True] * count
                for i in order:
                    press(f"switch-{i}")
                    state[i - 1] = not state[i - 1]
                    names = [d.name for d, x in zip(level.defences, state) if x]
                    what = f"{name}, " + (" and ".join(names) + " on" if names else "no defence")
                    shown = page.eval("[...document.querySelectorAll('#defence-panel h3')].map(e => e.textContent)")
                    seen[tuple(state)] = (shown, text("#status-line"))
                    check(shown == names, f"{what}: the defence panel follows ({shown})")
                    now = page.eval(MAP_AT)
                    check(now == at, f"{what}: the map, its hosts and the commands stay where they are" + ("" if now == at else f": {at} -> {now}"))
                    look(what)
                    edits = text("#instructor-edits li")
                    check(bool(edits) == (not all(state)) and page.eval("!!document.getElementById('edited-badge')") == bool(edits)
                          and text("#instructor-notice") == (["Edited: the goal was written for the original level."] if edits else []),
                          f"{what}: the badge, the notice and the edits {edits}")
                    page.shot(os.path.join(out, f"{size}-{m}{n}-{''.join('x' if x else 'o' for x in state)}.png"))
                changed = {s for s, (_, line) in seen.items() if line != status}
                check(tuple([False] * count) in changed and (not seen.get(tuple([True] * count)) or tuple([True] * count) not in changed),
                      f"{name}: the status line follows: {status} and {seen.get(tuple([False] * count), ('', ''))[1]}")

                # Play it to its end without the defences: what is shown is never the real text.
                while any(state):
                    i = state.index(True) + 1
                    press(f"switch-{i}")
                    state[i - 1] = False
                press("tab-replay")
                check(len(text("#replay-warning")) == 1, f"{name}: edited, so it says before the replay that the solution may not work {text('#replay-warning')}")
                for _ in level.solution:
                    press("replay-next")
                    page.settle()
                look(f"{name}, the solution run without the defences")
                heard()
                leaks = page.eval(SECRET_LEAKS) + [t for t in SECRETS for s in sent if t in s[2]]
                check(leaks == [], f"{name}: no secret text on the page or in an answer {leaks if leaks else ''}")
                if (m, n) == ("arp", 5):
                    check(any("stand-in" in t for t in text("#packets .packet-payload") + page.eval("[...document.querySelectorAll('#packets td')].map(e => e.textContent)")), f"{name}: the packets have the stand-in text")
                if page.eval("document.getElementById('summary-card').open"):
                    page.click("summary-close", 0.2)

            # ARP 2: the replay, on a copy and live.
            level = LEVELS[2]
            enter("#/instructor/arp/2")
            press("tab-replay")
            check(text("#replay-warning") == [], "not edited: no warning before the replay")
            was = live()
            press("replay-start")
            page.wait_for("!!document.getElementById('walk-pos')", 5)
            total = len(level.solution)
            check(text("#walk-pos") == [f"Ready: {total} steps"] and page.eval("document.getElementById('term-input').disabled"), "the replay waits at its start; the terminal is off")
            for k in range(1, total + 1):
                press("walk-next")
                page.wait_for(f"document.getElementById('walk-pos').textContent === 'Step {k} of {total}' && !document.getElementById('walk-back').disabled", 15)
                if k == 4:
                    at_4 = [text("#walk-title"), text("#status-line")]
                    check(at_4[0] == [level.solution[3]] and bool(text("#replay-text")[0]), f"step 4: its line, and what it did ({text('#replay-text')})")
                    look("the replay at step 4")
                    page.shot(os.path.join(out, f"{size}-replay.png"))
            check(text("#replay-text") == ["The solution reached the goal."] and page.eval("!document.getElementById('walk-try')"), "the last step says how it ended")
            for _ in range(total - 4):
                press("walk-back")
            check([text("#walk-title"), text("#status-line")] == at_4, "Back goes back to step 4 as it was")
            press("walk-exit")
            page.settle()
            check(live() == was and page.eval("!document.querySelector('#term-out .term-replay')"), "the live game is as it was, and no line of the replay is left")
            press("replay-next")
            page.settle(1)
            check(text("#term-out .term-echo") == [f"attacker#{level.solution[0]}"] and live() != was and text("#instructor-solution .is-next code") == [level.solution[1]],
                  "Run next step live runs the first line in the live game, and the second is next")
            for _ in level.solution[1:]:
                press("replay-next")
                page.settle()
            page.close_summary()
            check(text("#replay-end") == ["The solution reached the goal."] and page.eval("document.getElementById('replay-next').disabled")
                  and text("#goal-now") == ["Goal reached"], "run to its end, it wins the live game")

            # Undo keeps what was edited; Reset does not.
            enter("#/instructor/arp/3")
            press("tab-network")
            press("switch-1")
            page.type([LEVELS[1].solution[3]])
            attacked = live()
            press("instructor-undo")
            check(live() != attacked and text("#term-out .term-echo") == [] and page.eval("document.getElementById('switch-1').getAttribute('aria-checked')") == "false"
                  and len(text("#instructor-edits li")) == 1 and page.eval("!!document.getElementById('edited-badge') && !document.getElementById('defence-panel')"),
                  "Undo my attack starts again with the defence still off")
            press("instructor-reset")
            check(page.eval("document.getElementById('switch-1').getAttribute('aria-checked')") == "true" and page.eval("!document.getElementById('edited-badge') && !!document.getElementById('defence-panel')"),
                  "Reset brings the level back as it was")

            # Addresses nobody has found yet.
            check(page.eval(GATEWAY_HIDDEN), "the gateway's addresses are nowhere in the page")
            press("switch-reveal")
            check(not page.eval(GATEWAY_HIDDEN) and text("#node-gateway .node-addr")[0].startswith("10.0.0.1"), "Reveal addresses shows them")
            look("ARP 3 with every address")
            page.type(["help"])
            check(text("#node-gateway .node-addr")[0].startswith("10.0.0.1"), "they are still there after a command")
            press("switch-1")
            press("instructor-undo")
            check(text("#node-gateway .node-addr")[0].startswith("10.0.0.1"), "and after a switch and an undo")
            press("switch-reveal")
            check(page.eval(GATEWAY_HIDDEN), "off again, they are gone")

            # A flood first spoils TCP 3's solution: a fresh start is offered.
            enter("#/instructor/tcp/3")
            press("tab-replay")
            page.type([OLD_FLOOD[0]])
            press("replay-next")
            echoes = text("#term-out .term-echo")
            check("Undo the attack first" in text("#replay-offer p")[0] and len(echoes) == 1, "after a flood, the next step is not run: a fresh start is offered")
            look("the offer")
            page.shot(os.path.join(out, f"{size}-offer.png"))
            press("offer-undo")
            check(text("#replay-offer") == [] and text("#term-out .term-echo") == [], "its button starts again")
            press("replay-next")
            page.settle(1)
            check(len(text("#term-out .term-echo")) == 1, "and then the step runs")

            # The panel closes and opens, and what it covers is there without it.
            hidden = "['packet-panel', 'log'].map(i => getComputedStyle(document.getElementById(i)).visibility).join()"
            covered = page.eval(hidden)
            press("instructor-btn")
            check(covered == "hidden,hidden" and page.eval(hidden) == "visible,visible" and page.eval("!document.getElementById('instructor-panel')")
                  and page.eval("document.getElementById('instructor-btn').getAttribute('aria-expanded')") == "false", "closed, the packet list and the log are there")
            look("the panel closed")
            press("instructor-btn")
            page.click("briefing-btn", 0.4)
            check(page.eval(PILED) == [] and page.eval("!document.getElementById('tour-again')"), "beside the open briefing it covers nothing, and there is no tour in it")

            # Addresses that are not there.
            enter("#/instructor/dns/1")
            time.sleep(0.3)
            check(page.eval("location.hash") == "#/instructor", "a level that is not built leads to the level selection")
            heard()
            who = [s[0] for s in sent if "X-Participant" in s[1]]
            check(len(sent) > 100 and who == [], f"none of the {len(sent)} requests has the participant code {who if who else ''}")
            others = sorted({s[0].split("?")[0] for s in sent if "/api/instructor/" not in s[0]})
            check(others == ["/api/levels"], f"nothing is asked of the student's side but which levels there are ({others})")
            after = page.eval(KEPT)
            check(after == before, "what the browser keeps for the student is unchanged" + ("" if after == before else f": {before} -> {after}"))
        check(os.listdir(data) == [], f"the server has written no log ({os.listdir(data)})")
    finally:
        for server in (off, on):
            server.terminate()
            server.wait(timeout=10)
        shutil.rmtree(data, ignore_errors=True)
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


def main():
    parser = argparse.ArgumentParser(description="Screenshots and UI checks for the browser demo.")
    parser.add_argument("mode", choices=["states", "details", "layout", "hints", "example", "packets", "defence", "terminal", "coach", "marks", "tour", "navigation", "menu", "screens", "start", "levels", "cards", "packetpanel", "monitor", "office", "tcp", "tcp2", "tcp3", "study", "instructor"])
    parser.add_argument("out_dir")
    parser.add_argument("--url", default="http://127.0.0.1:8002/")
    parser.add_argument("--browser")
    args = parser.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)

    proc, dt, profile = launch(args.browser)
    status = 1
    try:
        page = Page(dt, args.url)
        status = {"states": run_states, "details": run_details, "layout": run_layout, "hints": run_hints, "example": run_example, "packets": run_packets, "defence": run_defence, "terminal": run_terminal, "coach": run_coach, "marks": run_marks, "tour": run_tour, "navigation": run_navigation, "menu": run_menu, "screens": run_screens, "start": run_start, "levels": run_levels, "cards": run_cards, "packetpanel": run_packetpanel, "monitor": run_monitor, "office": run_office, "tcp": run_tcp, "tcp2": run_tcp2, "tcp3": run_tcp3, "study": run_study, "instructor": run_instructor}[args.mode](page, args.out_dir)
        dt.call("Browser.close")
    finally:
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        shutil.rmtree(profile, ignore_errors=True)
    sys.exit(status)


if __name__ == "__main__":
    main()
