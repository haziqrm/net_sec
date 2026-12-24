"""An address monitor: watches ARP and reports a pairing that changes. It never blocks.

What is simplified:

- It is a generic model of a pairing monitor, not a copy of one tool.
- Its records were learned earlier: they hold the hosts of the LAN from the start.
- It sees every ARP reply on the LAN, also one that the target host then rejects.
- It only reports. What an administrator does about an alarm is not modelled.

A record is kept as it is when a reply contradicts it, so the real owner's own replies
never raise an alarm. An address without a record is recorded silently, whoever claims it.
"""

from __future__ import annotations

from dataclasses import replace

from playground.engine.events import Event, Step
from playground.engine.state import CHANGED, Alarm, Monitor, Network

# The events that put an ARP reply on the LAN: a forged one, and a host's own answer.
REPLIES = ("sent", "answered")


def check(monitor: Monitor, ip: str, mac: str, action: str) -> tuple[Monitor, tuple[Step, ...]]:
    """What the monitor makes of a reply saying ``ip`` is at ``mac``, and the checks behind it."""
    recorded = monitor.records.get(ip)
    trace = (Step(f"monitor has a record for {ip}", recorded or False),)
    if recorded is None:
        return (replace(monitor, records={**monitor.records, ip: mac}),
                (*trace, Step("monitor", "new address: recorded, no alarm")))
    trace += (Step(f"claimed MAC {mac} equals recorded MAC {recorded}", mac == recorded),)
    if mac == recorded:
        return monitor, (*trace, Step("monitor", "pairing matches, no alarm"))
    reported = any((a.ip, a.new_mac) == (ip, mac) for a in monitor.alarms)
    trace += (Step("this change was already reported", reported),)
    if reported:
        return monitor, (*trace, Step("monitor", "no new alarm"))
    alarm = Alarm(CHANGED, ip, recorded, mac, action, len(monitor.alarms) + 1)
    return (replace(monitor, alarms=(*monitor.alarms, alarm)),
            (*trace, Step("monitor", "ALARM: pairing changed")))


def observe(net: Network, events: tuple[Event, ...], action: str) -> tuple[Network, tuple[Event, ...]]:
    """Show the ARP replies among ``events`` to the monitor, if the network has one.

    The checks are kept on the reply's event. Each alarm is an event of its own, after the
    others: by then the reply has already done what it does.
    """
    if net.monitor is None:
        return net, events
    monitor, out, alarms = net.monitor, [], []
    for event in events:
        if event.kind in REPLIES and event.ip and event.mac:
            before = len(monitor.alarms)
            monitor, trace = check(monitor, event.ip, event.mac, action)
            event = replace(event, monitor=trace)
            alarms += [Event("alarm", f"Monitor: ALARM. {a.ip} was {a.old_mac}, now {a.new_mac}.", None, trace,
                             ip=a.ip, mac=a.new_mac) for a in monitor.alarms[before:]]
        out.append(event)
    return replace(net, monitor=monitor), (*out, *alarms)
