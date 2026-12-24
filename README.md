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

The browser page is a React app in `frontend/`, built with Vite. Building it needs [Node.js](https://nodejs.org/) 20.19 or newer (22 LTS works). Build it once, and again after changing anything in `frontend/`:

```bash
cd frontend
npm ci
npm run build
cd ..
```

This writes `frontend/dist/`, which the Python server serves. `dist/` and `node_modules/` are not committed.

### Run the demo

The browser demo opens on a main menu; ARP Level 1 is the level you can play. Start the server:

```bash
python -m playground.server
```

Then open <http://127.0.0.1:8000>. **Play** leads to module selection, then level selection, then the level (see [Screens](#screens)). The first time you open a level in a session, a scenario card sets out what is going on; on the first level of the session it also asks whether you want a quick guide to the screen. Add `?tour=1` to the address to show the card again. There is no login: the start screen asks for a participant code, and **Practice without a code** skips it. Press Ctrl+C in the terminal to stop the server. If you see "The page has not been built yet", run the build step from [Setup](#setup).

The server runs one game at a time. If you open the page in a second tab (or run the UI checks against the same server), that starts a new game; the first page then says its game was restarted elsewhere instead of carrying on in the new one, and **Reset** starts again there.

The server listens on **127.0.0.1 only**, so it can be reached from this computer and nothing else on your network. This is fixed in `playground/server/__main__.py`. Do not start it with `--host 0.0.0.0` or put it behind a public address: it has no accounts and one shared session.

**Working on the page:** run the Python server as above, and in a second terminal run `npm run dev` in `frontend/`. Then open <http://127.0.0.1:5173>: changes to the React code show up straight away, and requests to `/api` are passed to the server on port 8000. The dev server also listens on 127.0.0.1 only.

To run the same engine without a browser, `python demo.py` prints the attack with and without the defence, and `python -m playground.shell` starts the terminal version (see [Try it](#try-it)).

### Run the tests

```bash
python -m pytest
```

The tests include a full play-through of Level 1 through the HTTP API (`tests/test_api_golden.py`) and safety tests that check no command can reach the real system (`tests/test_shell_safe.py`, `tests/test_api_safety.py`).

Check the colour contrast of the theme (exits non-zero if a pair is below its minimum):

```bash
python -m tools.contrast
```

### UI checks and screenshots

`tools/capture.py` drives a headless Edge or Chrome through the DevTools protocol (standard library only) against a running demo. Give them a server of their own on port 8002 (their default address), not the one you play on:

```bash
python -m playground.server --port 8002
```

Then, in another terminal:

```bash
python -m tools.capture states captures/states
python -m tools.capture details captures/details
python -m tools.capture layout captures/layout
python -m tools.capture hints captures/hints
python -m tools.capture example captures/example
python -m tools.capture packets captures/packets
python -m tools.capture defence captures/defence
python -m tools.capture terminal captures/terminal
python -m tools.capture coach captures/coach
python -m tools.capture marks captures/marks
python -m tools.capture tour captures/tour
python -m tools.capture navigation captures/navigation
python -m tools.capture menu captures/menu
python -m tools.capture screens captures/screens
python -m tools.capture start captures/start
```

- `states` saves screenshots of the start, mid-attack, goal-reached and defended-replay states at 1280x720 and 1920x1080, plus close-ups of the map at 1920x1080.
- `layout` checks the decluttered layout: the victim's and the gateway's ARP cards are on the map (your own is not), the captured counter is there, the legend lists only the cable states shown (normal at the start; poisoned and bypassed mid-attack; intercepted and bypassed at the goal; normal in the replay), and the coach slot is hidden and takes no space until a command runs, and gives the terminal its full height back when dismissed. It also checks that no text glyph is used as an icon (the log's expanders, the goal tick and the goal steps are drawn marks), that red is used on the interface only for Reset, that every corner is square, that the coach slot, the replay banner and the stepper are set off by dividers rather than boxed as cards inside their panel, that no box glows, that the CRT layer lets clicks through and does not move, that the page is set in the pixel font throughout and the font has loaded, and that the design keeps its shape and fills as much of the window as it can. It saves screenshots and exits with status 1 if any check fails.
- `hints` checks the Hint button: it opens level 1 of the first unfinished step, **Next hint** goes to levels 2 and 3, each new level adds a "Hint used" line to the log, dismissing and pressing Hint again shows the same level without logging it again, no hint contains an IP or MAC, a command keeps the hint open until its step is done, the button is disabled once the goal is met and during the replay, and Reset starts the hints again. It saves screenshots of levels 1 and 3 and exits with status 1 if any check fails.
- `example` checks the worked example. First the discovery rules: before step 1 no address is anywhere in the page and the host details say not known; after step 1 only your own address is there (YOU outlined, the caption says you now know it); in step 2 the gateway appears first with the victim still hidden, then the victim; after step 2 the others' addresses are there, host details too; Back hides the victim again; leaving removes every address and the live game is unchanged. Then: Worked Example asks to confirm and Cancel starts nothing; once started the banner shows the step and title, Slow is selected, the terminal is read-only and Hint is disabled. The pacing at Slow: the banner shows before the command, holds about 1.5 s, the command is typed a character at a time (about 40 ms each), a pause comes before the output, and arp-scan's three lines arrive about 250 ms apart; a packet takes about 2 s on the cable (half speed). Step 3's packet says the login goes to the gateway and step 5's that it goes to the attacker; step 4 has the title "Forge a reply to the victim", notes on the typed command, the packet "I am 10.0.0.1, really ..:09", the victim's entry before and after, the victim's ARP card outlined and the rest of the map dimmed but not its text, and the map's smallest text is still at least 13px. Back takes the last step's lines away and redraws the map; Normal is quicker; Step-by-step hides Play and does not move on; Play runs to the end; leaving takes every example line out of the terminal and the log, leaves "Worked example viewed (6 steps)", and puts no victim or gateway address in the page; `/api/state` is the same before and after; the last hint offers the example; leaving in the middle of a slow step stops it at once and leaves nothing behind; and **Reset and try it yourself** starts a fresh game. With reduced motion it starts in Step-by-step, does not type and the outline does not pulse. It saves screenshots of the confirm dialog, steps 2, 4 (during and after) and 5, and the end, and exits with status 1 if any check fails.
- `packets` checks the moving packets: a packet is a square (white for normal traffic, green for the attack) that moves along the cable with two fainter squares behind it, and an outline spreads out where it lands. With reduced motion emulated, the square stays at its destination with no trail and no outline, the outcome mark still shows and the map still updates. It saves mid-flight screenshots of the forged reply and the victim's login, and exits with status 1 if any check fails.
- `defence` checks the Defence switch: it asks to confirm and Cancel keeps the game; confirming restarts the game on the server with the defence on, the status line says Defended and the victim's gateway entry shows the lock; `arpspoof` is rejected on the map and in the log, nothing is captured and the goal is not met; Reset keeps the defence on; the switch is disabled during the worked example; and switching it off again removes the lock. It saves screenshots of the confirm dialog, the defended map and the rejection, and exits with status 1 if any check fails.
- `terminal` checks that the newest terminal line and the prompt stay fully in view: when the coach card appears, grows (hint 3) or is dismissed, while the `arpspoof` packet is still moving with the defence on and after it lands, and when the window is resized. Scrolling up to read is left alone until the next command. It saves screenshots of the defended `arpspoof` and exits with status 1 if any check fails.
- `coach` checks that the coach card and the event log never disagree: for each command (including `arpspoof` and `wait`, whose packets take a moment, a typo, and `arpspoof` with the defence on) it compares the card with the newest command line in the log every 40 ms from the moment it is sent until the packets have landed, and checks the card already shows the new result while the packet is moving. It exits with status 1 if any check fails.
- `marks` checks that nothing the packets draw (the square and its trail, its label, the arrival outline and the outcome mark) ever covers a host's name, IP or MAC: it compares their boxes with the host's text every 30 ms during `arpspoof` and `wait`, with the defence off and on, and with reduced motion, at 1280x720. It saves screenshots of the outline and the rejected mark and exits with status 1 if any check fails.
- `tour` checks the introduction: the scenario card on the first level of a session (briefing closed, the question about a guide, focus on Show me around, no undiscovered address), No, start and Esc, the card staying away for the rest of the session (on reload and when the level is opened again) but coming back in a new session, Start only on a later level, the seen list kept in sessionStorage with the old localStorage flag removed, and `?tour=1` bringing it back. Then it takes the tour by keyboard only at 1280x720 and 1920x1080: every step in order, the spotlight and card inside the viewport and never overlapping, clicks on the dim and in the spotlight caught, Tab kept inside, the hover and `help` steps done by keyboard at one size and skipped at the other, and a fresh level at T+00:00 with focus in the terminal afterwards. It also checks a mouse hover, Esc and reduced motion; the read-only tour from the **?** button and the briefing's link (named How this works with a tooltip; every step Next only with the page blocked; the last button says Done; the terminal, log and game unchanged afterwards and focus back on the button, also after Esc), saves screenshots of the card and steps 1, 2, 4, 5 and 7, and exits with status 1 if any check fails.
- `details` checks the host details tooltip: before discovery neither the tooltip nor the page holds a full MAC or your IP; after `ip addr` and `arp-scan -l` the tooltips show the full addresses; Reset hides them again; focus, Esc and tap work; the replay shows everything. It also saves screenshots, and exits with status 1 if any check fails.
- `navigation` checks moving between screens: the level's top bar (Home, the breadcrumb "ARP › Level 1", then the goal, Briefing and **?**, fitting at 1280x720 with the goal on one line); leaving a level asks first only when commands have been typed and the goal is not met (Home, the breadcrumb and the browser's Back), and Cancel keeps the game; Play, ARP and the play button lead menu → modules → levels → level and Back retraces them; every screen's address sets its page title, arriving from another screen moves focus to its heading, and Home reaches the menu from every screen; progress is kept in sessionStorage only; and addresses that cannot be played lead somewhere that can.
- `menu` checks the main menu: only the window title, the logo (with the page's name as its heading for screen readers) and the Play, Instructor Mode and Settings choices, centred in a row, with no other text or pictures and no Home or Back; Instructor Mode is disabled and says "Coming soon" only as a tooltip on hover or focus (and as its description for screen readers); the Tab order and focus rings; and that it fits at both sizes.
- `screens` checks module selection (four tiles in a row: ARP leads on, DNS, TCP and Firewall are disabled with a "Coming soon" tooltip), level selection (two cards above one centred card, a square play button for Level 1, a green border and a drawn tick once it is won in this session, Levels 2 and 3 disabled and showing only "Level N") and Settings (motion with the explicit choice winning over the system's, the worked example's starting speed, Replay the introduction and Reset progress; the theme choice still works but is not shown), with Home top left, Back top right, no placeholder text and no illustrations on each.
- `start` checks the start screen: it comes first in a new tab whatever address is opened, a code of the wrong form is refused with a message, **Practice without a code** goes on to that address, and it is asked once per tab. The other checks all run as practice, and no check sends a valid code, so none of them writes to the event log.

The script turns on focus emulation, because a headless page never has focus and focus events would not fire otherwise. Use `--browser PATH` if Edge or Chrome is not found, and `--url` for a different address (for example `--url http://127.0.0.1:5173/` for the dev server). The `captures/` folder is ignored by git.

To compare two sets of screenshots (for example before and after a change to the page):

```bash
python -m tools.compare captures/before/states captures/after/states captures/diff
```

It prints the share of pixels that changed in each pair and where, and writes a diff image with the changes in magenta.

## The browser demo

### Screens

Every screen has its own address, so a level can be linked to and the browser's Back button works:

A new tab starts with the **start screen**, which asks for a participant code or lets you practise without one (see [Running a study](#running-a-study)); the address you opened follows.

- `#/` **Main menu**: the logo and three choices, **Play**, **Instructor Mode** (not built yet: dimmed, with "Coming soon" on hover or focus) and **Settings**.
- `#/modules` **Module selection**: ARP, DNS, TCP and Firewall. Only ARP is built; the others say "Coming soon" on hover or focus.
- `#/arp` **Level selection**: one card per level with its name, a line about it and a play button. With more than three levels the cards are smaller, and levels of different tiers (`course`, `beyond`) are grouped under a heading. Level 1 can be played and gets a green border and a tick once you have won it in this browser session; Levels 2 and 3 are not built yet.
- `#/arp/1` **The level** (below).
- `#/settings` **Settings**: motion (System, Reduced, Full; an explicit choice is used instead of the system's setting), the worked example's starting speed, **Replay the introduction** and **Reset progress**. Motion and speed are kept in this browser; progress is kept for this session only.

Every screen but the menu has the Home icon top left, and the screens outside a level have **Back** top right. Leaving a level asks first if you have typed commands and not yet reached the goal, because the game is lost on leaving.

### The look

The page has one dark theme, drawn as an old computer screen: a pixel font, square panels and a curved CRT picture. The curve, wobble, grain and scanlines are in `frontend/src/crt.js` and `frontend/src/styles/crt.css`. The **FX** button in the level's header turns them all off (the choice is kept in this browser), and `?crt=off` in the address does it for one visit, for screenshots or a usability session. With reduced motion the picture keeps its curve but stays still. In Safari, which cannot bend a page this way, the screen is flat. The curve moves only the picture, so clicks land up to a few pixels from what you see near the edges. The design is 1440x1024 and is scaled as a whole to fit the window; colours, sizes and the vignette, grain and scanline strengths are in `frontend/src/styles/tokens.css`. The fonts, their authors and licences are listed in `frontend/public/assets/fonts/README.txt`.

### The level

The page has a top bar, the network map, the terminal and the event log.

**Introduction.** The first time a level is opened in a session, a scenario card comes before it: who you are, what is happening and what the goal is, with a small drawing of the hosts (no addresses). On the first level of the session the card asks whether you would like a quick guide to the screen: **Yes, show me around** starts a tour of the interface and **No, start** goes straight to the level. On a later level the card has only **Start**. The tour dims the page and outlines one part at a time (the goal, the map, the hosts, the victim's ARP card, the terminal, Hint / Worked Example / Reset, the event log and the defence switch) with a card beside it that explains what it is for. It explains the interface, not the attack. Two steps wait for you: hovering (or tabbing to, or tapping) a host, and typing `help`; each has a **Skip this step** link. **Next**, Enter or Right goes on, **Back** or Left goes back, Esc or **Skip tour** leaves, and Tab stays inside the tour. The tour cannot change your game, and leaving the card or the tour starts the level afresh, so the clock starts at T+00:00. Which levels' cards you have seen is kept for this session only (in sessionStorage), so a new tab, or the next student on a shared machine, gets the card and the guide again; the old flag that kept it away for good (`intro.v1` in localStorage) is removed on load. **Replay the introduction** in Settings opens ARP Level 1 with this tour running again. The **?** button in the top bar (How this works) and **Show the tour again** in the briefing show the same tour read-only at any time: every step is **Next** only, the page cannot be used while it runs, and when it ends nothing has changed (the terminal, the log and the game are as they were) and focus goes back to the button. `?tour=1` on the address shows the card again (for demos; `?tour=0` never shows it). The steps live in `frontend/src/tour/steps.js` and are shared by every level; a level gives its scenario card and can reword a step in its data (`Intro` and `tour_notes` in the level file). With reduced motion nothing in the card or the tour moves.

- **Top bar**: the Home icon, then the level as a breadcrumb ("ARP › Level 1"; ARP leads to its level selection), and on the right the goal, which gets a tick when the level is done. **Briefing** opens and closes the briefing drawer (closed when the page loads).
- **Network map** (left): the victim, the gateway and you share one cable, and your cable joins it between them. The victim's and the gateway's ARP tables are shown in cards above them. This is a teaching view: a real attacker could not see another host's table. When the last command changed it, the card says "updated" and the changed row is highlighted. Your own table is in the host details (below). The box beside YOU counts the packets you have captured. Cables change as the attack goes on, by pattern as well as colour: a solid light cable is normal, short green dashes (labelled "poisoned") mean the victim's entry for the gateway now points at you, long green dashes (labelled "intercepted (not forwarded)") means you have captured its traffic, and a dim dotted cable (labelled "bypassed") is the path the victim is no longer using. A locked (static) entry has a lock icon. When a packet is sent, a square with a short trail travels along the cables (white for normal traffic, green for the forged reply and for traffic you intercept), its label rides above the cable, an outline spreads out where it lands (on the cable, just beside the host, so it never covers the host's name or addresses), and the map updates when it arrives. If your system asks for reduced motion, the square appears at its destination instead of travelling, with no trail or outline. A reply the victim rejects leaves a red cross in a box at the victim's end of the cable. The status line under the map sums up the state of the network, and the legend above the map lists only the cable states on the map at that moment. MACs on the map are shortened to their last byte (`..:09`); full MACs appear only in the terminal.
- **Defence switch** (top right of the map): restarts the level with the defence on, after asking first, because your progress in the game is lost. With the defence on, the victim has a locked (static) ARP entry for the gateway, so `arpspoof` is rejected and nothing can be captured: you can try the attack yourself and see it fail. The status line says "Defended" and the locked entry has a lock icon. **Reset** keeps the defence as it is; switch it off (again after a confirm) to play the normal level. It cannot be used during the worked example or the replay.
- **Host details**: hover over a host, tab to it, or tap it on a touch screen to see its details in a tooltip (Esc closes it). The tooltip shows only what you have discovered: before that it says "Your address isn't known yet." or "Not discovered yet." After `ip addr`, your own host shows its role, full IP and MAC, your ARP table and how many packets you have captured. After `arp-scan -l`, the other hosts show their role, full IP and MAC, and their ARP table (teaching view).
- **Discovery**: the map only shows what you have found out. Your own host is shown as YOU with no address until `ip addr` works, and the other hosts' addresses (and what is in the ARP cards) stay hidden until `arp-scan -l` works. **Reset** hides them again. The defended replay shows every address.
- **Terminal** (right): the same commands as the terminal version. Type `help` to list them. Up and Down recall earlier commands. The terminal follows the newest line, even when the card below it appears or the window changes size; scroll up to read and it stays put until your next command. After each command, a card under the terminal (the coach slot) repeats what happened and what to try next. It changes at the same moment as the event log line, as soon as the command has run, while the packets are still on their way; × dismisses it. When it is empty it takes no space. **Reset** starts the level again.
- **Hints**: **Hint** opens a hint for the first goal step you have not done yet, in the same card. Each step has three hints, from a nudge to the shape of the command, and none of them gives an address. **Next hint** shows the next one; the third says it is the last hint and offers the worked example. Dismiss the card and press **Hint** again to see the same hint, not a new one. While a hint is open it stays after your commands until its step is done; then the card goes back to showing the last command. Each new hint adds a line such as "Hint used (step 1, level 2)" to the event log, and the server keeps a list of the hints used in the game (cleared by Reset). The server sends a hint only when it is opened, one at a time and in order, so the page never holds one you have not asked for. Hint is disabled once the goal is met and during the replay.
- **Event log** (bottom): one line per command and one per event, oldest first, with the time since the level started. Click a line to expand it and see why it happened and the checks the simulation made.

You still have to find your own IP and MAC (`ip addr`) and type them into `arpspoof` yourself. `ip addr` also names your one network card, `eth0`. As with the real tools, `tcpdump` and `arpspoof` accept `-i eth0`, which changes nothing; any other interface name is refused.

### Worked example

**Worked Example** (under the terminal) shows the whole attack, one command at a time. It asks first, because it gives away the solution: "This shows the full solution. Your own game stays as it is." It runs on a separate copy of the network, so your game is not changed. It starts with the addresses hidden, as in a new game, and its own commands reveal them: after `ip addr` your own address appears, outlined, with "Now you know your own address"; after `arp-scan -l` the gateway and then the victim appear one at a time, each outlined. The host details follow the same rule, and **Back** hides again what the earlier step had not yet found.

While it runs, the map has a blue border, the terminal is read-only, and the top of the map shows the step in large text ("Step 4 of 6  Forge a reply to the victim") with a caption under it saying why the step matters. The bar under the map has **Back**, **Next**, **Play** (Pause while it plays), a speed control and **Back to your game**.

Each step goes slowly enough to follow. At **Slow** (the default) the banner and caption show first and hold for about 1.5 s; the command is typed into the terminal a character at a time (about 40 ms each); after a 1 s pause the output appears a line at a time (about 250 ms each) and the command is added to the event log tagged EXAMPLE; the packets move at half speed; then the result stays for about 2.5 s before Play moves on. **Normal** is quicker, and **Step-by-step** never moves on by itself: only **Next** does. With reduced motion the example starts in Step-by-step, nothing is typed out and the outlines do not pulse.

The map points at what matters in each step: the rest of the map is dimmed a little (drawings only; text keeps its colour so its contrast is unchanged) and the hosts or cards that change get a drawn outline. The moving packets say what they mean: the forged reply reads "I am 10.0.0.1, really ..:09", and the two `wait` steps say where the login goes ("goes to the gateway", then "goes to the attacker"). The card under the terminal explains the parts of the `arpspoof` command (target: the victim, my MAC, the IP I am pretending to be), shows the victim's ARP entry before and after ("10.0.0.1 → ..:01" becomes "10.0.0.1 → ..:09") and what each discovery step taught you. **Back** goes back one step without animation; **Back to your game** stops even in the middle of a step. At the end the bar offers **Reset and try it yourself**.

When you leave the example, its commands and output are taken out of the terminal and the event log, which keeps one line, "Worked example viewed (6 steps)" (or how many steps you saw). This keeps addresses you have not found yourself out of the page.

### Defended replay

Once the goal is met, a **Replay with static ARP entry** button appears. The server refuses the replay until then. It re-runs your winning commands (or the level's recorded solution, if yours can't be used) against a copy of the network where the victim has a locked (static) ARP entry for the gateway. You see the forged reply rejected on the map, the checks behind the rejection in the event log, and the login going to the real gateway. Your own game is not changed. While the replay runs, the terminal is read-only and a bar under the map has **Back**, **Next**, **Auto-play** (Pause while it plays) and **Back to your game**; the replay plays itself, and Back and Next step through it again one command at a time.

### Manual check: discovery reveal

The reveal is done in the browser, so the Python tests do not cover it. To check it by hand, start the demo and:

1. On a fresh page (or after **Reset**), your host shows YOU, `IP ?` and `MAC ?`; the victim and gateway show `IP ?` and `MAC ?`, and their ARP cards say "scan to discover".
2. Type `ip` (a usage error): nothing is revealed.
3. Type `ip addr`: your host shows `10.0.0.9` and `..:09`. The victim and gateway are still hidden.
4. Type `arp-scan -l`: the victim (`10.0.0.5`, `..:05`), the gateway (`10.0.0.1`, `..:01`) and their ARP cards appear.
5. Press **Reset**: everything is hidden again, as in step 1.
6. Win the level and press **Replay with static ARP entry**: every address is shown. **Back to your game** shows your game as you left it.

### Manual check: host details tooltip

1. On a fresh page, hover over YOU: the tooltip says "Your address isn't known yet." and shows no IP or MAC. Hover over the victim and the gateway: "Not discovered yet.", with no addresses.
2. Press Tab until a host is focused: the same tooltip opens beside it. Press Esc: it closes. On a touch screen, tap a host to open its tooltip and tap it again to close it.
3. Keep the mouse over YOU and type `ip addr`: the open tooltip updates to show the role, `10.0.0.9`, `aa:aa:aa:aa:aa:09`, your ARP table and the captured count. The victim and gateway still say "Not discovered yet."
4. Type `arp-scan -l`, then hover over the victim and the gateway: each shows its role, full IP and MAC, and its ARP table marked as the teaching view.
5. With the briefing open, the tooltip never covers the drawer and never runs past the edge of the map.
6. Press **Reset**: every tooltip is back to the step 1 text.
7. Win the level and start the defended replay: every tooltip shows full details, and the victim's gateway entry is marked locked.
8. In the browser's developer tools, search the page (Elements) for `aa:aa:` and `10.0.0.9` before step 3: neither appears anywhere.

## Running a study

Each participant gets a code of 4 to 10 capital letters and digits, and types it on the start screen. The code is kept for that browser tab only, so **open a new tab for each participant** (or close the browser between them). With **Practice without a code**, nothing is recorded.

With a code, events are written to a SQLite file, `data/events.db`, made on first use. Set the `PLAYGROUND_DATA` environment variable to keep it in another folder. If an event cannot be written, the game carries on and the server prints a line starting `EVENT LOG:`, so watch the server's terminal during a session.

Each row has a UTC timestamp, the participant code, the session token (random, one per tab), the level, the event and a JSON payload:

| Event | When | Payload |
| --- | --- | --- |
| `session_start` | a code is entered (again if the server restarts or drops the session) | |
| `level_start` | a level is opened | `defence` |
| `level_reset` | the participant restarts it: Reset, the defence switch, or after the worked example | `defence` |
| `command` | a line is typed (empty lines are left out) | `line`, `status` |
| `hint_open` | a hint is opened for the first time in a game | `step`, `hint`, from 1 |
| `example_open` | the worked example is started | |
| `tour_open` | the interface tour is opened | |
| `goal_step_met` | a goal step is met, once per game | `step`, from 1 |
| `level_complete` | the last goal step is met, once per game | `seconds`, `commands`, `hints` |

The three totals in `level_complete` count from when the level was opened, or from the end of its scenario card and tour if they were shown, and keep counting across resets. Reloading the page or opening the level again starts them afresh, with a new `level_start`.

**Privacy.** Only the participant code identifies anyone: no IP address, browser, host name or other identifier is stored. The addresses in `command` rows are the simulated network's. Whatever is typed in the terminal is stored as it is, so ask participants not to type personal details there. The server must also run with access logging of client addresses off: `python -m playground.server` does this, and if you start uvicorn yourself, pass `--no-access-log`.

To export the log as CSV, all of it or one participant's:

```bash
python -m playground.logging export --out exports/events.csv
python -m playground.logging export --out exports/P001.csv --participant P001
```

`data/` and `exports/` are ignored by git.

### Which levels are offered

`PLAYGROUND_PROFILE` is read when the server starts. `full` (the default) offers every level; `study` lists and plays only ARP Levels 1, 2 and 3 (those not built yet show as "Coming soon"), and other modules are left out. Any other value stops the server with an error.

```bash
PLAYGROUND_PROFILE=study python -m playground.server
```

In PowerShell: `$env:PLAYGROUND_PROFILE = "study"; python -m playground.server`.

### Hosting it behind a reverse proxy

The server listens on 127.0.0.1 only and has no TLS, so put a reverse proxy (nginx, Caddy) on the same machine in front of it, and serve the page over HTTPS at the root of a host name of its own. For example, with nginx:

```nginx
server {
    listen 443 ssl;
    server_name playground.example.org;
    # ssl_certificate and ssl_certificate_key go here
    access_log off;
    error_log /dev/null crit;

    location / {
        proxy_pass http://127.0.0.1:8000;
    }
}
```

- **Logs.** The proxy sees every visitor's address, so turn its access log off as well as the server's. nginx also writes client addresses in its error log, which is why that is discarded here. Check that nothing else in front of it (a load balancer, a hosting platform) keeps request logs.
- **One process.** Games are kept in memory, so run a single server process (no `--workers`). Restarting it ends every game; the event log is kept.
- **Access.** There are no accounts: anyone with the address can play, and anyone can type any code of the right form. Limit who can reach it (for example with the proxy's `auth_basic` or `limit_req`) if that matters.
- **Back up** the data folder; it holds the only copy of the event log.

## Known limitations

- **Captured traffic is not forwarded.** When the victim's traffic reaches you, it stops there. The map labels this as "captured (not forwarded)". A real man-in-the-middle would pass the traffic on to the gateway so the victim does not notice; the engine does not model forwarding yet.
- **Victim traffic only happens on `wait`.** Time does not pass on its own.
- **Games are kept in memory.** Each browser tab has a session and a game of its own (a random token in `sessionStorage`, sent with every request). Restarting the server ends every game, a session nobody has used for 4 hours is dropped, and the server keeps at most 500 (the one unused for longest goes first). The server must run as a single process, or a tab's requests would reach different games.
- **The browser replay is watch-only.** The terminal is read-only while it runs. It plays back your commands against the defended network; to type commands against the defence yourself, turn on the **Defence** switch (or use `python -m playground.shell --defence`, see [The defended replay](#the-defended-replay)).
- **Simulation only.** No packets are sent and no real commands are run. Commands are parsed by the playground's own code against the commands allowed in the level.

## Try it

Start the simulated shell from the project folder:

```bash
python -m playground.shell
```

This plays ARP Level 1. To play another level, give its id (`python -m playground.shell arp-1`); `--help` lists the levels that can be played. You play the attacker on a LAN with a victim and a gateway. Everything happens in memory: no packets are sent and your real network is never touched. Lines starting with `[sim]` report what the simulation did. `show-arp` and `explain` start with `[teaching view]`, because a real attacker could not see that information. `wait` lets time pass, and the victim logs in to the gateway. Type `help` for the commands and `exit` to leave.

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
