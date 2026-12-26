"""Router strategy: how the proxy's load balancer picks a deployment.

``GET /router/settings`` (``get_router_settings``,
``litellm/proxy/management_endpoints/router_settings_endpoints.py``) answers
``{"current_values": {...}, "source": {field: "config"|"db"|"env"|"default"|
"unset"}}`` — ``router show``, ``fallbacks list`` and ``drift`` already read
it. ``POST /router/settings`` (``update_router_settings``) changes the routing
strategy in the proxy's DB row: ``{"routing_strategy": "..."}`` — the same
field the Admin UI's Router Settings form writes. The strategy applies on the
answering worker's router immediately and survives restarts from the DB.

The strategies (``litellm/types/router.py``, ``RoutingStrategy``; the default is
``Router.__init__``'s ``simple-shuffle``):

- ``simple-shuffle`` — the default: pick among healthy deployments, weighted by
  each one's ``rpm`` / ``max_parallel_requests`` when those are set.
- ``least-busy`` — the deployment with the fewest calls in flight.
- ``usage-based-routing`` — the least-used deployment.
- ``usage-based-routing-v2`` — the lowest ``spend / remaining-rpm`` this minute
  (the successor to ``usage-based-routing``).
- ``latency-based-routing`` — the deployment currently serving lowest latency.
- ``cost-based-routing`` — the cheapest deployment per token.
- ``tag-based-routing`` — the deployment(s) whose ``tags`` carry a tag riding
  on the request.

The trap: when config.yaml sets ``router_settings`` with a field, the config
file OWNS it (``config_ownership_message`` in
``config_resolvers/settings_store.py`` — the same rule ``fallbacks set`` hits):
a value stored in the database for it is ignored and never applied. The CLI
refuses those writes and points at the config file instead, exactly like
``fallbacks set``.
"""

from __future__ import annotations

from typing import Any

#: The router_settings field ``router set`` changes.
FIELD = "routing_strategy"

#: Every strategy the Router accepts, with what it does — the refusal for an
#: unknown one lists these, and the CLI pre-refuses them so no proxy roundtrip
#: is spent on a name the proxy would reject with its own 400 anyway.
STRATEGIES: dict[str, str] = {
    "simple-shuffle": "default — pick among healthy deployments, weighted by rpm / max_parallel_requests when set",
    "least-busy": "the deployment with the fewest calls in flight",
    "usage-based-routing": "the deployment currently used least",
    "usage-based-routing-v2": "the lowest spend per remaining RPM this minute (successor to usage-based-routing)",
    "latency-based-routing": "the deployment currently serving the lowest latency",
    "cost-based-routing": "the cheapest deployment per token",
    "tag-based-routing": "the deployment whose tags carry a tag on the request",
}

DEFAULT = "simple-shuffle"


def validate(strategy: str | None) -> str:
    """The cleaned strategy name. Raises ``ValueError`` on an unknown one."""
    s = (strategy or "").strip()
    if s not in STRATEGIES:
        raise ValueError(f"unknown routing strategy {s!r} — LiteLLM strategies: {', '.join(STRATEGIES)}")
    return s


def set_body(strategy: str | None) -> dict[str, Any]:
    """The ``POST /router/settings`` body. Raises ``ValueError`` on an unknown name."""
    return {FIELD: validate(strategy)}


def config_owned(source: dict[str, Any] | None) -> bool:
    """True when config.yaml owns ``routing_strategy`` (a DB value would be ignored)."""
    return (source or {}).get(FIELD) == "config"


def current(settings: dict[str, Any] | None) -> str | None:
    """The live routing strategy out of a ``GET /router/settings`` answer."""
    v = ((settings or {}).get("current_values") or {}).get(FIELD)
    return str(v) if v is not None else None
