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

The browser page is a React app in `frontend/`, built with Vite. Building it needs [Node.js](https://nodejs.org/) 18, 20, or 22 and newer (not 19 or 21). Build it once, and again after changing anything in `frontend/`:

```bash
cd frontend
npm ci
npm run build
cd ..
```

This writes `frontend/dist/`, which the Python server serves. `dist/` and `node_modules/` are not committed.

### Run the demo

The browser demo opens on a main menu; ARP Levels 1 to 6 and TCP Levels 1 to 3 can be played. The `study` profile offers only ARP Levels 1 to 3 (see [Which levels are offered](#which-levels-are-offered)). Start the server:

```bash
python -m playground.server
```

Then open <http://127.0.0.1:8000>. **Play** leads to module selection, then level selection, then the level (see [Screens](#screens)). The first time you open a level in a session, a scenario card sets out what is going on; on the first level of the session it also asks whether you want a quick guide to the screen. Add `?tour=1` to the address to show the card again. There is no login: the start screen asks for a participant code, and **Practice without a code** skips it. Press Ctrl+C in the terminal to stop the server. If you see "The page has not been built yet", run the build step from [Setup](#setup).

Each browser tab has a session and a game of its own, so several people, or several tabs, can play on one server at once. The exception is a tab made with the browser's **Duplicate tab**, which shares the session of the tab it was copied from: when one of them restarts the game, the other says so instead of carrying on in the new one, and **Reset** starts again there.

The server listens on **127.0.0.1 only**, so it can be reached from this computer and nothing else on your network. This is fixed in `playground/server/__main__.py`. To let others reach it, keep it on 127.0.0.1 and put a reverse proxy with HTTPS in front of it, as described in [Hosting it behind a reverse proxy](#hosting-it-behind-a-reverse-proxy); do not start it with `--host 0.0.0.0`. It has no accounts, so limit who can reach the proxy if that matters.

**Working on the page:** run the Python server as above, and in a second terminal run `npm run dev` in `frontend/`. Then open <http://127.0.0.1:5173>: changes to the React code show up straight away, and requests to `/api` are passed to the server on port 8000. The dev server also listens on 127.0.0.1 only.

To run the same engine without a browser, `python demo.py` prints a forged reply being accepted, and rejected by a locked entry, and `python -m playground.shell` starts the terminal version (see [Try it](#try-it)).

### Run the tests

```bash
python -m pytest
```

The tests include a full play-through of Level 1 through the HTTP API (`tests/test_api_golden.py`) and safety tests that check no command can reach the real system (`tests/test_shell_safe.py`, `tests/test_api_safety.py`).

`tests/test_pinned_responses.py` keeps ARP Levels 1 to 6 and TCP Levels 1 to 3 as they are: it plays thousands of command sequences and compares every response with digests stored in `tests/pinned_responses.json`. If you change one of these levels on purpose, write the digests again and commit them with the change:

```bash
python -m tests.test_pinned_responses
```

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
python -m tools.capture levels captures/levels
python -m tools.capture cards captures/cards
python -m tools.capture packetpanel captures/packetpanel
python -m tools.capture monitor captures/monitor
python -m tools.capture office captures/office
python -m tools.capture tcp captures/tcp
python -m tools.capture tcp2 captures/tcp2
python -m tools.capture tcp3 captures/tcp3
python -m tools.capture study captures/study
python -m tools.capture instructor captures/instructor
```

Run at most three at a time, each with a server and a browser port of its own. `study` starts its own server with the study profile, and `instructor` two of its own, one with Instructor Mode and one without, so they need none running and ignore `--url`. Every mode but `states` exits with status 1 if any check fails.

- `states` saves screenshots of Level 1 at the start, mid-attack and won, and of Level 3's rejected reply, and of each TCP level at the start, mid-attack and won, at 1280x720 and 1920x1080, plus close-ups of the map at 1920x1080.
- `layout` checks the decluttered layout: the victim's and the gateway's ARP cards are on the map (your own is not), the captured counter is there, the legend lists only the cable states shown (normal at the start, poisoned as well mid-attack, and so on), and the coach slot is hidden and takes no space until a command runs, and gives the terminal its full height back when dismissed. It also checks that no text glyph is used as an icon (the log's expanders, the goal tick and the goal steps are drawn marks), that red is used on the interface only for Reset, that every corner is square, that the coach slot and the worked example's banner and stepper are set off by dividers rather than boxed as cards inside their panel, that no box glows, that the CRT layer lets clicks through and does not move, that the page is set in the pixel font throughout and the font has loaded, and that the design keeps its shape and fills as much of the window as it can.
- `hints` checks the Hint button: it opens level 1 of the first unfinished step, **Next hint** goes to levels 2 and 3, each new level adds a "Hint used" line to the log, dismissing and pressing Hint again shows the same level without logging it again, no hint contains an IP or MAC, a command keeps the hint open until its step is done, the button is disabled once the goal is met, Reset starts the hints again, and a level without a worked example does not offer one. It saves screenshots of levels 1 and 3.
- `example` checks the worked example of Level 1. The gateway's addresses are nowhere in the page until the example's `traceroute` finds them, Back hides them again, and leaving removes them. It asks to confirm and Cancel starts nothing; the banner shows the step and title, Slow is selected, and the terminal, the command list and Hint are off. At Slow the banner shows before the command, the command is typed a character at a time, a pause comes before the output and the output comes a line at a time. The forged reply travels at half speed and says what it claims, the card explains the parts of the command and shows the victim's entry before and after, and the rest of the map is dimmed but not its text. Back takes the last step's lines away; Normal is quicker; Step-by-step does not move on; Play runs to the end with the login in the packet list and without the summary card. Leaving takes every example line out of the page and leaves the live game as it was, also in the middle of a step, and **Reset and try it yourself** starts a fresh game. With reduced motion it starts in Step-by-step, does not type and the outline does not pulse.
- `packets` checks the moving packets: a packet is a square (white for normal traffic, green for the attack) that moves along the cable with two fainter squares behind it, and an outline spreads out where it lands. With reduced motion emulated, the square stays at its destination with no trail and no outline, the outcome mark still shows and the map still updates. In Level 5 the moving packets are labelled "encrypted", and neither the plain text nor the scrambled bytes are anywhere on the page. It saves mid-flight screenshots of the forged reply, the victim's login and the encrypted traffic.
- `defence` checks Level 3's defence panel (name, label, one line, nothing to switch) and that Levels 1 and 2 have none; that Level 4's is labelled detect and Level 5's protect, and that neither locks an entry; the lock on the victim's entry only; that a forged reply to the victim is rejected on the map, in the card and in the log, with nothing captured; and that a game restarted in a copy of the tab says so.
- `terminal` checks that the newest terminal line and the prompt stay fully in view: when the coach card appears, grows (hint 3) or is dismissed, while a rejected reply is still moving and after it lands, and when the window is resized. Scrolling up to read is left alone until the next command.
- `coach` checks that the coach card and the event log never disagree: for each command (including forged replies, accepted and rejected, a typo and `wait`) it compares the card with the newest command line in the log every 40 ms from the moment it is sent until the packets have landed, and checks the card already shows the new result while the packet is moving.
- `marks` checks that nothing the packets draw (the square and its trail, its label, the arrival outline and the outcome mark) ever covers a host's name, IP or MAC: it compares their boxes with the host's text every 30 ms during the solutions of Levels 1 and 2 and a rejected reply in Level 3, also with reduced motion, at 1280x720.
- `tour` checks the introduction: the scenario card on the first level of a session (briefing closed, the question about a guide, focus on Show me around, no undiscovered address), No, start and Esc, the card staying away for the rest of the session (on reload and when the level is opened again) but coming back in a new session, Start only on a later level, the seen list kept in sessionStorage with the old localStorage flag removed, and `?tour=1` bringing it back. Then it takes the tour by keyboard only at 1280x720 and 1920x1080: every step in order, the spotlight and card inside the viewport and never overlapping, clicks on the dim and in the spotlight caught, Tab kept inside, the hover and `help` steps done by keyboard at one size and skipped at the other, and a fresh level at T+00:00 with focus in the terminal afterwards. It also checks a mouse hover, Esc and reduced motion; the read-only tour from the **?** button and the briefing's link (named How this works with a tooltip; every step Next only with the page blocked; the last button says Done; the terminal, log and game unchanged afterwards and focus back on the button, also after Esc), saves screenshots of the card and steps 1, 2, 4, 5 and 7.
- `details` checks the host details tooltip: your own and the victim's addresses are there from the start, the gateway's are nowhere in the page until `traceroute` and `ping` find them, and Reset hides them again; focus, Esc and tap work; the server shows no MAC; Level 3's locked entry says so.
- `navigation` checks moving between screens: the level's top bar (Home, the breadcrumb "ARP › Level 1", then the goal, Briefing and **?**, fitting at 1280x720 with the goal on one line); leaving a level asks first only when commands have been typed and the goal is not met (Home, the breadcrumb and the browser's Back), and Cancel keeps the game; Play, ARP and the play button lead menu → modules → levels → level and Back retraces them; every screen's address sets its page title, arriving from another screen moves focus to its heading, and Home reaches the menu from every screen; progress is kept in sessionStorage only; and addresses that cannot be played lead somewhere that can.
- `menu` checks the main menu: only the window title, the logo (with the page's name as its heading for screen readers) and the Play and Settings choices, centred in a row, with no other text or pictures and no Home or Back, and no Instructor Mode on a server that does not offer it; the Tab order and focus rings; and that it fits at both sizes.
- `screens` checks module selection (four tiles in a row: ARP and TCP lead on, DNS and Firewall are disabled with a "Coming soon" tooltip), level selection (for ARP two rows of three cards, text inside its card, a square play button for each level, a green border and a drawn tick once it is won in this session; for TCP five cards, of which only Levels 1 to 3 can be played) and Settings (motion with the explicit choice winning over the system's, the worked example's starting speed, Replay the introduction and Reset progress; the theme choice still works but is not shown), with Home top left, Back top right, no placeholder text and no illustrations on each.
- `start` checks the start screen: it comes first in a new tab whatever address is opened, a code of the wrong form or one that looks like a student number is refused with a message and never sent, **Practice without a code** goes on to that address, and it is asked once per tab. The other checks all run as practice, and no check sends a valid code, so none of them writes to the event log.
- `levels` opens each level at both sizes and checks that nothing is cut off or overlaps, that the command list has the level's commands and that picking one puts it in the terminal with its first gap selected, without running it, and that your own address is shown. Then it plays the recorded solution: the goal moves on step by step, the summary card opens, and Continue goes to the next level that can be played. In Level 5 it also checks that the captured frames show locks and that no plain text or scrambled bytes are on the page, and saves the briefing card, the packet list and the summary card.
- `cards` checks the briefing card (before the scenario card, once, only on a level that has a briefing) and the summary card (its five fields with the level's texts, "none" shown as such, the Next line, noted once for the event log, opened again from the **Summary** button, gone after Reset).
- `packetpanel` checks the packet list: empty before the attack, frames numbered in time order, ARP broadcasts marked, captured frames saying whether you forwarded or dropped them, the newest in view, and, in Level 5, a lock on the captured frames only, with no payload.
- `monitor` plays Level 4 at both sizes and saves it at the start, at the alarm, at the summary and with two alarms. It checks that the monitor's panel sits right under the defence and leaves the map readable; that the gateway's record is hidden until it is discovered; that ordinary traffic and a genuine ARP answer raise no alarm; that a forged reply raises one in the panel, the terminal and the status line while the attack still works; that the same reply raises no second one; and that Reset clears them.
- `office` plays both recorded solutions of Level 6 at both sizes and saves the scenario card, the map at each stage and the summary card with its Quiet row, once "no" and once "yes". It checks that the map's text is no smaller than Level 4's and that no text on it touches another; that both defences are listed; that no workstation's address is in the page before `nmap -sn`; that traffic you did not capture passes without its contents being shown; that only Reception's entry is static and a forged reply to it is rejected; and that nothing of Accounts' traffic is in the page.
- `tcp` plays TCP Level 1 at both sizes: the scenario card, eight empty slots at the start, `connect` as three numbered rows that can be read without scrolling, a flood as one "SYN x12" on the map and one row in the packet list, the queue at 8 of 8, the customer's dropped SYN, the refused cables, the goal, the summary and the status line, which still says how the level was won after the queue has emptied and the customer has got in. It also plays a flood that is too small and a closed port, checks that `--from` is neither listed nor taken, and, with answers changed on their way to the page, that a flood from many sources fits and that an outcome the page does not know draws no mark. At each stage no text on the map is under 10.7 px and nothing overlaps or is cut off.
- `tcp2` plays TCP Level 2 at both sizes: the briefing card and the scenario card, the defence panel with its label and the queue joined to it, the limit in words and nobody blocked, and `--from` in the command list. Then the flood of Level 1, which gets four places and your address on the blocklist while the customer still connects, and a block that stays when the queue has emptied. Then every way to win: from a blocked address (bonus "no"), with a different source for every packet ("12 sources" in the packet list, bonus "yes") and by claiming the customer's address (bonus "yes"), each with its summary card. It checks that a packet stopped by the block has a boxed cross on the cable and one dropped by a full queue has not, and that five blocked addresses, more than there is room for, do not move the map. At each stage no text on the map is under 10.7 px and nothing overlaps or is cut off.
- `tcp3` plays TCP Level 3 at both sizes: the briefing card and the scenario card, the defence panel, the line that says the server keeps no half-open connections, both links empty, the amplifier on the map with its range, its 8 hosts and, in the tooltip, its broadcast address. Then the flood that won Level 2, of which 3 packets fit your link while the customer still connects; a ping without `--from`, whose 8 replies come to you as one row, and a ping to one host, neither of which wins; and the ping that does, with "echo reply x8" on the map, the mark of a full link (filled cells on the cable, not the cross of a block), the link at 6 of 6 with 2 lost, one row in the packet list, the customer's lost SYN and the summary card with its two rows about practice. At each stage no text on the map is under 10.7 px and nothing overlaps or is cut off.
- `study` checks the study profile: level selection shows the study's levels and no other, each one can be won, **Continue** goes to the next study level and after the last one back to the level list, the address of any other level leads back to the list, and there is no TCP tile, TCP level or Instructor Mode.
- `instructor` checks Instructor Mode at both sizes, in a tab in which a student has played with a participant code. With the setting off there is no button, and its addresses lead to the menu without a request to its routes. With it on: the button, the level selection with every built level and its tier, and for each level the line in the top bar, the panel, every hint and the whole solution. Each defence is switched off and on again: the defence panel, the status line, the "Edited" badge, the notice and the list of edits follow, and the map, its hosts and the commands do not move. The solution is then run live without the defences, and no secret text of ARP Levels 5 and 6 is on the page or in an answer. It steps through the replay forward and back and checks that the live game has not changed, runs the solution live to the win, takes the offer of a fresh start after a flood in TCP Level 3, undoes an attack and keeps the edit, resets, and shows and hides the addresses. At each stage no text on the map is under 10.7 px and nothing overlaps, also with the panel closed and beside the open briefing. At the end no request had the participant code, what the browser keeps for the student is unchanged, and the server has written no log.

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

- `#/` **Main menu**: the logo and the choices **Play** and **Settings**, with **Instructor Mode** between them only on a server that [offers it](#which-levels-are-offered).
- `#/modules` **Module selection**: ARP, DNS, TCP and Firewall. ARP is built and TCP has its first three levels; the others say "Coming soon" on hover or focus.
- `#/arp`, `#/tcp` **Level selection**: one card per level with its name, a line about it and a play button. With more than three levels the cards are smaller, and levels of different tiers (`course`, `beyond`) are grouped under a heading. A level gets a green border and a tick once you have won it in this browser session.
- `#/arp/1` to `#/arp/6`, `#/tcp/1` to `#/tcp/3` **The levels** (below).
- `#/instructor` and `#/instructor/arp/1` (and so on) **Instructor Mode**: its level selection and its levels, only on a server that offers it; anywhere else they lead to the menu.
- `#/settings` **Settings**: motion (System, Reduced, Full; an explicit choice is used instead of the system's setting), the worked example's starting speed, **Replay the introduction** and **Reset progress**. Motion and speed are kept in this browser; progress is kept for this session only.

Every screen but the menu has the Home icon top left, and the screens outside a level have **Back** top right. Leaving a level asks first if you have typed commands and not yet reached the goal, because the game is lost on leaving.

### The look

The page has one dark theme, drawn as an old computer screen: a pixel font, square panels and a curved CRT picture. The curve, wobble, grain and scanlines are in `frontend/src/crt.js` and `frontend/src/styles/crt.css`. The **FX** button in the level's header turns them all off (the choice is kept in this browser), and `?crt=off` in the address does it for one visit, for screenshots or a usability session. With reduced motion the picture keeps its curve but stays still. In Safari, which cannot bend a page this way, the screen is flat. The curve moves only the picture, so clicks land up to a few pixels from what you see near the edges. The design is 1440x1024 and is scaled as a whole to fit the window; colours, sizes and the vignette, grain and scanline strengths are in `frontend/src/styles/tokens.css`. The fonts, their authors and licences are listed in `frontend/public/assets/fonts/README.txt`.

### The level

ARP Levels 1 to 5 share one small office network: the victim (`10.0.0.5`), the gateway (`10.0.0.1`), you (`10.0.0.9`) and, off the network, a web server (`203.0.113.7`). Level 6 has three workstations in the victim's place. You are always the attacker.

- **Level 1, Who's the Router?** Answer for the gateway and capture the victim's login.
- **Level 2, In the Middle.** Take the replies as well, then cut the connection by not forwarding.
- **Level 3, Around the Lock.** The victim's entry for the gateway is static. Get a reply anyway.
- **Level 4, Stored Records.** A monitor watches ARP and raises an alarm when a pairing changes. Capture the victim's traffic anyway.
- **Level 5, Can't Read It.** The victim's traffic is encrypted. Capture it, then cut the connection you cannot read.
- **Level 6, The Whole Office.** A puzzle that combines the others: three workstations instead of one victim, each protected differently. Find them, then match an attack to each.

The TCP module has three levels so far, all on the internet with no local network: a customer (`203.0.113.30`), a web server (`203.0.113.7`) and you (`192.0.2.9`). They can be played in the `full` profile only; the other two TCP levels are listed but not built, and no TCP level is in the study.

- **TCP Level 1, The Half-Open Door.** The server keeps a record for every connection request it has answered. Fill its queue, so that it refuses the next customer.
- **TCP Level 2, Spoofed Sources.** The server blocks any address that holds too many half-open connections. Make it refuse the next customer anyway.
- **TCP Level 3, Past the Cookies.** The server keeps nothing while it waits, so there is no queue to fill. Its link has a limit, and yours is smaller.

The page has a top bar, the network map with the defence (if the level has one) and the command list under it, and the terminal with the packet list and the event log under it.

A level that introduces something new, such as Level 3's static entries, Level 4's monitor or Level 5's encryption, first shows a **briefing card**. Winning a level opens its **summary card**: the attack, the defence, the type of weakness, the cost and what it is in practice, and a question or closing remark. **Continue** goes there, **Stay here** closes the card, and **Summary** in the top bar opens it again.

**Introduction.** The first time a level is opened in a session, a scenario card comes before it: who you are, what is happening and what the goal is, with a small drawing of the hosts (no addresses). On the first level of the session the card asks whether you would like a quick guide to the screen: **Yes, show me around** starts a tour of the interface and **No, start** goes straight to the level. On a later level the card has only **Start**. The tour dims the page and outlines one part at a time (the goal, the map, the hosts, the victim's ARP card, the terminal, Hint / Worked Example / Reset, the event log and, if there is one, the defence) with a card beside it that explains what it is for. It explains the interface, not the attack. Two steps wait for you: hovering (or tabbing to, or tapping) a host, and typing `help`; each has a **Skip this step** link. **Next**, Enter or Right goes on, **Back** or Left goes back, Esc or **Skip tour** leaves, and Tab stays inside the tour. The tour cannot change your game, and leaving the card or the tour starts the level afresh, so the clock starts at T+00:00. Which levels' cards you have seen is kept for this session only (in sessionStorage), so a new tab, or the next student on a shared machine, gets the card and the guide again; the old flag that kept it away for good (`intro.v1` in localStorage) is removed on load. **Replay the introduction** in Settings opens ARP Level 1 with this tour running again. The **?** button in the top bar (How this works) and **Show the tour again** in the briefing show the same tour read-only at any time: every step is **Next** only, the page cannot be used while it runs, and when it ends nothing has changed (the terminal, the log and the game are as they were) and focus goes back to the button. `?tour=1` on the address shows the card again (for demos; `?tour=0` never shows it). The steps live in `frontend/src/tour/steps.js` and are shared by every level; a level gives its scenario card and can reword a step in its data (`Intro` and `tour_notes` in the level file). With reduced motion nothing in the card or the tour moves.

- **Top bar**: the Home icon, then the level as a breadcrumb ("ARP › Level 1"; ARP leads to its level selection), and on the right the goal step to do now, with a mark for each step that gets a tick when it is done. **Briefing** opens and closes the briefing drawer (closed when the page loads).
- **Network map** (left): the victim, the gateway and you share one network, and your cable joins it between them; the server is on the far side of the gateway. The victim's and the gateway's ARP tables are shown in cards above them. This is a teaching view: a real attacker could not see another host's table. When the last command changed it, the card says "updated" and the changed row is highlighted. Each entry says whether it is static or dynamic and whose MAC it is. Your own table is in the host details (below) and in `arp -a`. The box beside YOU counts the packets you have captured. Cables change as the attack goes on, by pattern as well as colour: a solid light cable is normal, short green dashes ("poisoned") mean traffic will now come to you, long green dashes ("intercepted") that it has, and a dim dotted cable ("bypassed") is one the traffic no longer uses. A locked (static) entry has a lock icon. When a packet is sent, a square with a short trail travels along the cables (white for normal traffic, green for the forged reply and for traffic you intercept), its label rides above the cable (only "encrypted" for encrypted traffic), an outline spreads out where it lands (on the cable, just beside the host, so it never covers the host's name or addresses), and the map updates when it arrives. If your system asks for reduced motion, the square appears at its destination instead of travelling, with no trail or outline. A reply the victim rejects leaves a red cross in a box at the victim's end of the cable. The status line under the map sums up the state of the network, and the legend above the map lists only the cable states on the map at that moment. MACs on the map are shortened to their last byte (`..:09`).
- **Defence**: a panel with the level's defence: its name, what kind it is (prevent, detect or protect) and one line about it. It comes from the level's data, and there is no panel on a level without one. Level 4 adds a strip under it with the monitor's records and its alarms, newest last; an address you have not discovered shows as `?`. Level 6 lists two defences, a line for each.
- **Commands**: every command of the level with its template and a line about it. Clicking one puts it in the terminal with the first gap selected; it does not run it.
- **Packets you see**: the frames your network card saw, oldest first: ARP broadcasts (marked), what was sent to you and what you sent. A frame meant for someone else says whether you forwarded or dropped it. An encrypted frame shows a lock instead of its payload, as in Level 5. The server scrambles encrypted traffic before it records it, so the plain text never reaches the page or the event log.
- **Host details**: hover over a host, tab to it, or tap it on a touch screen to see its role, full IP and MAC and ARP table (a teaching view for the other hosts) in a tooltip; Esc closes it. A host you have not found yet says "Not discovered yet."
- **Discovery**: your own IP and MAC are shown beside the terminal, and you know the victim and the server from the start. The gateway's addresses stay hidden, also from the server's answers to the page, until a command such as `traceroute` or `ping` finds them. In Level 6 you know only the server, and `nmap -sn` finds the rest. **Reset** hides them again.
- **Terminal** (right): the same commands as the terminal version. Type `help` to list them, or pick one from the command list. Up and Down recall earlier commands. The terminal follows the newest line, even when the card below it appears or the window changes size; scroll up to read and it stays put until your next command. After each command, a card under the terminal (the coach slot) repeats what happened and what to try next. It changes at the same moment as the event log line, as soon as the command has run, while the packets are still on their way; × dismisses it. When it is empty it takes no space. **Reset** starts the level again.
- **Hints**: **Hint** opens a hint for the first goal step you have not done yet, in the same card. A step has up to three hints, from a nudge to the shape of the command, and none of them gives an address. **Next hint** shows the next one; the last one says so, and offers the worked example if the level has one. Dismiss the card and press **Hint** again to see the same hint, not a new one. While a hint is open it stays after your commands until its step is done; then the card goes back to showing the last command. Each new hint adds a line such as "Hint used (step 1, level 2)" to the event log, and the server keeps a list of the hints used in the game (cleared by Reset). The server sends a hint only when it is opened, one at a time and in order, so the page never holds one you have not asked for. Hint is disabled once the goal is met.
- **Event log** (bottom right): one line per command and one per event, oldest first, with the time since the level started. Click a line to expand it and see why it happened and the checks the simulation made.

### Worked example

**Worked Example** (under the terminal, on Level 1 only) shows the whole attack, one command at a time. It asks first, because it gives away the solution: "This shows the full solution. Your own game stays as it is." It runs on a separate copy of the network, so your game is not changed. It starts with the gateway hidden, as in a new game, and its own `traceroute` reveals it. The host details follow the same rule, and **Back** hides again what the earlier step had not yet found.

While it runs, the terminal is read-only, and the top of the map shows the step in large text ("Step 4 of 5  Answer for the gateway") with a caption under it saying why the step matters. The bar under the map has **Back**, **Next**, **Play** (Pause while it plays), a speed control and **Back to your game**.

Each step goes slowly enough to follow. At **Slow** (the default) the banner and caption show first and hold for about 1.5 s; the command is typed into the terminal a character at a time (about 40 ms each); after a 1 s pause the output appears a line at a time (about 250 ms each) and the command is added to the event log tagged EXAMPLE; the packets move at half speed; then the result stays for about 2.5 s before Play moves on. **Normal** is quicker, and **Step-by-step** never moves on by itself: only **Next** does. With reduced motion the example starts in Step-by-step, nothing is typed out and the outlines do not pulse.

The map points at what matters in each step: the rest of the map is dimmed a little (drawings only; text keeps its colour so its contrast is unchanged) and the hosts or cards that change get a drawn outline. The forged reply says what it claims ("I am 10.0.0.1, at ..:09"). The card under the terminal explains the parts of the command, shows the victim's ARP entry before and after ("10.0.0.1 → ..:01" becomes "10.0.0.1 → ..:09") and says what a step found. **Back** goes back one step without animation; **Back to your game** stops even in the middle of a step. At the end the bar offers **Reset and try it yourself**.

When you leave the example, its commands and output are taken out of the terminal and the event log, which keeps one line, "Worked example viewed (5 steps)" (or how many steps you saw). This keeps addresses you have not found yourself out of the page.

## Running a study

Each participant gets a code of 4 to 10 capital letters and digits, and types it on the start screen. A code that looks like a student number (an `S` and seven digits) is refused, so that nobody is recorded under theirs. The code is kept for that browser tab only, so **open a new tab for each participant** (or close the browser between them). With **Practice without a code**, nothing is recorded.

With a code, events are written to a SQLite file, `data/events.db`, made on first use. Set the `PLAYGROUND_DATA` environment variable to keep it in another folder. If an event cannot be written, the game carries on and the server prints a line starting `EVENT LOG:`, so watch the server's terminal during a session.

Each row has a UTC timestamp, the participant code, the session token (random, one per tab), the level, the event and a JSON payload:

| Event | When | Payload |
| --- | --- | --- |
| `session_start` | a code is entered (again if the server restarts or drops the session) | |
| `level_start` | a level is opened | |
| `level_reset` | the participant restarts it: Reset, or after the worked example | |
| `command` | a line is typed (empty lines are left out) | `line`, `status`, `outcome`: the kinds of event it caused, in order, such as `["sent", "rejected"]` |
| `forward_toggle` | `forward on` or `forward off` is run | `value`: `on` or `off` |
| `monitor_alarm` | the monitor raises an alarm (ARP Level 4) | `ip`: the address whose pairing changed, `kind`: always `changed ethernet address` |
| `hint_open` | a hint is opened for the first time in a game | `step`, `hint`, from 1 |
| `example_open` | the worked example is started | |
| `tour_open`, `briefing_open`, `summary_open` | the interface tour, the briefing card or the summary card is opened | |
| `goal_step_met` | a goal step is met, once per game | `step`, from 1 |
| `level_complete` | every goal step is met, in whatever order, once per game | `seconds`, `commands`, `hints`, and on ARP Level 6 and TCP Level 2 `bonus`: whether the bonus was earned (`true` or `false`) |

The three totals in `level_complete` count from when the level was opened, or from the end of its scenario card and tour if they were shown, and keep counting across resets. Reloading the page or opening the level again starts them afresh, with a new `level_start`.

**Privacy.** Only the participant code identifies anyone: no IP address, browser, host name or other identifier is stored. A `command` row has the line as it was typed, whether or not it is a command. On a TCP level that can include the values of `--to`, `--from`, `--port`, `--count` and `--ack`. The levels use only simulated addresses, but `--from` takes any address, so ask participants not to type their own address or other personal details in the terminal. The server must also run with access logging of client addresses off: `python -m playground.server` does this, and if you start uvicorn yourself, pass `--no-access-log`.

To export the log as CSV, all of it or one participant's:

```bash
python -m playground.logging export --out exports/events.csv
python -m playground.logging export --out exports/P001.csv --participant P001
```

`data/` and `exports/` are ignored by git.

### Which levels are offered

`PLAYGROUND_PROFILE` is read when the server starts. `full` (the default) offers every level; `study` lists and plays only ARP Levels 1, 2 and 3, and other modules are left out. Any other value stops the server with an error.

```bash
PLAYGROUND_PROFILE=study python -m playground.server
```

In PowerShell: `$env:PLAYGROUND_PROFILE = "study"; python -m playground.server`.

`PLAYGROUND_INSTRUCTOR=1` adds Instructor Mode, for a lecturer who demonstrates the levels: a button on the main menu, and its routes under `/api/instructor`. It is off by default, because it gives the solutions away, and the server does not start with it and the `study` profile together. It writes nothing to the event log. The setting is for the whole server, so run a lecturer's server and a students' server as two processes.

Instructor Mode offers every built level, without the start screen, the introduction, hints one at a time or progress ticks, and it changes nothing a student has in the same browser tab. A line in the top bar says that nothing is logged. On a level, a panel over the packet list and the event log (**Hide panel** shows them again) has three pages:

- **Guide**: the goal, every hint and the recorded solution, at any time.
- **Replay**: steps through the solution on a copy, forward and back, or runs its next line in the live game. If what was done before would keep the solution from the goal, it offers to undo the attack first.
- **Network**: a switch for each of the level's own defences, one to show every address, and the list of what was edited.

**Undo my attack** starts the level again as it was edited, and **Reset** as the students have it. An edited level has an "Edited" badge, and the panel says that the goal was written for the original one. Where ARP Levels 5 and 6 would show the text of encrypted traffic with the encryption off, there is a stand-in for it.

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

- **Victim traffic only happens on `wait`.** Time does not pass on its own.
- **Games are kept in memory.** Each browser tab has a session and a game of its own (a random token in `sessionStorage`, sent with every request). Restarting the server ends every game, a session nobody has used for 4 hours is dropped, and the server keeps at most 500 (the one unused for longest goes first). The server must run as a single process, or a tab's requests would reach different games.
- **Simulation only.** No packets are sent and no real commands are run. Commands are parsed by the playground's own code against the commands allowed in the level.

## Try it

Start the simulated shell from the project folder:

```bash
python -m playground.shell
```

This plays ARP Level 1. To play another level, give its id (`python -m playground.shell arp-3`); `--help` lists the levels that can be played. Everything happens in memory: no packets are sent and your real network is never touched. Lines starting with `[sim]` report what the simulation did. `explain` starts with `[teaching view]`, because a real attacker could not see that information. `wait` lets time pass, and the victim's traffic goes out. Type `help` for the commands and `exit` to leave.

| Command | What it does |
| --- | --- |
| `ping <ip>` | see if a host answers |
| `arp -a` | show your own ARP table |
| `traceroute <ip>` | list the hops to an address |
| `nmap -sn <network>` | list the hosts that answer on a network (Level 6 only) |
| `arp-reply --to <ip> --claim <ip>` | send a forged ARP reply: "that address is at my MAC" |
| `forward on\|off` | pass on what you intercept, or not (Levels 2 to 6; on by default) |
| `wait` | let time pass until the next event |
| `explain` | see the checks behind the last command's events |

The TCP levels have `help`, `wait` and `explain`, and these commands of their own:

| Command | What it does |
| --- | --- |
| `connect --to <ip> --port <n>` | open a connection, with all three packets of the handshake |
| `send-syn --to <ip> --port <n> [--from <ip>\|random] [--count <n>]` | ask for connections and never finish them; `--from` (not in Level 1) claims another source address, or a different one for every packet |
| `send-ping --to <ip> [--from <ip>\|random] [--count <n>]` | ask a host, or every host of a network, for an answer, which goes to the claimed source (Level 3 only) |

TCP Level 1 hides `--from`: it neither shows nor takes that option. Levels 2 and 3 show it. One more command, `send-ack --to <ip> --port <n> [--from <ip>] --ack <n>`, is built and tested, but no level has it yet, so typing it says that it is not a command.

### The attack (Level 1)

Find the router, then tell the victim that the router's IP is at your MAC:

```text
attacker# traceroute 203.0.113.7
[sim] attacker asks everyone: who has 10.0.0.1?
[sim] gateway answers attacker: 10.0.0.1 is at aa:aa:aa:aa:aa:01
traceroute to 203.0.113.7
 1  10.0.0.1
 2  203.0.113.7
attacker# arp-reply --to 10.0.0.5 --claim 10.0.0.1
sent to 10.0.0.5: 10.0.0.1 is at aa:aa:aa:aa:aa:09
[sim] victim accepts reply: 10.0.0.1 is now at aa:aa:aa:aa:aa:09
attacker# wait
[sim] attacker intercepted 'POST /login user=alice password=tulip' from victim meant for 203.0.113.7
[sim] attacker passes it on to server
[sim] server -> victim: '200 OK welcome alice' delivered
```

### Against a static entry (Level 3)

```text
attacker# arp-reply --to 10.0.0.5 --claim 10.0.0.1
sent to 10.0.0.5: 10.0.0.1 is at aa:aa:aa:aa:aa:09
[sim] victim rejects reply: 10.0.0.1 is locked to aa:aa:aa:aa:aa:01, refusing aa:aa:aa:aa:aa:09
attacker# explain
[teaching view]
victim rejects reply: 10.0.0.1 is locked to aa:aa:aa:aa:aa:01, refusing aa:aa:aa:aa:aa:09
1. packet is an ARP reply (op=2): yes
2. entry is static (locked): yes
3. claimed MAC aa:aa:aa:aa:aa:09 equals locked MAC aa:aa:aa:aa:aa:01: no
4. decision: REJECT
```

### Against a monitor (Level 4)

The monitor compares every ARP reply with the pairings it has on record. When one changes it raises an alarm, but the reply still does its work:

```text
attacker# traceroute 203.0.113.7
[sim] attacker asks everyone: who has 10.0.0.1?
[sim] gateway answers attacker: 10.0.0.1 is at aa:aa:aa:aa:aa:01
traceroute to 203.0.113.7
 1  10.0.0.1
 2  203.0.113.7
attacker# arp-reply --to 10.0.0.5 --claim 10.0.0.1
sent to 10.0.0.5: 10.0.0.1 is at aa:aa:aa:aa:aa:09
[sim] victim accepts reply: 10.0.0.1 is now at aa:aa:aa:aa:aa:09
[sim] Monitor: ALARM. 10.0.0.1 was aa:aa:aa:aa:aa:01, now aa:aa:aa:aa:aa:09.
attacker# wait
[sim] attacker intercepted 'GET /reports/october session=2b7e' from victim meant for 203.0.113.7
[sim] attacker passes it on to server
[sim] server -> victim: '200 OK october.pdf: 14 pages' delivered
```

The attack from Level 1 still works here on purpose: the lesson is that detecting an attack does not prevent it. The records and alarms are listed under the defence on the page, and `explain` shows the monitor's checks, whether or not it raised an alarm. The same change is reported once.

What is simplified:

- The monitor is a generic model of a pairing monitor, not a copy of one tool.
- Its records were learned earlier: they already hold the three hosts on the local network. An address that is not on record is added without a report.
- It sees every ARP reply on the network, including one that the target host then rejects. A real monitor sees only what reaches its own network card.
- It only reports. What an administrator does about an alarm is not part of the game.

### Against encryption (Level 5)

You can still get in the middle, but not read what you capture. You can only decide whether it arrives:

```text
attacker# arp-reply --to 10.0.0.5 --claim 10.0.0.1
sent to 10.0.0.5: 10.0.0.1 is at aa:aa:aa:aa:aa:09
[sim] victim accepts reply: 10.0.0.1 is now at aa:aa:aa:aa:aa:09
attacker# wait
[sim] attacker intercepted encrypted data (16 bytes) from victim meant for 203.0.113.7
[sim] attacker passes it on to server
[sim] server -> victim: encrypted data (16 bytes) delivered
attacker# forward off
Forwarding is off: traffic you intercept is dropped.
attacker# wait
[sim] attacker intercepted encrypted data (16 bytes) from victim meant for 203.0.113.7
[sim] victim got no answer from 203.0.113.7: the connection timed out
```

### The whole office (Level 6)

Nobody has told you the addresses, so look for them first. Then each workstation needs a different attack. Reception's own entry is locked, but the gateway's entry for Reception is not:

```text
attacker# nmap -sn 10.0.0.0/24
Nmap scan report for 10.0.0.1
Host is up.
MAC Address: aa:aa:aa:aa:aa:01
Nmap scan report for 10.0.0.9
Host is up.
Nmap scan report for 10.0.0.11
Host is up.
MAC Address: aa:aa:aa:aa:aa:11
Nmap scan report for 10.0.0.12
Host is up.
MAC Address: aa:aa:aa:aa:aa:12
Nmap scan report for 10.0.0.13
Host is up.
MAC Address: aa:aa:aa:aa:aa:13
Nmap done: 256 IP addresses (5 hosts up)
attacker# arp-reply --to 10.0.0.1 --claim 10.0.0.11
sent to 10.0.0.1: 10.0.0.11 is at aa:aa:aa:aa:aa:09
[sim] gateway accepts reply: 10.0.0.11 is now at aa:aa:aa:aa:aa:09
attacker# wait
[sim] reception -> server: unseen traffic delivered
[sim] attacker intercepted '200 OK visitors today: 3' from server meant for 10.0.0.11
[sim] attacker passes it on to reception
```

The summary card has one more row, **Quiet**: whether you finished without Reception or the Intranet losing a connection. It is a bonus and never needed to complete the level.

What is simplified:

- `nmap -sn` is a model of one use of the real tool. It lists the hosts on your own network and nothing beyond it, takes no other options, and sends nothing you can see in the packet list. The real one sends ARP requests, which a monitor could notice.
- `arp-reply` works here only on addresses you have found.
- The workstations take turns: each `wait` is one connection, in the order Reception, Intranet, Accounts, and then round again.
- `wait` shows what a packet says only if you captured it; the rest is "unseen traffic". Levels 1 to 5 show every packet.
- Quiet is decided once, when the last goal step is met. What you do afterwards does not change it.

### The half-open door (TCP Level 1)

The server has room for eight half-open connections. Ask for more than that and never answer:

```text
attacker# send-syn --to 203.0.113.7 --port 80 --count 12
12 SYNs sent to 203.0.113.7 port 80: the server kept 8 and dropped 4
attacker# wait
[sim] customer asks 203.0.113.7 for a connection to port 80
[sim] server has no room for another half-open connection: SYN from 203.0.113.30 dropped
[sim] customer could not connect to 203.0.113.7: no answer
```

A panel under the map shows the server's queue: a slot for each half-open connection it has room for, with who it is waiting for and for how long.

What is simplified:

- Time passes one tick per `wait`. The customer tries once in each, and the server gives up on a half-open connection after three. Real servers wait for seconds, answer again before they give up, and have room for many more.
- The level is won the first time the customer is refused. The queue empties if you stop, and the customer gets in again; the level stays won.

### Spoofed sources (TCP Level 2)

The network is the same, but the server now has a blocklist. It counts the half-open connections each source address holds, and one that holds four and asks for another is blocked. The flood of Level 1 runs into it:

```text
attacker# send-syn --to 203.0.113.7 --port 80 --count 12
12 SYNs sent to 203.0.113.7 port 80: the server kept 4 and dropped 8 (your address is blocked)
```

A source address is only a claim in the packet, so there are two ways round the list. Give every packet a different source, and the queue fills with nobody blocked:

```text
attacker# send-syn --to 203.0.113.7 --port 80 --from random --count 12
12 SYNs sent to 203.0.113.7 port 80: the server kept 8 and dropped 4 (queue full)
```

Or claim the customer's address, and the server blocks the customer:

```text
attacker# send-syn --to 203.0.113.7 --port 80 --from 203.0.113.30 --count 5
5 SYNs sent to 203.0.113.7 port 80: the server kept 4 and dropped 1 (203.0.113.30 is blocked)
```

Either way the customer is refused on the next `wait`. The panel under the defence shows the limit and the addresses that are blocked, the newest three first. The summary card has a bonus row, **Not blocked**: whether your own address was never blocked. It is not needed to finish the level.

What is simplified:

- A block never expires. Real blocklists usually let an address back in after a while.
- The random sources come from `198.18.0.0/15`, a range set aside for testing. They are made from a fixed seed and the number of packets sent so far, so the same commands always give the same addresses.
- The bonus is decided once, when the level is won. What you do afterwards does not change it.

### Past the cookies (TCP Level 3)

The server now uses SYN cookies. It answers every SYN, keeps nothing, and hides what it needs in the number of its answer, so that it can make the number again when the last ACK comes. There is no queue to fill. But links are limited here: yours carries 3 packets a tick and the server's 6. The flood that won Level 2 does not get past your own link:

```text
attacker# send-syn --to 203.0.113.7 --port 80 --from random --count 12
3 of 12 SYNs sent to 203.0.113.7 port 80 (your link carries 3 packets a tick): the server answered 3 and kept nothing
```

There is one more machine on the map, the amplifier, which stands for a network of 8 hosts (`198.51.100.0/24`). All of them answer a ping to its broadcast address, and they answer whoever the ping says it is from:

```text
attacker# send-ping --to 198.51.100.255 --from 203.0.113.7
1 ping sent to 198.51.100.255: 8 hosts sent 8 replies to 203.0.113.7, whose link was full and lost 2
attacker# wait
[sim] customer asks 203.0.113.7 for a connection to port 80
[sim] server's link is full: SYN from 203.0.113.30 lost
[sim] customer could not connect to 203.0.113.7: no answer
```

A panel under the defence shows how full both links are, with a cell for each packet. Everything between two `wait`s shares one tick, and the next tick starts with empty links.

What is simplified:

- The cookies are always on. Real servers use them only when the queue is full, and a real cookie gets too old after a while and has a code for the segment size in it.
- Links count packets, not bytes. What does not fit is lost at once, and nothing waits for its turn. A connection that opens counts as its first packet only.
- Every host of the amplifier answers a ping to the broadcast address. Hosts and routers today are normally set up not to.
