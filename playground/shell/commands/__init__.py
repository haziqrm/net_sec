"""Shell commands; importing this package registers them all."""

from playground.shell.commands import arp, core, lan, ping, scan, tcp  # noqa: F401  (registers on import)
