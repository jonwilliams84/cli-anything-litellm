"""The proxy's audit log: who changed what, when.

Any mutation that goes through the proxy's admin routes — keys, teams, users,
budgets, customers, models, guardrails, callbacks — writes a row into
``LiteLLM_AuditLogTable`` when audit logging is on (``litellm_settings:
audit_logs: true``; before v1.63 ``general_settings: audit_logs: true``).
The Admin UI's *Audit Logs* tab reads them from
``litellm/proxy/management_endpoints/audit_logs_endpoints.py``:

- ``GET /audit/logs`` — ``page`` (``ge=1``), ``page_size``, ``start_date``,
  ``end_date`` (a datetime, so ``YYYY-MM-DD`` is accepted), and the filters
  ``action``, ``table_name``, ``object_id``;
  ``{"results": [row, ...], "total", "current_page", "total_pages", "page_size"}``.
- There is no get-by-id route: the same list, filtered by ``object_id`` or
  ``table_name``, is the only way back to one object's history.

A row is the Prisma model as a dict: ``id``, ``created_at``/``updated_at``
(naive UTC datetimes), ``action`` (``create`` | ``update`` | ``delete``),
``table`` (the Prisma model the row is about, e.g. ``LiteLLM_VerificationTokenTable`` —
some proxies repeat a ``table_name`` alias; both are read),
``object_id`` (the changed object's row id — a key's id, not its ``sk-`` value),
``changed_by`` (the email or user_id who made the change), ``changed_by_api_key``,
``request_metadata`` and ``object_diff``.

``object_diff`` is the value of a single change, stored as a JSON *string*
so it is only there when ``audit logging`` is configured with a diff object
(``object_diff: true`` older keys; ``audit_logs: {"object_diff": true}`` newer
ones). Two shapes are seen: ``{"before": …, "after": …}`` — the state either
side of an update — or just the new object whole, for creates. A row without
it is still listed; only the state it moved to is unknown.

Secrets: the diff and metadata can quote what was stored — a key row carries
``key_alias`` next to ``secret_key``, a callback row its env vars. Values under
credential-named keys are masked whole (:func:`logs.redact`, an
``os.environ/NAME`` reference stays — it names a variable, not a secret), and
any ``sk-…`` token inside a string is masked in place; ``changed_by_api_key``
is masked on the same grounds, whatever the proxy stored.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from cli_anything.litellm.core.logs import _dt, redact

PATH = "/audit/logs"

ACTIONS = ("create", "update", "delete")

#: Page size bound: ``ge=1, le=100`` on the endpoint.
PAGE_SIZE_MAX = 100

#: Prisma table → what admins call it. Rows can arrive for tables not here
#: (a plugin's own model); those keep the row's own name.
FRIENDLY = (
    ("LiteLLM_VerificationTokenTable", "key"),
    ("LiteLLM_TeamTable", "team"),
    ("LiteLLM_UserTable", "user"),
    ("LiteLLM_TeamMembershipTable", "team member"),
    ("LiteLLM_CustomerTable", "customer"),
    ("LiteLLM_BudgetTable", "budget"),
    ("LiteLLM_ProxyModelTable", "model"),
    ("LiteLLM_McpServerTable", "mcp server"),
    ("LiteLLM_CallbackSettingsTable", "callback"),
    ("LiteLLM_SpendLogs", "spend log row"),
)
BY_NAME = dict(FRIENDLY)
FRIENDLY_OF = {v: k for k, v in FRIENDLY}

#: ``audit table`` choices in help text.
TABLE_CHOICES = ", ".join(sorted(FRIENDLY_OF))


def table_param(ref: str) -> str:
    """The ``table_name`` value to send: a friendly name back to its Prisma
    model, or the Prisma name verbatim; anything else is refused before the
    proxy sees a filter that can match nothing."""
    if ref in BY_NAME:
        return ref
    if ref in FRIENDLY_OF:
        return FRIENDLY_OF[ref]
    raise ValueError(f"unknown table {ref!r} — one of: {TABLE_CHOICES} or a Prisma model name")


def fetch(
    conn: dict[str, Any],
    *,
    page: int = 1,
    page_size: int = 25,
    action: str | None = None,
    table: str | None = None,
    object_id: str | None = None,
    days: int | None = None,
    get=None,
) -> Any:
    """One page of audit rows, newest first. ``days`` limits the window
    (the proxy keeps a configurable retention; the log itself is written
    asynchronously, like the spend log). ``get`` overrides the transport —
    for tests."""
    params: dict[str, Any] = {
        "page": max(page, 1),
        "page_size": min(max(page_size, 1), PAGE_SIZE_MAX),
    }
    if action:
        params["action"] = action
    if table:
        params["table_name"] = table
    if object_id:
        params["object_id"] = object_id
    if days:
        start = datetime.now(timezone.utc) - timedelta(days=days)
        params["start_date"] = start.date().isoformat()
    fn = get or _get
    return fn(conn, PATH, params=params)


def _get(conn, path, **kw):  # pragma: no cover - injected so tests can call fetch alone
    from cli_anything.litellm.core import backend as be

    return be.get(conn, path, **kw)


def envelope(res: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Rows and paging meta, tolerating the shapes: ``{"results": …}`` (the
    endpoint), ``{"data": …}``, or a bare list. A missing count falls back to
    how many rows came back — the proxy always sends it, but a gateway might
    not."""
    if isinstance(res, list):
        return [r for r in res if isinstance(r, dict)], {}
    if not isinstance(res, dict):
        return [], {}
    raw = res.get("results", res.get("data"))
    rows = [r for r in raw if isinstance(r, dict)] if isinstance(raw, list) else []
    meta = {
        "total": res.get("total", len(rows)),
        "page": res.get("current_page"),
        "pages": res.get("total_pages"),
        "page_size": res.get("page_size"),
    }
    return rows, meta


def table_label(name: Any) -> str:
    """What the row is about: a known Prisma model in admin terms, anything
    else as the row said it."""
    return BY_NAME.get(name, name) if isinstance(name, str) else name


def normalize(row: dict[str, Any]) -> dict[str, Any]:
    """One listing row. Times come as naive UTC datetimes (sometimes ISO
    strings, older proxies) — read as UTC, printed ISO with a Z replaced."""
    prisma = row.get("table") or row.get("table_name")
    when = _dt(row.get("updated_at") or row.get("created_at"))
    return {
        "id": row.get("id"),
        "when": when.astimezone(timezone.utc).isoformat(timespec="seconds") if when else None,
        "action": str(row.get("action")).lower() if row.get("action") else None,
        "table": prisma,
        "what": table_label(prisma),
        "object": row.get("object_id"),
        "changed_by": row.get("changed_by"),
        "has_diff": bool(_diff_source(row)),
    }


def _diff_source(row: dict[str, Any]) -> Any:
    v = row.get("object_diff")
    return None if v in (None, "") else v


def diff_of(row: dict[str, Any]) -> dict[str, Any]:
    """The state either side of one change, redacted.

    ``{"before": …, "after": …}`` for an update recorded with the diff object;
    with the object stored whole (the other shape) it is the state the change
    moved to, so ``before`` stays ``None`` even on an ``update`` — the CLI
    says so rather than inventing a history the log does not keep. A value
    that is not JSON stays as text, scrubbed.
    """
    raw = _diff_source(row)
    if raw is None:
        return {"before": None, "after": None, "notes": []}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {"before": None, "after": redact(raw), "notes": ["diff not JSON"]}
    notes = []
    if isinstance(raw, dict) and ("before" in raw or "after" in raw):
        return {"before": redact(raw.get("before")), "after": redact(raw.get("after")), "notes": notes}
    notes.append("stored without a before-value (diff object not enabled)")
    return {"before": None, "after": redact(raw), "notes": notes}


def detail(row: dict[str, Any]) -> dict[str, Any]:
    """One row, whole: the listing fields plus the redacted state the change
    carried (``diff_of``) and the parsed ``request_metadata`` column (a JSON
    string on some proxies; secret-named values masked whatever the change
    was about)."""
    meta = row.get("request_metadata")
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except ValueError:
            meta = redact(meta)
    return {**normalize(row), "diff": diff_of(row), "request_metadata": redact(meta)}
