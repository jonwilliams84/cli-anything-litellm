# Changelog

## [0.20.0] — 2026-12-26

Routers could be read but not steered: `router show` tells you what the load
balancer holds, every failure class has a verb for its fallback lists — but the
one knob most operators actually tune, *how* a deployment is picked, had no
write. The proxy has the endpoint (`POST /router/settings`, the Admin UI's
Router Settings form) and `GET /router/settings` (already read by
`router show`, `fallbacks list` and `drift`) volunteers the ownership
information an idempotent write needs. Now:

- **`router set <strategy>`** — change the routing strategy in the proxy's DB
  row, applied on the answering worker immediately and surviving restarts:
  `simple-shuffle` (default — weighted by `rpm` / `max_parallel_requests`
  where set), `least-busy`, `usage-based-routing-v2` (lowest spend per
  remaining RPM this minute), `usage-based-routing`, `latency-based-routing`,
  `cost-based-routing`, `tag-based-routing`.
- **Refused before the proxy, each client-side:** an unknown strategy (with all
  seven names in the message — no roundtrip spent on a name the proxy would
  reject), a strategy config.yaml owns (`router_settings.routing_strategy`:
  the same ownership rule as the fallback lists — a DB value behind the config
  is ignored and never applied, so edit the config and redeploy instead), and
  a set of something already live (`nothing to change`). Non-destructive —
  no `--yes`; `--dry-run` prints the exact `POST /router/settings` body.
- Tests: 6 unit tests (`tests/test_core.py` for `core/router.py`: the
  seven-name catalogue, the one-field body, whitespace-tolerant validation,
  config-ownership on the field's own `source` entry, `current` envelope
  handling) and 7 e2e/workflow tests (`tests/test_full_e2e.py`: pinned dry-run
  body, posted call with the `simple-shuffle → least-busy` summary, `--json`,
  the three refusals — unknown calling neither GET nor POST — and the
  set-then-`router show` workflow).
- Docs: README (Routing-resilience bullet + examples), TEST.md (new coverage
  section), SKILL.md both copies (command-map row, config-owner trap),
  CHANGELOG.

No existing command changed behaviour; `router set` reuses the
`GET /router/settings` read `router show` and `fallbacks` already run.

## [0.19.0] — 2026-12-16

DB-only deployments were one-way before this release: the shell could `models
add` one, pause it (`models block` / `models unblock`) and `models delete` it —
but nothing could *fix* one. A replica pointed at a dead backend, running the
wrong provider string or carrying the wrong context limit could only be
repainted the hard way: `models delete` + `models add`, which mints a fresh
deployment id, drops the block state and loses the row's history — while every
other replica of the group keeps serving, the router may have already been
steering traffic to the broken one. The proxy has had the endpoint for this the
whole time — `POST /model/update`, the Admin UI's deployment-edit form. Now:

- **`models update <deployment-id>`** — change one DB deployment in place:
  `--model` (provider string), `--api-base`, `--api-key` (as
  `os.environ/NAME`), `--mode` and `--max-input-tokens` — the same edit axes
  as `models add`. No `--yes` gate: the change is non-destructive and the
  command says exactly what changed (`updated node-2 (qwen): changed
  api_base`).
- **The body carries the edits only.** `/model/update` merges the request over
  the stored row — the params and info keys you send change, everything else
  stays. So the CLI sends only what differs (split between `litellm_params`
  and `model_info` like the endpoint reads it), and the masked values the live
  API never returns (`api_key`, `extra_body`'s tokens — the same masking
  `drift` documents) are never clobbered by a re-send of stale data. The same
  discipline lets `--dry-run` show exactly the request the proxy will get.
- **Every refusal, before the proxy is touched:** a model group name (refused
  with its deployment ids — DB-deployment operations are per-id on purpose, as
  with block), a config.yaml deployment (`the proxy edits only DB deployments
  (change the config and redeploy instead)`), an unknown id (pointed at
  `models list --deployments`), an empty flag value (`--api-base=`), and a
  call that would change nothing (`nothing to update`).
- Tests: 8 unit tests (`tests/test_core.py` for `models.update_request`:
  edits-only body, info edits in `model_info`, one change each, rest-of-row
  never re-sent, no-change → None, empty-value refusal) and 9 e2e/workflow
  tests (`tests/test_full_e2e.py`: pinned dry-run body, posted call, `--json`,
  all five refusals, and the repair workflow — a dead backend re-pointed with
  the same id visible in `models list --deployments`, no delete fired).
- Docs: README (Manage bullet + example), TEST.md (new coverage section),
  SKILL.md both copies (command-map row, DB-only-models trap).

No existing command changed behaviour beyond `models block`'s config-owned
refusal message, which is now verb-agnostic ("the proxy edits only DB
deployments") because update shares the resolver.

## [0.18.0] — 2026-12-07

`drift`, `fleet diff` and `lint` tell you that something changed. Nothing
could tell you *who changed it, when, or from what* — the proxy's own record
of exactly that sat unread on `GET /audit/logs` (the Admin UI's Audit Logs
tab; `litellm/proxy/management_endpoints/audit_logs_endpoints.py`). When a
budget moved, a key's rate limit was touched or a team lost a member through
the Admin UI or the API, the trail existed but the shell had to fall back to
poking the database directly, or the Admin UI. Now:

- **`audit list`** — the mutations the proxy recorded, newest first: when,
  action (`create`/`update`/`delete`), *what* kind of object changed
  (`LiteLLM_VerificationTokenTable` is read as `key`, and so on for team,
  user, team member, customer, budget, model, mcp server, callback — unknown
  tables, e.g. a plugin's own model, keep the row's own name), the object's
  row id, and the account that changed it. Filters map straight onto the
  route — `--action`, `--table` (`key`… or the Prisma model name; anything
  else is refused before the proxy sees a filter that could match nothing),
  `--object-id`, and `--days` becomes the route's `start_date` — plus
  `--page`/`--page-size` clamped to the endpoint's bounds. `--json` carries
  the totals (`total`, pages, page) and the rows.
- **`audit show <object_id>`** — one object's history: every recorded change
  that touched its row id, plus the state either side of the newest change.
  There is no get-one route on the proxy, so this is the same list with the
  `object_id` filter — the ids are in `audit list`. The `before`/`after`
  state comes from the JSON-string `object_diff` column, parsed both ways it
  is written: `{"before": …, "after": …}` where audit logging recorded a
  diff, or the object whole — then `after` is the state the change moved to
  and `before` stays empty *with a note*, instead of being invented (the log
  does not keep it). An `audit show` with nothing to say — audit logging off
  in the proxy, or retention expired — is an error message explaining that,
  not an empty table.
- **Secrets**: the diff and the `request_metadata` column can quote what was
  stored — a key row carries `secret_key` next to `key_alias`, a callback row
  its env vars. Values under credential-named keys are masked whole at any
  depth (an `os.environ/NAME` reference stays — it names a variable, not a
  secret), any `sk-…` token inside a string is masked in place, and
  `changed_by_api_key` is never exported at all. Both outputs, human and
  `--json`, carry no key material (pinned by tests against the fixtures).
- Implementation notes: the envelope is read tolerantly (`results`, `data`,
  a bare list; a missing total falls back to the rows returned); rows
  tolerate both `table` and `table_name` field names and ISO/epoch
  timestamps; the commands are read-only and follow the house patterns
  (`--json` via the global flag, `ApiError` surfaced as the status and
  LiteLLM's own text). New `core/audit.py`, 29 tests (18 unit, 11
  e2e/workflow), docs in README, TEST.md and SKILL.md.

Why `--days` exists at all: the audit log is written asynchronously (like
the spend log) and kept only as long as the proxy's retention — a filter the
route cannot honour would silently return a different picture than the one
you think you asked for.


## [0.17.1] — 2026-11-27

CI fix (Security Scan); no CLI behaviour change. The 2026-11-25 06:00 UTC run
failed four jobs on main — Semgrep/Dependency Audit/Bandit at their SARIF
upload steps and Findings Summary at the issue update — inside one 90-second
window when GitHub's own API was erroring fleet-wide: `gh issue edit` died with
a transient GraphQL "Something went wrong while executing your query", all
three `upload-sarif` steps died silently mid-upload, and runs either side on
identical code passed. The pipeline had no tolerance for that; now it does.

- `publish_findings.py` retries transient GitHub failures ("Something went
  wrong", 5xx, timeouts, connection resets) with escalating backoff before
  reporting failure; permanent errors (404/422/auth) are never retried, so a
  genuinely broken publish still fails the job loudly.
- New composite action `.github/actions/upload-sarif-with-retry` wraps all
  three `github/codeql-action/upload-sarif@v4` steps (bandit, semgrep,
  pip-audit) with up to three attempts and a wait between them. Three failed
  attempts in a row still fail the job — a persistent outage stays red.
- The bandit job's inline JSON→SARIF converter is replaced by the reviewed
  `.github/scripts/bandit_to_sarif.py`: a bandit crash no longer turns the
  conversion into `FileNotFoundError` — the script emits valid empty SARIF,
  exactly like the pip-audit converter it was extracted alongside.
- Regression tests pin the behaviour, not the source: transient failure healed,
  persistent transient exhausted then failed, permanent failure not retried,
  and both converters emitting valid SARIF on a missing report.


## [0.17.0] — 2026-11-24

`logs list` and `logs summary` read the paged log route (`/spend/logs/v2`),
which deliberately leaves out the `request`/`response` columns — the heavy
payload fields that OOM-killed the old unpaged route. But that means the
CLI could say *this* request cost $0.0005 and took 2s, and never *what it
actually sent, what came back, or how the call ended*. The proxy serves
exactly that, one request at a time, on `GET /spend/log/{request_id}` — the
columns the Admin UI's request drawer reads. Now:

- **`logs get <request_id>`** — one request, whole trace: the `logs list`
  row (caller, tokens, spend, latency, cache) plus what the listing leaves
  out — the end time, the call's recorded status, and the parsed
  request/response payloads. Secrets in the payloads are masked before they
  are printed: auth headers and every credential-named field (at any depth)
  go out as `****` (an `os.environ/NAME` reference is kept — it names a
  variable, not a secret), and any `sk-…` token seen in a payload string is
  masked in place. `--no-payload` prints the summary fields only.
- The row shapes vary across proxy versions, so the answer is unwrapped
  tolerantly (bare row, `{"result": …}` / `{"log": …}` / `{"data": …}`, or a
  one-element list), payloads arrive as JSON *strings* and are parsed (an
  unparsable one stays as text — tokens scrubbed), and timestamps keep the
  listing's tolerance (ISO-8601 or epoch seconds). A request the proxy never
  logged is a 404 turned into a pointer at `logs list` (the log is written
  asynchronously, and only kept for a while), not a stack trace.
- The request id is quoted into the path segment (a proxy that would route
  `…/log/a/b` elsewhere cannot be tripped by a `chatcmpl/a b` id), and an
  empty id is refused before the proxy is called.
- 9 unit tests (`test_core.py`: the path quoting, every unwrap shape, the
  payload parsing and each redaction rule, the bare-`key`-names-are-not-
  secrets line that keeps `key_alias` readable) and 7 e2e/workflow tests
  (`test_full_e2e.py`: the pinned `/spend/log/<id>` path, the quoted weird
  id, table and `--json` output with no secret in either, `--no-payload`,
  the 404-as-message, and the drill-down workflow — a row in `logs list`
  becomes a full trace with the same request id, caller and hashes still
  hidden). 506 passed, 94.91% coverage, `ruff check` / `ruff format
  --check` clean.

## [0.16.0] — 2026-11-16

The Usage tab is more than money. `usage report` asked the proxy's
`/global/spend/report` — the DB aggregation behind the Admin UI's spend
charts — but the rest of that tab's data (who actually used the proxy, which
models are carrying the traffic, what is failing, how slow answers are) and
its spend forecast had no surface: every one of those questions meant the raw
log download or the Admin UI. The proxy exposes them server-side on
`POST /global/activity/*` and `POST /global/predict/spend/fixed_duration`;
now (in `core/usage.py`, sharing the report's window builder and shape
tolerance):

- **`usage activity`** — the traffic, failure and latency views over the
  window:
  - `--by user` (default): `/global/activity/daily_active_users_and_spend` —
    daily active end users with each day's spend alongside.
  - `--by model`: `/global/activity/model` — request volume per model; the
    day's `value` dict (model → requests) is split client-side into one row
    per model per day, the way `spend --by tag` splits a day's tags.
  - `--by exception` / `--by latency`: `/global/activity/exceptions/<group>`
    and `/global/activity/latency/<group>` — what broke (exceptions by type)
    and the p50/p95/p99 latency, which the proxy records per model group.
    These require `--model`, refused before the proxy is called; group names
    with `/` are URL-quoted into the path segment.
- **`usage predict`** — `/global/predict/spend/fixed_duration`: forecasts
  what the *next* window of the same length will cost from what this window
  spent. Capacity and budget decisions without waiting for the invoice.
- All three commands share the report's `--days` / `--start`/`--end` window
  (validated before the proxy, same inclusive range `spend` uses), and every
  output takes `--json` (`window`, `by`/`model`, rows, the endpoint's
  `metadata` envelope when the proxy sends one).
- Row shapes vary across proxy versions, so normalization is tolerant the
  way every reader here is: the user count may arrive as
  `num_daily_active_users`, `active_users` or a scalar `value`; dict `value`
  rows expand, a `None` model key is the day total `(all)`; latency metrics
  flatten onto the day row; junk rows are dropped; dates cut to YYYY-MM-DD;
  newest day first. A differing live shape is a fixture and a
  normalize-tweak, not a crash.
- 13 unit tests (`test_core.py`: paths, escaping, the `--model` requirement,
  envelopes, every normalization and the forecast fields) and 8
  e2e/workflow tests (`test_full_e2e.py`: endpoint and body pinning, table
  and `--json` output, the shared-window workflow — report, activity and
  predict are asked about the same `--days` window). 489 passed, 94.9%
  coverage, `ruff check` / `ruff format --check` clean.

## [0.15.0] — 2026-11-09

The logging callbacks: from a line in readiness to running them.

The CLI saw the proxy's observability integrations only as the `callbacks`
list in `status`/`health` readiness output — which integrations actually log
(or bill) every request (Langfuse, OpenTelemetry, S3, Datadog, Langsmith,
Lago, a custom HTTP endpoint…), where each one is configured from, what
variables it carries, and how to add or stop one, all needed the Admin UI or
a `curl` against the config endpoints. The mutations are admin-only and write
only the DB store (they need a connected DB), and `success_callback` is the
one `litellm_settings` key the proxy *adds to* rather than replaces. Now
(shapes from v1.106.3, `litellm/proxy/management_endpoints/callback_management_endpoints.py`
and `proxy_server.py`'s `get_config` / `update_config` / `delete_callback`):

- **`callbacks list`** (`GET /callbacks/list`): what is *active on this worker
  right now* — the `CallbacksByType` view as one row per callback per event
  type (success, failure, success_and_failure). Scalar members (older
  proxies), missing lists and `None` tolerated; it includes internal loggers
  (spend tracking, alerting) nobody configured and that cannot be deleted.
  Alias folding (`opentelemetry`→`otel`, `s3_v2`→`s3`, `aws_sqs`→`sqs`,
  `custom_callback_api`→`generic_api`) so a callback configured under one
  spelling never looks like two callbacks.
- **`callbacks config`** (`GET /get/config/callbacks`): the stored view — one
  row per configured callback: its event type, where it comes from (`stored`,
  or `runtime` for `read_only` rows: the runtime loggers the delete endpoint
  cannot reach) and its environment variables with every credential-named
  value masked, whatever role the key carries (the proxy hands real values to
  an admin key and its own `REDACTED` to a non-admin one; both pass through
  the same mask, idempotently). `--alerts` adds the Slack/email/Teams
  alerting destinations (the webhook URL masked); `--json` adds `available`,
  the catalogue of callbacks the Admin UI can add and the variables each
  expects — what `callbacks add` works from.
- **`callbacks add <name>`** (`POST /config/update`): DB-stored, survives
  restarts. The CLI sends only `litellm_settings.success_callback` — the
  proxy unions it over the stored list and dedupes, so callbacks already
  logging keep logging; any other `litellm_settings` key in the body would be
  *replaced* by the request's value, so the CLI sends none. `--env
  K=value` (repeatable) rides as the `environment_variables` section, which
  the proxy encrypts at rest; a value that names a credential must be an
  `os.environ/NAME` ref — a literal is refused before anything is sent.
  `--dry-run` prints the exact body with resolved secrets shown as `****`
  (plain non-secret values are not masked — they are needed for checking).
  Refused client-side, before the proxy, when a callback of the name is
  already configured (the stored view is the measure), when the name matches
  a read-only runtime logger, or when the name is blank.
- **`callbacks delete <name>`** (`POST /config/callback/delete`, body
  `{"callback_name": …}` lower-cased, as the endpoint looks names up):
  removes only from the stored `success_callback` list — a runtime
  (`read_only`) row, a failure / success_and_failure callback or an unknown
  name is refused client-side with the reason, which the endpoint's bare 404
  does not say. Keys and requests keep working; only logging stops.
  `--yes`-gated off a TTY, dry-runnable.

Both mutations are refused by the proxy itself (HTTP 400 with a
`resolution` in the error detail) when config.yaml owns the key — the DB row
would never win over the file at the next restart; this CLI surfaces the
resolution rather than repeating the call.

### The stored view is the view of record

`callbacks config` drives every mutation check: the add's
"already configured" refusal, the delete's exact row and refusal reasons,
and, after a delete, both the stored view and the active list agreeing the
callback is gone.

The mutating bodies were not run live (admin-only with the DB required);
their shapes come from the proxy's config endpoints, and the fixtures
(`tests/callback_fixtures.py`) cite what each call is modelled on. As ever
with a proxy whose shape differs, capture the shape into a test before
changing code.

## [0.14.0] — 2026-10-31

The tag table: from a free label on a key to a charged, capped chargeback unit.

Tags started as free labels the CLI put on keys (`keys generate --tags`) and
billed with `spend --by tag` — but the proxy keeps a *table* of tags too
(LiteLLM's Tag Management, `/tag/*`), and that half was invisible here: a tag
could not be given a budget, a description, its allowed models or its key list
from the shell. The tag's budget is also the one cap that survives the feature
riding several keys — the proxy applies it to every request that carries the
tag — which `keys generate --budget-id` could only give to one key at a time.
Now:

- **`tags list`** (`GET /tag/list`): the tag table — name, description, keys,
  models, `budget_id`. The endpoint returns its rows in more than one envelope
  (a bare list, `{"tags": [...]}`, `{"data": [...]}`) and its items as table
  rows or plain tag-name strings for config-declared names; every reader
  tolerates both, as the other list commands do.
- **`tags update <tag>`** (`POST /tag/update`): sets the row —
  `--description`, `--models`, `--keys`, `--budget-id`. The endpoint replaces
  the whole row and is an **upsert** (there is no `/tag/create`), so the CLI
  merges the current row's fields in and each flag overrides, exactly the way
  `keys update` handles `/key/update`; updating a name not in the table
  creates its row, and the human output says so. Run with `--dry-run` first;
  dry-run prints the merged body, which is where "replaces the whole row" can
  be checked against reality before it runs.
- **`tags delete <tag>`** (`POST /tag/delete`, body `{"tags": [...]}` — the
  plural is the family's own inconsistency; update is single): strips the tag
  from every key and team riding it and deletes the row, deleting no key.
  Refused when no live tag matches (`tags list` first), and `--yes`-gated off
  a TTY, dry-runnable.

### Chargeback, closed loop

`keys generate --tags feat-x` → `tags update feat-x --budget-id eng-2026` (one
cap, enforced by the proxy, for every request carrying `feat-x` across all the
keys riding it) → `spend --by tag` (the bill) → `logs list --tag feat-x` (the
drill-down). Each step is its own command; this release adds the one step that
was only in the Admin UI.

The mutating bodies were not run live; their shapes come from the proxy's tag
management routes, and the fixtures cite what each call is modelled on. As
ever with a proxy whose shape differs, capture the shape into a test before
changing code.

## [0.13.0] — 2026-10-25

The response cache: from one word of health to running it.

The CLI reported the response cache as a single field in `status`
(`cache_ping`, from `GET /cache/ping`) and nothing else. A house proxy
with an opt-in Redis response cache could not be inspected, changed or
flushed from the shell. Answering "why is this client seeing an old
answer" meant the Admin UI, a Redis shell and a `curl` against the
proxy. Now (shapes from v1.106.3, `litellm/proxy/caching_routes.py` and
`litellm/proxy/management_endpoints/cache_settings_endpoints.py`):

- **`cache ping`** (`GET /cache/ping`): alive, what cache, and the cache's
  own parameters, masked. For a redis cache the proxy also writes a test
  entry, so this is a write-and-read check, not a pure read. Exit 2 when the
  cache is down or absent (the proxy's 503).
- **`cache info`** (`GET /cache/redis/info`): the Redis under the cache —
  memory against maxmemory and its policy, hit rate, evictions, expired
  keys, total keys over every `dbN`, connected clients. `--json` keeps the
  full INFO dict and the client list. `num_clients` of -1 (CLIENT LIST
  restricted, common on managed Redis) is flagged, not hidden.
- **`cache settings`** (`GET /cache/settings`): the settings the proxy would
  re-save — the DB row decrypted and overlaid with the REDIS_* environment,
  url precedence applied, the derived topology (node, cluster, sentinel),
  credentials as `***REDACTED***`.
- **`cache settings test --set k=v …`** (`POST /cache/settings/test`):
  connects with the merged settings and reports success or failure. It never
  saves. Exit 2 on failure.
- **`cache settings update --set k=v …`** (`POST /cache/settings`): replaces
  the stored settings with the effective ones plus your changes, and
  re-initialises the cache on the answering worker. The endpoint REPLACES
  the whole map, so the CLI sends every field the proxy reports, with the
  redaction markers the proxy maps back to stored secrets. Needs a DB and
  `STORE_MODEL_IN_DB`.
- **`cache delete <key>…`** (`POST /cache/delete`): drop specific cached
  responses by the `x-litellm-cache-key` header a response carries. A
  stale answer goes; the next request re-hits its backend.
- **`cache flushall`** (`POST /cache/flushall`): drop every cached response.

Both mutations are `--yes`-gated off a TTY and dry-runnable.

### Security
- Cache credentials never ride argv. `--set password=…`, `--set
  sentinel_password=…` and a url carrying userinfo are refused unless they are
  `os.environ/NAME` references, which the redis client resolves at connect time.
  A literal secret never reaches the proxy's DB, shell history or this CLI's output.
- Output is redacted harder than the proxy's own mask. The proxy keeps four
  real characters of a credential; the CLI masks secret-named values fully and
  cuts urls to their origin.
- The anti-replay rule is named before the save. A change of connection target
  without a new credential makes the proxy DROP the stored credential rather
  than replay it at the new target. The CLI lists what will drop, in
  `dropped_credentials`, and warns in human output.

### Guardrails for the operator
- `cache settings update` refuses to carry over a connection target that is not
  the live cache's. `GET /cache/settings` is the DB row plus REDIS_* env, and on
  a proxy whose REDIS_* names the usage store while config.yaml points the cache
  elsewhere it reports the usage store (seen live on the house proxy). Saving it
  would move cached answers onto the counters' Redis and pin that over the
  config at every restart. The CLI pings the live cache to compare; `--set
  host=…` (a deliberate target) or `--yes` proceeds. `cache settings` warns.
- `cache settings update` over empty reported settings (no DB row, no REDIS_*
  env) is refused without `--yes`. The cache is configured in config.yaml, and
  once a DB row exists it beats config.yaml at every restart
  (`init_cache_settings_in_db`), so the save would pin a partial row over the
  config's cache.

Verified live with an admin key (read-only): `cache ping`, `cache info` and
`cache settings` against the house proxy (v1.106.3), which is how the
settings-vs-live mismatch above was found. The mutating routes (`settings
test/update`, `delete`, `flushall`) were not run live; their shapes come from
the v1.106.3 source, cited per fixture in `tests/cache_fixtures.py`.

Core: `core/cache.py`. Tests: `tests/test_cache.py` (60: core units, the
commands over the mocked proxy, three workflows, the installed command via
`_resolve_cli`), with fixtures in `tests/cache_fixtures.py`. Docs: README,
`TEST.md`, `CLAUDE.md` and the SKILL (both copies). (v0.13.0: 434 tests, 94%
coverage; `core/cache.py` 100%.)

## [0.12.0] — 2026-10-25

Routing resilience: fallbacks, paused deployments and recorded health.

When a backend misbehaves, an operator wants three things: to see it without
sending every backend a paid request, to take the bad replica out of rotation
without deleting it, and to know the group will fail over to something else.
The CLI could only run `health` (a real completion to every deployment) and
`models delete`. It had no command for fallbacks at all, and `drift` ignored
them, so a fallback rule added through the API or the Admin UI lived in the
database and never showed up anywhere. Now (shapes from v1.106.3):

- **`fallbacks list [--model M] [--type T]`**: every rule in the three lists
  (`general`, `context_window`, `content_policy`), from `GET /router/settings`,
  with who owns it (`SRC=config|db`).
- **`fallbacks show <model> [--type T]`**: the chain the router would actually
  use: the model's own rule, then a provider-prefixed or stripped match, then
  the `*` catch-all. It asks `GET /fallback/{model}` only when it can. That
  route 404s (`{"detail": "Not Found"}`) for **every name containing `/`**,
  escaped or not, because the `{model}` path parameter doesn't match a slash,
  and most groups on a typical estate have one (`ollama-cloud/glm-5.2`). For
  those, and on any 404, the chain is resolved locally from
  `GET /router/settings` the same way (`resolved_by: router_settings`, with
  `match`, and a `note` where the result depends on LiteLLM's provider list).
  A 404 is never reported as "(none)".
- **`fallbacks set <model> --to a,b [--type T]`** (`POST /fallback`): every
  name is checked against the live model groups first. The output names the
  chain it replaced.
  **`fallbacks delete <model> --yes`** (`DELETE /fallback/{model}`): the output
  says whether a `*` rule still covers the model. For a name containing `/`
  the route can't be reached, so `delete` refuses (exit 1, nothing sent) and
  names the alternatives: rewrite the DB list through the Admin UI router
  settings or `POST /config/update`, or edit config.yaml if it owns the list.
  A route-level 404 is never reported as a deletion.
  Both refuse a list that config.yaml sets. The config owns those lists
  (`config_ownership_message`, `config_resolvers/settings_store.py`), so the
  proxy would change only the worker that answered, keep reporting the config
  value, and lose the change on restart.
- **`fallbacks test <model> [--type T]`**: takes the chain the same way as
  `show` (so slash-named groups work), then fails the primary on purpose with
  the router's own `mock_testing_*fallbacks` flag
  (`Router._handle_mock_testing_fallbacks`) and reports which group served,
  from the `x-litellm-model-id` header. Verdicts are `failed_over` (exit 0),
  or `chain_failed`, `not_triggered` or `unknown` (exit 2). It is one real
  completion, logged and billed. 401/403 stay errors.
- **`models block <id>` / `models unblock <id>`** (`POST /model/block|unblock`,
  `_set_model_blocked_status`): pauses one DB deployment, which stays in place
  but gets no traffic. A group name is refused, because pausing every replica
  is an outage. Config deployments are refused too: the proxy answers 400 for
  them. `block` is `--yes`-gated and its confirmation says how many replicas
  keep serving, or that this is the last one. Both are idempotent.
  `models list` gains a PAUSED column (`blocked` / `blocked_replicas` in
  `--json`).
- **`health latest [--unhealthy]`**: the last recorded status of every
  deployment (`GET /health/latest`). No backend is called. Rows are joined to
  the live deployments: `gone` (the row outlived its deployment), `blocked`,
  and `unknown` for a deployment never checked. Exit 2 when a live, unpaused
  deployment is unhealthy. In table output, multi-line upstream errors (a
  provider's JSON body, for instance) are collapsed to one line before they're
  cut; `--json` keeps the full masked text.
- **`health history [--model M] [--status S] [--limit ≤1000] [--offset N]`**
  (`GET /health/history`): recorded checks, newest first. Background checks
  record only status changes (`save_background_health_checks_to_db`), so this
  is the "when did it go down" log. A limit outside 1..1000 is refused before
  the proxy is called.
- **`drift` and `fleet diff` compare fallback chains**, rule by rule (the
  order of rules doesn't matter, the order within a chain does). A rule that
  exists only on the live side, the kind `POST /fallback` writes, counts as
  drift. Before this, fallbacks were not compared at all. `router show` now
  includes the three lists.

`health` is now a group. Plain `health [--model M]` is unchanged and still
sends real requests.

### Security
- Health errors (`error_message`) are upstream exception text, which can quote
  a backend URL carrying a key or echo part of an API key. Every health and
  `fallbacks test` output cuts URLs to their origin and masks key-shaped
  tokens. `/model/block|unblock` reply with the DB row, `litellm_params`
  included; the CLI prints only id, group, blocked and the replica count.

### Fixed (docs)
- The SKILL listed `teams unblock` as `--yes`-gated (it is not), and its "Wide
  windows do not download" trap had drifted below the policy-file section.

Core: `core/fallbacks.py`, `core/health.py`. `core/models.py` gains
`is_blocked` / `serving_replicas` / `resolve_deployment`, `core/drift.py`
compares fallback chains, and `core/backend.py` can return response headers
(`response_headers=`). Tests: `tests/test_resilience.py` (core units, the CLI
over the mocked proxy, drift/fleet, two workflows, the installed command via
`_resolve_cli`), with fixtures in `tests/resilience_fixtures.py`, each citing
the v1.106.3 function it reproduces. Docs: README, `TEST.md`, `CLAUDE.md` and
the SKILL (both copies). (v0.12.0: 374 tests, 94% coverage.)

## [0.11.0] — 2026-10-25

Guardrails: from "which ones are loaded" to managing, testing and measuring them.

The CLI could only list config.yaml guardrails (`GET /guardrails/list`, which
is also what `drift` compares). Guardrails added through the Admin UI live in
the database and were invisible. Nothing could test a guardrail or show how
often it blocks, and adding, retuning or retiring one, or reviewing a team's
submission, meant the UI. Now (shapes from v1.106.3,
`litellm/proxy/guardrails/guardrail_endpoints.py` and `usage_endpoints.py`):

- **`guardrails list --all`** — config and DB guardrails (`/v2/guardrails/list`)
  with `SRC=config|db`, integration, mode, `default_on` and id. Plain
  `guardrails list` is unchanged.
- **`guardrails info <id|name>`** — one guardrail, redacted.
- **`guardrails test <name> [--text T | stdin]`** — runs one guardrail on a
  text (`POST /guardrails/apply_guardrail`): `passed`, `modified` (prints the
  rewrite, e.g. masked PII) or `blocked` (exit 3). 401/403/404 and 5xx stay
  errors, never "blocked".
- **`guardrails usage [<name>] [--days N | --start --end]`** — evaluated /
  blocked / fail rate / trend per guardrail from the proxy's daily metrics
  tables (no spend-log download); with a name, its daily series. Exit 2 when
  any guardrail is `critical` (>15% blocked, the proxy's own threshold).
  Windows over 366 days are refused before the proxy is called.
- **`guardrails logs <name> [--action …] [--limit ≤100] [--page]`** — the
  requests one guardrail judged, paged server-side through the guardrail
  index. Prompt and response snippets only with `--snippets`.
- **`guardrails add` / `update` / `delete`** — `POST /guardrails`,
  `PATCH /guardrails/{id}`, `DELETE /guardrails/{id}`. Update sends only the
  flags given and never PUTs, because every read is masked and a
  read-modify-PUT would write the masked `api_key` back. `default_on` goes
  inside `litellm_params`, the only place `PatchGuardrailRequest` reads it.
  `mode` and the integration are refused for update (PATCH ignores them).
  Config guardrails are refused. `delete` is `--yes`-gated and names the keys
  whose metadata still lists the guardrail.
- **`guardrails submissions` / `approve` / `reject`** — the team registration
  queue. `approve` loads a team-supplied guardrail into the live proxy, so
  it is `--yes`-gated.

### Security
- Guardrail params are redacted harder than the proxy does. Its
  `get_masked_values` keeps four real characters of a key; the CLI masks
  secret-named values completely and cuts `api_base` (which can carry a
  token in its query) to its origin. `--api-key` and secret-named `--param`
  values must be `os.environ/NAME`, so a literal key never reaches the DB,
  argv history or the output. `create_guardrail` echoes the unmasked request
  back, and that echo is redacted too.

### Fixed
- `mcp access` showed `(inherited)` for every key without an MCP grant of its
  own (reviewer follow-up from 0.10.0). A key with no team, no organisation
  and no admin owner is default-deny on the gateway: `initialize` answers
  403 "The key has no MCP servers granted"
  (`_raise_if_initialize_grants_no_mcp_servers`,
  `proxy/_experimental/mcp_server/operations.py`). Such keys now show
  `(none)` (`reaches: []`, or just the `allow_all_keys` servers). The
  `(inherited: team:…, org:…, role:…)` label, and the new `inherits_from`
  field in `--json`, appear only where `get_mcp_server_access` /
  `admin_view_unscoped` (`…/mcp_server/auth/user_api_key_auth_mcp.py`) could
  actually grant servers. Owner roles come from the user list. If that list
  can't be read, no admin role is assumed.
- `users list` (and everything that resolves users: `users info/update/delete`,
  `teams member-add`, and now `mcp access`) called `/user/get_users`, which
  v1.106.3 does not serve (404 on the live proxy). It now falls back to
  `GET /user/list` (`get_users` in `internal_user_endpoints.py`, `page_size`
  ≤ 100).

Core: `core/guardrails.py`; `core/backend.py` gains `patch`;
`core/mcp.py` gains `inherit_sources` / `reach_label`. Tests:
`tests/test_guardrails.py` (42: core units, CLI over the mocked proxy, two
workflows) with fixtures in `tests/guardrail_fixtures.py`, each citing the
v1.106.3 function it reproduces; `tests/test_mcp.py` +6 (the default-deny
pin, allow_all_keys, admin/org inheritance, unreadable users, the label
helpers, the `/user/list` fallback). Docs: README, `TEST.md`, `CLAUDE.md` and
the SKILL (both copies). (v0.11.0: 310 tests, 92% coverage.)

## [0.10.0] — 2026-10-25

The MCP gateway: the proxy's other half, from the shell.

A LiteLLM proxy fronts MCP servers the way it fronts model deployments: one
MCP endpoint, every server's tools behind it as `<server>-<tool>`, access
decided per key by `object_permission` (`mcp_access_groups`,
`mcp_servers`). The CLI covered models, keys, spend and drift but not one
`/v1/mcp/*` route, so "is the grafana MCP server up", "which keys lose those
tools if it is not", "grant this key the home group" and "add a server"
meant the Admin UI or hand-written curl. Now (shapes from v1.106.3,
`litellm/proxy/management_endpoints/mcp_management_endpoints.py`):

- **`mcp list [--health]`** — every server: name (the tool prefix), source
  (`config` from config.yaml, read-only through the API, or `db`),
  transport, auth type, URL origin, access groups, health on request.
- **`mcp health [SERVER...]`** — `GET /v1/mcp/server/health`; exit 2 when
  any server is unhealthy, unhealthy ones listed first.
- **`mcp info <id|alias|name>`** — the full record (the proxy health-checks
  it live), redacted.
- **`mcp tools [--server S]`** — the tools the calling key sees, attributed
  to servers, with the servers' read-only/destructive hints.
- **`mcp groups`** — each access group and its servers, plus servers open to
  every key (`allow_all_keys`).
- **`mcp access [--server S] [--team T]`** — which keys reach which servers
  through their own grant (groups ∪ named servers ∪ `allow_all_keys`); keys
  with no grant of their own are shown as inherited, not guessed.
- **`mcp add` / `mcp update` / `mcp delete`** — DB servers via
  `POST|PUT /v1/mcp/server` and `DELETE /v1/mcp/server/{id}`. `add` defaults
  `--transport http` (the proxy defaults to `sse`), refuses stdio (it runs a
  process on the proxy host) and names with `-` (the tool separator) before
  the proxy does. `update` sends only the flags given: the endpoint is a
  partial update where a null clears a field. Config servers are refused
  with a pointer to the config. `delete` is `--yes`-gated and names the keys
  still holding an explicit grant to the deleted id (the proxy leaves them).
- **`mcp sessions` / `mcp sessions-close --user U|--prefix P`** — live
  stateful gateway sessions, per worker process; closing is `--yes`-gated.
- **`keys generate|update --mcp-groups g1,g2 --mcp-servers s1`** — set a
  key's MCP grant (`none` = the proxy's opt-out sentinel). Groups are
  checked against `/v1/mcp/access_groups` and server refs resolved to ids
  before the proxy is called. The proxy merges `object_permission` per field,
  so the key's other grants survive. `keys list --json` rows gain `mcp`.

### Security
- MCP server records carry upstream secrets outside `credentials`: in the
  URL (path or query), `static_headers`, `env`/`env_vars` and stdio `args`.
  Every MCP output cuts URLs to their origin, masks header/env values, and
  lists credential fields by name only. MCP credentials have no
  `os.environ/` indirection on the proxy, so `--auth-value-env VAR` reads the
  secret from the CLI's environment rather than argv, and `--dry-run`
  prints it masked.

### Fixed
- `keys rotate` dropped the key's `object_permission` — its MCP servers and
  access groups, vector stores and agents — so the replacement key silently
  lost every one of those grants. It now copies the grant (not the old key's
  permission row id, which would make the two keys share one row).
- `spend`, `logs list` and `logs summary` now page through `/spend/logs/v2` (100 rows a page,
  without prompt and response columns). The unpaged `/spend/logs?summarize=false` loaded every
  row, prompts included, into the proxy: a 3-day window OOM-killed both pods of a 2Gi v1.106.3
  proxy. It also truncates silently to its newest rows, so long-window totals could be short.
  It remains only as the fallback when a proxy has no v2 route (404).
- `spend --by key` and `logs` named the master key's own calls `(unknown litellm_pr…)`.
  Newer proxies (seen on v1.106.3) log them under the literal `litellm_proxy_master_key`
  instead of the key's sha256, so both names now map to `(master key)`.
- Log timestamps were off by the local UTC offset outside UTC (an hour on BST). The proxy
  writes `startTime` as naive UTC, which `astimezone()` read as local time.

Core: `core/mcp.py`; `core/backend.py` gains `put` and `delete`. Tests:
`tests/test_mcp.py` (69: core units, CLI over the mocked proxy, two
workflows, the installed command via `_resolve_cli`) with fixtures in `tests/mcp_fixtures.py`, each citing the
v1.106.3 function whose response it reproduces (the server row also checked
against a live v1.106.3 proxy). Docs: README, `TEST.md`, `CLAUDE.md` and the
SKILL (both copies). (v0.10.0: 262 tests, 90.3% coverage.)

## [0.9.0] — 2026-10-24

Server-side spend reports: the wide-window money view the CLI could not carry.

Until now every spend number came from the same trick — download the raw
`/spend/logs` rows in the window and aggregate them client-side (`spend`,
`logs summary`). Exact and shape-tolerant, but a 90-day window on a busy
proxy means moving thousands of rows to produce a few numbers, and there was
no per-day picture at all. The proxy has always kept that log in its database
and aggregated it server-side — the numbers behind the Admin UI's usage
charts — and ships an endpoint for reading them: `/global/spend/report`
with `group_by=team|api_key|model|customer`. The CLI never exposed it. Now:

- **`usage report [--by day|team|api_key|model|customer] [--days N]`**
  (default `--by day`) — spend and token totals per day (or per
  team / key / model / end user) over the window, one small response
  instead of a log download.
- **`--start YYYY-MM-DD --end YYYY-MM-DD`** — an explicit window for reports
  wider than any sensible log download (a month, a quarter). One-sided or
  inverted ranges and non-dates are refused before the proxy is called.
- **`--limit N`** caps the newest rows shown; the roll-up totals in the
  header and in `--json` come from the full report.

Trade-offs are documented, not hidden: there is no per-request drill-down
from the report (narrow the window and use `logs list`), and the report's
group ids are the proxy's own — an `api_key` row is the log's sha256(key)
hash, named exactly the way `spend --by key` names callers (through the live
key list, the alias recorded at request time, or `(master key)` — the hash
itself never reaches the output), and a row that names no group lands in
`(unattributed)` rather than being dropped. `--by day` has no server-side
form (the proxy always groups by an entity within the day), so it sums the
default rows client-side — still one request.

Core: `core/usage.py` (`window`, `params`, `as_rows`, `normalize`, `totals`),
unit-tested in `tests/test_core.py` (windows, dimension mapping, envelope
tolerance, hash naming, day summation, roll-ups); E2E over the mocked proxy
in `tests/test_full_e2e.py` (query construction, explicit ranges validated
client-side, `--json` shape, `--limit`, the no-secret-in-output rule) and the
workflow test proving `spend --by key` and `usage report --by api_key` name
the same caller the same way and agree on the number, with `logs list --key`
as the drill-down. Docs: README, `TEST.md` and the SKILL (both copies).
(v0.9.0: 190 tests, 87.9% coverage.)

## [0.8.0] — 2026-10-18

Tag-based spend attribution: the chargeback dimension between keys and models.

A *tag* is a free label on a virtual key — a feature (`feat-checkout`), a
project, a cost centre. The proxy copies the key's `metadata.tags` into its
spend log, where every row's `request_tags` records what the request carried,
so one key can serve several features and still be billed per feature —
"how much does feature X cost" is answerable without minting a key per
feature. The CLI already read `tags` and `metadata` out of `keys rotate`
(the rotation carries them over to the replacement key) but had no way to set
them and nowhere the numbers appeared. The tag story is now complete across
the key lifecycle and the two readers of the spend log:

- **`keys generate --tags feat-x,team-a`** — tags a new key (stored as
  `metadata.tags`). A value that parses to nothing (`" , ,"`) is refused
  before the proxy is called.
- **`keys update <key> --tags …`** — re-tags a live key: the tag set is
  replaced, but merged over the key's existing metadata, because
  `/key/update` swaps the whole metadata object — a plain retag must not
  silently drop the other metadata fields.
- **`keys list`** — a TAGS column (and a `tags` field in `--json`),
  tolerant of the flat `tags` older proxies emit next to `metadata.tags`.
- **`spend --by tag`** — the money view per tag, aggregated client-side from
  `/spend/logs` exactly like the other `spend` groupings. Unlike those, a
  request can ride *several* tags at once: it is counted under each of them,
  and rows without tags are counted once, as `(untagged)`.
- **`logs list --tag T` / `logs summary --tag T`** — the drill-down behind one
  tag's number, filtered client-side (a request names every tag it carried);
  `logs list` rows now also carry the row's tags (`tags`, list or null) and
  the filter shows in the header.
- Core: `core/tags.py` (`parse_tags`, `as_metadata`, `key_tags`,
  `log_row_tags`, `filter_by_tags`, `spend_by_tag`), unit-tested in
  `tests/test_core.py`; E2E (dry-run metadata, empty-tag refusal, metadata
  merge on update, both key shapes in `keys list`, the `spend --by tag`
  aggregation and `logs --tag` filters) and the tag-chargeback workflow
  (generate → spend → logs drill-down → retag) in `tests/test_full_e2e.py`.
- Docs: README, `TEST.md` and the SKILL (both copies) cover the new commands
  and the JSON-text `request_tags` column quirk they pair with.
  (v0.8.0: 170 tests, 87.1% coverage.)

## [0.7.0] — 2026-10-11

Request logs: per-request observability from the spend log the CLI already
read for `spend` totals — the drill-down from "this key spent $9" to *which
requests* and *how slow*.

A LiteLLM proxy records every completion it serves in its spend log:
`request_id`, call type, model group, the (hashed) key that paid, the end
user and team, token counts, spend, cache hit, and timestamps. Until now the
CLI reduced all of that to aggregate totals per entity — there was no way to
see an individual request, whether a latency tail was forming, or what a
given key actually did. The new `logs` group exposes those rows directly:

- **`logs list`** — GET `/spend/logs` over the same `--days` window `spend`
  uses (default 7; the log is written asynchronously, so fresh traffic shows
  up late), one row per request, newest first (`--limit`, default 25):
  timestamp, model, caller, user, call type, tokens, spend, latency, cache
  hit. Filters: `--key` (an `sk-…` key is hashed before matching — the log
  stores sha256, never the secret), a hashed token, or an alias resolved
  against `keys list`; plus `--user`, `--team` and `--model`. The key/user/
  team/model filters are applied client-side so they survive proxies that
  ignore the query params, and unknown or ambiguous alias references are
  refused before the proxy is called. The output names callers without ever
  echoing the hash: from the live key list (`(master key)` for the key we
  authenticate with) or the alias recorded in the row at request time
  (`svc (gone)` for a key renamed, rotated or deleted since).
- **`logs summary`** — the traffic and latency view over the same filtered
  rows, next to `spend`'s money view: request count, spend, token totals,
  cache hits, latency p50/p95/max and a per-model breakdown sorted by spend,
  each model with its own latency percentiles.

The log-row shapes vary across proxy versions, so `core/logs.py` is
tolerant: `startTime`/`start_time` (ISO-8601 or epoch seconds), latency from
`endTime - startTime` with the proxy's `ending_latency_s` as the fallback for
failed rows (no `endTime`), and the model group from `model_group` `or`
`model`.

- Core: `core/logs.py` (`normalize`, `filter_logs`, `token_of`,
  `key_alias_map`, `latency_ms`, `summary`), unit-tested in
  `tests/test_core.py`; `logs list`/`logs summary` E2E (caller naming,
  each filter with `--limit`, ambiguous-alias error, master/gone callers) and
  the `spend --by key` → `logs list --key` drill-down workflow in
  `tests/test_full_e2e.py`. `spend` now fetches its window through the same
  helper — no behaviour change.
- Docs: README, `TEST.md` and the SKILL (both copies) cover the new commands
  and the hashing/aliasing quirk they pair with. (v0.7.0: 154 tests, 85.5%
  coverage.)

## [0.6.0] — 2026-10-03

Customer (end-user) management: spend control gets its sixth leg, next to keys,
teams, users, budgets and spend.

A *customer* in LiteLLM is an end user of the app behind the proxy — the
`user_id` the app passes with every request. The proxy attributes spend to that
id live, caps it with `max_budget` (inline or a shared `budget_id`) and
`tpm`/`rpm` limits, and can fail every request that names it with one
`blocked` switch — charge one app user without minting them a key. Until now
those customers could only be created or changed in the Admin UI, and the CLI
could not even list them. The new `customers` group covers the whole
`/customer/*` family:

- **`customers list`** — GET `/customer/list`, following the proxy's
  pagination when it comes as `{"customers": [...], "total_pages": ...}` and
  tolerating the bare-list shape older proxies return; `--budget F` filters to
  customers on one shared cap. One row per end user: alias, spend, budget,
  caps, blocked.
- **`customers info <user_id|alias>`** — GET `/customer/info`. Keyed by
  `user_id` alone, so a unique alias is resolved against the live list first.
- **`customers create`** — POST `/customer/new` with `--user-id` (what the app
  passes with each request), `--alias`, `--max-budget`, `--budget-id` (a
  `budgets create` cap applies to end users too), `--rpm` and `--tpm`. A
  customer with neither a user id nor an alias is refused client-side: the
  proxy would generate an id nobody can find later, the way an implicitly
  minted key without an alias hides in audits. `--dry-run` prints the exact body.
- **`customers update <user_id|alias>`** — POST `/customer/update`; given
  flags replace the field, omitted ones stay as-is. The ref is resolved against
  the live list first (unknown → error pointing at `customers list`), and a
  `--budget-id` here makes the shared cap override an inline `max_budget`.
- **`customers block` / `customers unblock <user_id|alias>`** — POST
  `/customer/block` and `/customer/unblock` with `{"user_ids": [id]}`. Blocking
  fails every request that names the end user's `user_id`, reversibly; the
  block needs `--yes` off a TTY.
- **`customers delete <user_id|alias>`** — POST `/customer/delete` with
  `{"user_ids": [id]}` — the family's write endpoints all speak plural, unlike
  the budget family where delete alone says `id`. Destructive: needs `--yes`
  off a TTY. Deleting a customer stops spend attribution for that end user; it
  deletes no key.
- Core: `core/customers.py` (`as_rows`, `normalize`, `new_customer`,
  `update_customer`, `ids_body`, `resolve_customer_target`), unit-tested in
  `tests/test_core.py`; E2E and a
  create→budget→block→unblock→delete workflow in `tests/test_full_e2e.py`.
- Docs: README, `TEST.md` and the SKILL (both copies) cover the new commands
  and the plural-deletion quirk they pair with.

## [0.5.0] — 2026-10-03

Budget management: the fifth leg of spend control, next to keys, teams, users and spend.

A budget is a reusable cap in the proxy's database — a `max_budget` with an optional
`soft_budget` warning, a `budget_duration` reset cycle, rate/parallel limits and
per-model maxima (`model_max_budget`) — that keys reference by `budget_id`. The one
place to re-price fifty keys next quarter is the budget, not fifty key updates; but
until now the CLI could not even list those budgets, let alone change them. The new
`budgets` group covers the whole `/budget/*` family:

- **`budgets list`** — GET `/budget/list`. One row per budget: cap, soft cap, reset
  cycle, TPM/RPM/parallel limits and per-model caps. Tolerates both response shapes
  the proxy has used (a bare list, and the `{"data": [...]}` envelope).
- **`budgets info <budget_id>`** — GET `/budget/info`. The budget plus every key and
  team that references it, so you know what a change (or a delete) will hit.
- **`budgets create`** — POST `/budget/new` with `--budget-id` (what
  `keys generate --budget-id` references — the proxy generates one if omitted),
  `--max-budget`, `--soft-budget`, `--rpm`, `--tpm`, `--parallel`,
  `--duration` (the reset cycle, e.g. `30d` — the format
  `teams create --budget-duration` also takes) and `--model-max-budget` (a JSON
  object of per-model caps, e.g.
  `'{\"gpt-4o\": 0.01}'`). A budget with nothing to cap is refused client-side —
  a no-op budget would only be discovered in `budgets list`. `--dry-run` prints
  the exact body.
- **`budgets update <budget_id>`** — POST `/budget/update`. Given flags replace the
  field; omitted ones stay as-is. Applies immediately to every key, team and user
  on the budget, and that is the point: the command refuses an unknown id first
  (pointing at `budgets list`) rather than shipping a change that silently misses.
- **`budgets delete <budget_id>`** — POST `/budget/delete`. Destructive: needs
  `--yes` off a TTY. Says `{"id": ...}` — the one endpoint of the family that
  doesn't say `budget_id`. Attached keys, teams and users keep working with their
  own limits; they are detached, not deleted.
- Composition: `keys generate` and `keys update` gained `--budget-id`, and
  `keys rotate` now carries the budget id over to the replacement key — a rotation
  used to drop the shared cap and fall back to the key's inline limits.
- Core: `core/budgets.py` (`as_rows`, `normalize`, `new_budget`, `update_budget`,
  `resolve_budget_target`), unit-tested in `tests/test_core.py`; E2E and a
  create→attach→reprice→delete workflow in `tests/test_full_e2e.py`.
- Docs: README, `TEST.md` and the SKILL (both copies) cover the new commands and
  the budget reference they pair with.

## [0.4.0] — 2026-10-03

Team management: the fourth leg of identity, next to models, users and keys.

A team carries the budget, model access and rate limits that virtual keys
inherit and that users join, but until now it could only be created or changed
in the Admin UI. The `teams` group grows from read-only to full CRUD, all seven
`/team/*` mutation endpoints:

- **`teams create`** — POST `/team/new` with `--alias`, optional `--team-id`
  (the id is what `keys generate --team` and `users create --teams` reference,
  so pin it rather than let the proxy generate one), `--models`, `--max-budget`,
  `--rpm`, `--tpm`, `--budget-duration` and repeatable `--member` whose role is
  picked with `--member-role admin|user`. A member passed as an email gets a
  proxy account created for it; member roles are validated client-side, like
  user roles in 0.3.0. `--dry-run` prints the exact body.
- **`teams update <team_id|alias>`** — POST `/team/update`; given flags replace
  the field, omitted ones stay as-is. The argument is resolved against
  `/team/list`: exact `team_id` first, then a *unique* `team_alias`; an alias
  two teams share is refused, never guessed.
- **`teams delete <team_id|alias>`** — POST `/team/delete`. Destructive: needs
  `--yes` off a TTY. Deleting a team also deletes every virtual key minted for
  it — exactly the `users delete` trap — so the command names the keys that stop
  working (`keys_removed` in `--json`). Unknown ref → error pointing at
  `teams list`.
- **`teams member-add <team>` / `teams member-delete <team> --user`** — POST
  `/team/member_add` and `/team/member_delete`. member-add checks a bare user
  name against `users list` first (the endpoint 404s on an unknown user_id —
  pass their email instead, which the proxy creates); member-delete sends
  `user_id` or `user_email` per LiteLLM's request shape.
- **`teams block` / `teams unblock <team>`** — POST `/team/block` and
  `/team/unblock` (`{"team_ids": [id]}`). Blocking fails every key of the team,
  reversibly; the block needs `--yes` off a TTY.
- Core: `core/teams.py` (`new_team`, `update_team`, `normalize`,
  `resolve_team_target`, `member_entry`), unit-tested in `tests/test_core.py`;
  E2E and an onboard-team→team-key→delete-team workflow in
  `tests/test_full_e2e.py`.
- Docs: README, `TEST.md` and the SKILL (both copies) cover the new commands
  and the team-deletion trap they pair with.

## [0.3.0] — 2026-10-03

User management: the third leg of identity, next to teams and keys.

Every virtual key and spend row is attributed to a user, but the proxy's user
accounts were only manageable through the Admin UI — onboarding ("give svc-bot
an account, capped at $5") had to leave the shell. The new `users` group covers
all five `/user/*` endpoints:

- **`users list`** — GET `/user/get_users`, paginated like `keys list`, filterable
  with `--role` and `--team`. One row per user: role, teams, budget, spend, blocked.
- **`users info <name|email>`** — GET `/user/info`; an email is resolved to a
  user id first (a unique live match is required). Also lists the virtual keys
  minted for the user.
- **`users create`** — POST `/user/new` with `--user-id`/`--email`, `--role`
  (validated against LiteLLM's nine proxy roles before the proxy sees a typo),
  `--teams`, `--max-budget`, `--rpm`, `--tpm`. Always sets `auto_create_key:
  false`: a key minted implicitly has no alias, which is an audit dead end —
  issue keys deliberately with `keys generate --user <id>`. `--dry-run` prints
  the exact body.
- **`users update <name|email>`** — POST `/user/update`; given flags replace the
  field, omitted ones stay as-is.
- **`users delete <name|email>`** — POST `/user/delete`. Destructive: needs
  `--yes` off a TTY. Deleting a user also invalidates every key they own, so the
  command refuses an argument no live user matches (a shared email is refused
  too — delete by user id) and names the keys that stop working. Run `users
  info` first to see what is about to break.
- Core: `core/users.py` (`new_user`, `update_user`, `normalize`,
  `resolve_user_target`), unit-tested in `tests/test_core.py`; E2E and an
  onboard→key→delete workflow in `tests/test_full_e2e.py`.
- Docs: README, `TEST.md` and the SKILL (both copies) cover the new commands.

## [0.2.0] — 2026-10-03

DB-model management: the Admin UI's two mutations from the shell.

- **`models add`** — `POST /model/new` with `--name`, `--model` (LiteLLM provider
  string), `--api-base`, `--api-key` (use `os.environ/NAME` so the secret is
  resolved by the proxy, not stored in its DB), `--mode` and
  `--max-input-tokens`. `--dry-run` prints the exact request body; the response
  names the new deployment id.
- **`models delete`** — `POST /model/delete` for a deployment id (one replica)
  or a model group name (every replica of it; the output says how many). Needs
  `--yes` off a TTY, refuses an argument no live deployment matches, and suggests
  `models list --deployments`. Run `drift` first: replicas the config still
  describes come back on the next redeploy; DB-only ones do not.
- Core: `models.new_deployment` and `models.resolve_model_target`, unit-tested in
  `tests/test_core.py`; E2E and workflow tests in `tests/test_full_e2e.py`
  (a drift gap closed by `models add` then visible as `SRC=db` in `models list`).
- Docs: README, `TEST.md` and the SKILL (both copies) cover the new commands and
  the DB-model trap they pair with.

## [0.1.0] — 2026-09-25

First release, built and verified against a LiteLLM v1.100.1 proxy (27 deployments, custom guardrails, Postgres + Redis):

- `status`, `health`, `models list|consistency`, `router show`, `guardrails list`
- `keys list|info|generate|update|block|unblock|rotate|delete`, `teams list|info`, `spend`
- `drift`: config.yaml vs the live proxy.
  - Deployments are matched by `model_info.id`.
  - DB-only models (`db_model: true`) are flagged.
  - Router settings and guardrails are compared too.
  - Masked params (`thinking_token_budget` → `****`) are reported as unverifiable, not as drift.
- `fleet diff`: node vs node (version, deployments, router, guardrails, key visibility). A node that rejects the key is reported as a likely master-key mismatch.
- `lint`: built-in rules (literal secrets, placeholder credentials, duplicate or missing ids, replica mismatch, missing context limit, load-unaware routing) plus YAML site policies (`equals`, `contains`, `startswith`, `exists`, `in`, `min`, `max`, and `each_deployment` scoping).
- `keys rotate` implements rotation with open-source calls, because `/key/regenerate` is Enterprise-only.
