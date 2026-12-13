"""A managed worker's manager route, read from Orca's live bot listing.

Only an Orca bot manages a worker. A prompt notice never takes an address from kickoff or issue
text, and never goes to a bot the host does not list.
"""

from __future__ import annotations

import os

from slopmeister.errors import SlopmeisterError
from slopmeister.launch import terminal
from slopmeister.launch.model import die
from slopmeister.session import prompt_record, remote_ssh


def resolve(managed_by: str) -> str:
    if prompt_record.BOT.fullmatch(managed_by):
        return _bot(managed_by)
    environment, _, name = managed_by.partition(":")
    if prompt_record.BOT.fullmatch(name):
        return f"{environment}:{_bot(name, environment)}"
    raise die(f"--managed-by {managed_by}: only an Orca bot manages a worker, name it bot:<name>")


def _where(environment: str | None) -> tuple[tuple[str, ...], dict[str, str] | None]:
    """Orca arguments for a paired host, or this host's environment without an inherited selector
    that would move the read to another host."""
    if environment:
        return ("--environment", environment), None
    return (), {k: v for k, v in os.environ.items() if k not in terminal.REMOTE_SELECTORS}


def _listing(environment: str | None) -> dict:
    where, env = _where(environment)
    listing = terminal.orca("bot", "list", *where, env=env, checked=True) or {}
    if not isinstance(listing, dict):
        raise SlopmeisterError("unreadable_reply")
    return listing


def _matches(bot: dict, key: str) -> bool:
    return key in (bot.get("name"), bot.get("id"))


def _listed(listing: dict, key: str) -> bool:
    bots = prompt_record.local_bots(listing)
    # A row missing either part of its identity could be the manager.
    if bots is None or not all(
        isinstance(bot.get(field), str) and bot[field] for bot in bots for field in ("name", "id")
    ):
        raise SlopmeisterError("unreadable_reply")
    matches = sum(_matches(bot, key) for bot in bots)
    if matches > 1:
        raise SlopmeisterError("ambiguous bot address")
    return matches == 1


def _paired(listing: dict, key: str) -> list[str]:
    """The paired Orca environments whose bot list carries this name or ID.
    A server that is not a valid environment name is never taken as one."""
    servers = [
        bot["server"].get("on")
        for bot in listing.get("bots") or []
        if isinstance(bot.get("server"), dict) and _matches(bot, key)
    ]
    return sorted({
        host for host in servers
        if isinstance(host, str) and remote_ssh.ALIAS.fullmatch(host)
        and host not in ("local", "bot")
    })  # fmt: skip


def _bot(address: str, environment: str | None = None) -> str:
    """A bot manager must be one of that host's Orca bots, so a prompt never mails a stranger.
    A bare address this host lacks takes the one paired host that lists it, so a bot can manage
    the worker it launches on another host."""
    name = address.removeprefix("bot:")
    shown = f"{environment}:{address}" if environment else address
    try:
        listing = _listing(environment)
        if _listed(listing, name):
            return address
    except SlopmeisterError as error:
        raise die(f"--managed-by {shown}: Orca did not list its bots: {error}") from None
    if environment:
        raise die(f"--managed-by {shown}: no Orca bot named {name} on paired Orca '{environment}'")
    hosts = _paired(listing, name)
    if len(hosts) > 1:
        raise die(
            f"--managed-by {shown}: paired Orcas {', '.join(hosts)} each list a bot named "
            f"{name}, name one as <environment>:{address}"
        )
    if not hosts:
        raise die(f"--managed-by {shown}: no Orca bot named {name} on this host or a paired one")
    # The paired host's own list confirms the bot, as an explicit route is confirmed.
    return f"{hosts[0]}:{_bot(address, hosts[0])}"


def live(route: str) -> bool:
    """Whether a saved manager route still names one of its host's bots, checked as a launch
    checks it. An Orca failure proves nothing, so the redispatch stops instead of launching
    without it."""
    found = prompt_record.ROUTE.fullmatch(route)
    if found is None:
        raise die(f"Orca did not show saved manager route {route}: invalid route")
    environment, address = found[1], found[2]
    try:
        return _listed(_listing(environment), address.removeprefix("bot:"))
    except SlopmeisterError as error:
        raise die(f"Orca did not show saved manager route {route}: {error}; retry") from None
