# Test documentation

All tests are offline: `pip install -e '.[dev]' && pytest`. No proxy is needed —
`be.get` / `be.post` are mocked, and the fixtures reproduce the response shapes
of a real LiteLLM v1.100.1 proxy (the MCP, guardrail, resilience and cache fixtures, `tests/mcp_fixtures.py`,
`tests/guardrail_fixtures.py`, `tests/resilience_fixtures.py` and `tests/cache_fixtures.py`: v1.106.3, each factory citing the source
function it reproduces).

## Layout

| File | Scope |
|---|---|
| `tests/test_harness.py` | Original build: core (`models`, `drift`, `lint`, `backend`) and CLI behaviours (dry-run, confirm, rotation, spend grouping, 401 hint). |
| `tests/test_core.py` | Unit tests for the newer cores: the `callbacks` core (v0.15.0, `core/callbacks.py`: the `CallbacksByType` envelope — scalar members, missing lists, `None` —, alias folding (`opentelemetry`→`otel`, `s3_v2`→`s3`, `aws_sqs`→`sqs`, `custom_callback_api`→`generic_api`) used both in `as_by_type` and in resolution, `/get/config/callbacks` row envelopes with non-dict / no-name rows dropped, `type` defaulting to `success`, `read_only` flagging, variable redaction that masks every credential-named value whatever the role (the proxy's own `REDACTED` passes through; masking is idempotent), `resolve` as exact case-insensitive alias-folded name resolution, `parse_envs` (`os.environ/NAME` resolution with a literal-credential refusal and unset-var refusal, values kept as strings), the add body (only `success_callback` is sent, `--env` rides as `environment_variables`, duplicated/no-name/runtime-row refusals), the masked dry-run body (resolved secrets swapped for `****`, plain ones shipped), the delete body (`callback_name` lower-cased; runtime, non-success and unknown rows refused with the reason), `available` (the `available_callbacks` catalogue as name → expected env vars) and `alerts` (the alerting destinations, webhook URL masked), plus every `tests/callback_fixtures.py` factory — both admin and non-admin roles — asserted to echo no fixture secret), and the v0.14.0-and-earlier cores below — `models.new_deployment` / `models.resolve_model_target` (body construction, required args, id vs model-name match), `users.new_user` / `users.update_user` / `users.resolve_user_target` / `users.normalize` (body + role validation, id vs unique-email resolution, ambiguous email refused), `teams.new_team` / `teams.update_team` / `teams.resolve_team_target` / `teams.normalize` / `teams.member_entry` (body + member-role validation, id vs unique-alias resolution, ambiguous alias refused), `budgets.as_rows` / `budgets.new_budget` / `budgets.update_budget` / `budgets.normalize` / `budgets.resolve_budget_target` (envelope tolerance, nothing-to-cap refusal, per-model caps via dict or JSON string, exact-id match) and `customers.as_rows` / `customers.new_customer` / `customers.update_customer` / `customers.normalize` / `customers.ids_body` / `customers.resolve_customer_target` (envelope tolerance, user_id-or-alias requirement, plural delete body, id vs unique-alias resolution, ambiguous alias refused), and `logs.latency_ms` / `logs.filter_logs` / `logs.normalize` / `logs.token_of` / `logs.key_alias_map` / `logs.summary` (shape tolerance, sha256 vs alias vs ambiguous-alias key references, per-field filters, percentiles, per-model breakdown), and `tags.parse_tags` / `tags.as_metadata` / `tags.key_tags` / `tags.log_row_tags` / `tags.filter_by_tags` / `tags.spend_by_tag` (tag parsing and emptiness refusal, metadata merge, `metadata.tags` vs flat `tags` vs the JSON-text `request_tags` column, per-row tag filters, the several-tags-per-request aggregation with `(untagged)`), and `usage.window` / `usage.params` / `usage.as_rows` / `usage.normalize` / `usage.totals` (window construction and validation, dimension→`group_by` mapping, envelope tolerance, sha256-named key rows with the recorded alias winning, the `day` client-side summation, roll-ups), and `tags.as_rows` / `tags.row_tag` / `tags.normalize` / `tags.resolve_tag` / `tags.update_body` / `tags.delete_body` (v0.14.0: every `/tag/list` envelope — bare list, `{"tags": …}`, `{"data": …}`, `None`, dict rows or bare tag-name strings —, the name under `tag`/`tag_id`/`name` with the nested `litellm_budget_table` budget pulled out, name-only resolution of list rows, the `/tag/update` upsert body merged over the current row with each flag overriding and the whole-row-replace behaviour this mirrors, the nothing-to-set and empty-`tag` refusals, and the plural `/tag/delete` body with the emptiness refusal), and the v0.16.0 usage-analytics units (`usage.activity_path` / `usage.activity_rows` / `usage.activity_metadata` / `usage.normalize_activity` / `usage.prediction`: the four endpoint paths, `--model` required per model group, `/`-escaped group path segments, the data/daily/rows and metadata envelopes, the per-kind row shapes (user fallbacks, value-dict expansion, latency flattening, newest-day-first sorting, junk dropped) and the forecast fields), and the v0.17.0 trace units (`logs.detail_path` / `logs.unwrap` / `logs.redact` / `logs.payload` / `logs.detail`: the quoted path segment and empty-id refusal, every unwrap shape across proxy versions, the JSON-string payload parsing with unparsable text kept as scrubbed text, a token inside plain text masked, `os.environ/` refs kept, credential-named keys masked at any depth while bare `key` names stay readable (`key_alias` is not a credential), absent payload columns as `None`, and the `normalize` row with its end time and recorded status added), and the v0.19.0 `models.update_request` units (`models update`: the edits-only body split between `litellm_params` and `model_info`, each change counted once, the stored row never re-sent (merge-over-stored-row: the masked `api_key`/`extra_body` values are not clobbered), the no-op and empty-value refusals), and the v0.20.0 `router` units (`core/router.py`: the strategy catalogue holding all seven `RoutingStrategy` names with `simple-shuffle` named the default and each entry carrying what it weighs, the one-field `POST /router/settings` body, whitespace-tolerant validation that refuses unknown / empty names with the full catalogue in the message, `config_owned` reading only the field's own `source` entry (`config` vs `db`/`default`/absent) and `current` reading the `current_values` envelope (absent → `None`). |
| `tests/test_full_e2e.py` | End-to-end and workflow tests: `models add` / `models delete` over the mocked API (`--dry-run` body == exact request body, `--yes` gating, replica counting, unknown-ref error), a `drift`-gap → `models add` → `models list --deployments` workflow, the delete-what-`drift`-found workflow, the user-management set (`users list/info/create/update/delete` + the onboard→key→delete workflow), the team-management set (`teams create/update/delete/member-add/member-delete/block/unblock` + the team→key→delete workflow), the budget-management set (`budgets list/info/create/update/delete` + the create→attach→reprice→delete workflow) and the customer-management set (`customers list/info/create/update/block/unblock/delete` + the onboard→budget→block→unblock→delete workflow), and the request-log set (`logs list` / `logs summary`: caller naming, key/user/team/model filters, `--limit`, ambiguous-alias error, latency percentiles) plus the `spend --by key` → `logs list --key` drill-down workflow, and the tag set (`keys generate --tags` / `keys update --tags` with metadata merge and empty-refusal, `keys list` tags column, `spend --by tag`, `logs list --tag` / `logs summary --tag`, and the tag-chargeback workflow: generate→spend→logs→retag), and the usage-report set (`usage report`: `--days` and explicit `--start/--end` query construction, range validation before the proxy, `--json` shape, `--by api_key` naming through the live key list with no hash in the output, `--limit`, the junk-row tolerance) plus the money-view workflow (`spend --by key` and `usage report --by api_key` name the same caller the same way and agree on the total; `logs list --key` is the drill-down), and the logging-callback set (v0.15.0: `callbacks list` over the `CallbacksByType` runtime view (canonical names, one row per callback per event type), `callbacks config` masking every credential-named variable on both the admin and the non-admin proxy replies while naming each callback's source (`stored` vs `runtime`/read_only) and listing the addable catalogue, `callbacks add` as a masked dry-run (the resolved `os.environ/NAME` secret is `****`, the plain value ships), posting `/config/update` with only `litellm_settings.success_callback`, and refusing an already-configured, a read-only runtime or an unnamed callback before the proxy, `callbacks delete` with the `--yes` gate, the lower-cased `/config/callback/delete` body and the runtime / failure-type ('the endpoint only removes success callbacks') refusals, and the workflow: `callbacks config` is the view of record for the add's 'already configured' refusal and, after the delete, both the stored view and the active list agree the callback is gone), and the tag-table set (v0.14.0: `tags list` over both row shapes — dict and bare config-declared name, `tags update` as dry-run with the merged current-row body, as a create-by-upsert for an untabled name, refusing a no-op flag-less call, `tags delete` with the unknown-tag refusal, the `--yes` gate, the exact `--dry-run` body and the real call, and the chargeback workflow: `keys generate --tags` → `tags update --budget-id` → `spend --by tag` and `tags list` seeing the same tagged key and the same budget), and the usage-analytics set (v0.16.0: `usage activity` posting the window to `/global/activity/daily_active_users_and_spend` (the `--by user` default), the `--by model` value-dict expansion in the table and `--json`, the `--by exception/latency` `--model` refusals before the proxy and the `/`-escaped group path with the explicit window body, `usage predict` posting `/global/predict/spend/fixed_duration`, its window-validation error before the proxy, and the shared-window workflow: report, activity and predict are asked about the same window), and the per-request-trace set (v0.17.0: `logs get <request_id>` pinning `GET /spend/log/<request_id>` (the columns the paged log route leaves out), the `--json` and human output with every payload secret — auth headers, credential-named fields, `sk-` tokens in text — masked and the hash never echoed, a `/`-bearing id quoted into the path segment, `--no-payload`, the 404 turned into a pointer at `logs list`, the empty envelope, and the drill-down workflow: a row from `logs list` becomes its full trace under the same request id, with the caller hash still hidden), and the v0.19.0 `models update` set (`--dry-run` body == the exact minimal `/model/update` request, the posted call and the `changed api_base` human summary, `--json` naming the changed fields, the group-name refusal with the ids, the config-owned refusal, the unknown-id error, the `nothing to update` no-op refusal, the empty-value refusal, and the repair workflow: `models update` re-points a dead backend — same id, `models list --deployments` shows the new `api_base` under `SRC=db`, no `/model/delete` fired), and the v0.20.0 `router set` set (`--dry-run` printing the exact `POST /router/settings` body and sending nothing, the posted call with the `simple-shuffle → least-busy` human summary, `--json` carrying `routing_strategy`/`was`/`source`, the unknown-strategy refusal with the catalogue and neither GET nor POST ever sent, the config-owned refusal that points at the config + redeploy, the `nothing to change` no-op refusal, and the set-then-`router show` workflow: the command's own output and the follow-up read agree on the new strategy). |
| `tests/test_mcp.py` | MCP gateway (v0.10.0): `core/mcp.py` units (envelope tolerance, labels, URL-origin redaction, server redaction never carrying a secret, row normalisation, id/alias/name resolution with ambiguity refused, POST/PUT body construction and every client-side refusal, env-sourced secrets, dry-run masking, tool→server attribution, key grants, effective reach, grant validation, stale grants, path escaping), `backend.put/delete`, the `mcp` command set over the mocked proxy, `keys generate|update --mcp-*`, `keys list` `mcp` field, `keys rotate` carrying the grant, two workflows, and subprocess tests of the installed command (`_resolve_cli`: help, a dry-run that never leaks the env secret, a loud failure on an unreachable proxy). |
| `tests/test_guardrails.py` | Guardrails (v0.11.0): `core/guardrails.py` units (location, redaction that also hides the proxy's 4-character partial mask, row normalisation, id/name resolution with ambiguity refused, mode parsing, `--param` typing and literal-secret refusal, POST and PATCH bodies and every refusal, apply verdicts, usage windows, overview/log/submission rows), `backend.patch`, the `guardrails` command set over the mocked proxy, and two workflows. |
| `tests/test_resilience.py` | Routing resilience (v0.12.0): `core/fallbacks.py` units (every stored list shape, rows with owner, config ownership, POST body and refusals, chain drift, probe body and verdicts, path escaping), `core/health.py` units (error redaction, envelopes, rows, the latest/live join with gone/blocked/unknown, history bounds), the `core/models.py` block helpers, `backend` response headers, `drift`/`fleet` over fallback chains, the `health latest/history`, `models block/unblock`, `router show` and `fallbacks list/show/set/delete/test` commands over the mocked proxy, two workflows, and subprocess tests of the installed command (`_resolve_cli`). |
| `tests/test_cache.py` | The response cache (v0.13.0): `core/cache.py` units (JSON-string ping params, redaction harder than the proxy's 4+4 mask, keyspace summary and hit rate, `--set` typing and every refusal, merge-over-current body with markers, the anti-replay `dropped_credentials`, the config-owned `empty_save` gate, delete-body key requirement), the `cache ping/info/settings/settings test/settings update/delete/flushall` commands over the mocked proxy (exit 2 on unhealthy ping and failed test, the wrapped 503/500 error shapes, the live-captured admin 401, `--yes` gates, dry-runs), three workflows (stale-response invalidation, re-pointing the cache with the credential warning, flushall after a prompt change), and subprocess tests of the installed command (`_resolve_cli`). |

## DB-model management coverage (`models add` / `models delete`, v0.2.0)


- `models add` builds the `/model/new` body (`model_name`, `litellm_params`,
  optional `model_info`), requires `--name` and `--model`, supports `--dry-run`
  (prints the exact body, sends nothing) and reports the new deployment id.
- `models delete` resolves its argument against the live proxy: an exact
  `model_info.id` match deletes one replica; a model group name deletes every
  replica of it (the human output says how many). Without `--yes` off a TTY it
  refuses; an unknown ref is an error that points at `models list --deployments`.
- Workflow: a missing group is added via `models add` and shows up in
  `models list --deployments` as `SRC=db`.

## DB deployment update coverage (`models update`, v0.19.0)

- `models update <deployment-id>` builds the `/model/update` body from
  `models.update_request`: it carries ONLY the edits (the endpoint merges the
  request over the stored row, so the masked values `/model/info` never
  returns — `api_key` and `extra_body` among them — are never clobbered and
  nothing else is touched). Same `--model/--api-base/--api-key/--mode/
  --max-input-tokens` flags as `models add`.
- Refused before the proxy, each with the proxy-shaped reason: a model group
  name (named with its deployment ids — every operation on DB deployments is
  per-id on purpose), a config.yaml deployment (the proxy edits DB rows only),
  an unknown id (pointed at `models list --deployments`), an empty value
  (`--api-base=`), and a call that would change nothing (`nothing to update`).
- `--dry-run` prints the exact body and calls nothing; the human summary names
  the deployment, its group and the changed fields; `--json` carries
  `model_id` / `model_name` / `changed`.
- Unit tests (`tests/test_core.py`): the edits-only body, info edits landing in
  `model_info`, one group per edit location, the rest-of-the-row-never-re-sent
  line, no-change returns `None`, empty-value refusal.
- E2E/workflow tests (`tests/test_full_e2e.py`): the pinned dry-run body, the
  posted body and human summary, `--json` shape, the group-name, config-owned,
  unknown-id, no-change and empty-value refusals, and the repair workflow: a
  dead backend is re-pointed with `models update` — same id, `models list
  --deployments` shows the new `api_base` under `SRC=db`, and no
  `/model/delete` ever fired.

## Router strategy coverage (`router set`, v0.20.0)

- `router set <strategy>` changes the load-balancer strategy through
  `POST /router/settings` (the Admin UI's Router Settings form) — the one
  `router` verb the proxy has. Before the proxy answers anything, an unknown
  strategy is refused with all seven LiteLLM names (`simple-shuffle`,
  `least-busy`, `usage-based-routing`, `usage-based-routing-v2`,
  `latency-based-routing`, `cost-based-routing`, `tag-based-routing`) so no
  roundtrip is spent on a name the proxy would reject; the strategy is also
  stripped of whitespace.
- The current value and its owner are read from `GET /router/settings`: a
  `routing_strategy` config.yaml sets is refused before the write (a DB value
  behind it is ignored and never applied — same ownership rule as the fallback
  lists), and a set of a strategy already live is refused with
  `nothing to change`. Non-destructive: no `--yes`.
- `--dry-run` prints `{"would": "POST /router/settings", "body":
  {"routing_strategy": ...}}`; the real call's own summary is
  `routing strategy: <was> → <new>` (`(default)` when the router reported
  none); `--json` carries `routing_strategy` / `was` / `source`.
- Workflow: after the set, `router show` (the existing read) reports the new
  strategy from the proxy.
- Unit tests (`tests/test_core.py`, `core/router.py`): the catalogue (all seven
  names, `simple-shuffle` the default, every entry with a what-it-does), the
  one-field body, whitespace-tolerant validation and its refusals with the full
  catalogue in the message, `config_owned` on the field's own source entry,
  `current` across envelope shapes.
- E2E (`tests/test_full_e2e.py`): the pinned dry-run body, the posted body and
  human summary, `--json` shape, the unknown-name refusal calling nothing, the
  config-owned refusal, the nothing-to-change refusal, and the set →
  `router show` workflow.

## User management coverage (`users ...`, v0.3.0)

- `users list` follows `/user/get_users` pagination and filters client-side by
  `--role` / `--team`; `--json` rows are the `normalize` shape (id, email, role,
  teams, budget, spend, blocked).
- `users info <email>` resolves the email against the live list, then fetches
  `/user/info` by user id; the user's virtual keys go into its `--json` output.
- `users create` builds the `/user/new` body with `auto_create_key: false`
  (keys are minted deliberately via `keys generate --user`), requires
  `--user-id` or `--email`, and validates `--role` against LiteLLM's role list
  before the proxy is called; `--dry-run` prints the exact body and calls nothing.
- `users update` targets the ref (id, or email) and omits unset fields.
- `users delete` resolves its argument first: unknown ref → error pointing at
  `users list`, ambiguous shared email → refused, no TTY without `--yes` →
  refused. The confirmation names how many keys stop working, and the output
  lists them (`keys_removed`).
- Workflow: `users create` → `keys generate --user svc-bot` → `users list
  --team eng` shows the account → `users delete --yes` names the invalidated key.

## Team management coverage (`teams ...`, v0.4.0)

- `teams list` rows are the `core/teams.normalize` shape (id, alias, members,
  spend, budget, rpm/tpm, models, blocked) — the `--json` shape grew
  `rpm_limit`/`tpm_limit`; the human table is unchanged.
- `teams create --alias A` builds the `/team/new` body: optional `--team-id`
  (the id is what `keys generate --team` and `users create --teams` reference,
  so pinning one is usually worth it), `--models`, `--max-budget`, `--rpm`,
  `--tpm`, `--budget-duration`, and `--member` (repeatable, name or email;
  emails get a proxy account created). `--member-role` is validated against
  LiteLLM's `admin|user` before the proxy is called; `--dry-run` prints the
  exact body and calls nothing.
- `teams update <team_id|alias>` resolves the ref against `/team/list` (exact
  team_id first, then a *unique* alias — an ambiguous alias is refused),
  requires something to change, and omits unset fields.
- `teams delete <team_id|alias>` resolves the ref first, sends
  `{"team_ids": [id]}`, and — like `users delete` — refuses without `--yes` off
  a TTY and names the keys the team owned (they stop working: `keys_removed`).
  An unknown ref errors and points at `teams list`.
- `teams member-add --user U-or-E` sends `/team/member_add` with
  `{"team_id", "member": [...]}`; a bare name is resolved against `users list`
  (unknown → error, use the email so the proxy can create the account), an
  email is passed through as `user_email`.
- `teams member-delete --user U-or-E` sends `/team/member_delete` with
  `{"team_id", "user_id"|"user_email"}` at the top level.
- `teams block` / `teams unblock` send `/team/block|/team/unblock` with
  `{"team_ids": [id]}`; block is destructive-gated (`--yes` off a TTY).
- Workflow: `teams create --team-id team-eng` → `keys generate --team team-eng`
  → `teams list` shows the member count → `teams delete --yes` names the
  invalidated key.

## Budget management coverage (`budgets ...`, v0.5.0)

- `budgets list` reads `/budget/list` and tolerates both response shapes the
  proxy has used — a bare list and the `{"data": [...]}` envelope
  (`core/budgets.as_rows`); `--json` rows are the `normalize` shape (budget_id,
  caps, reset cycle, tpm/rpm/parallel, per-model caps).
- `budgets info <budget_id>` fetches `/budget/info` and names the budget plus
  every key and team referencing it — what a change or delete will hit.
- `budgets create` builds the `/budget/new` body: optional `--budget-id` (the id
  `keys generate --budget-id` references), `--max-budget`, `--soft-budget`,
  `--rpm`, `--tpm`, `--parallel`, `--duration` (reset cycle, e.g. `30d`) and
  `--model-max-budget` (JSON object of per-model caps — parse errors and
  non-object JSON are refused client-side). A budget with nothing to cap is a
  ValueError before the proxy is called. `--dry-run` prints the exact body.
- `budgets update <budget_id>` resolves the id against `/budget/list` (unknown →
  error pointing at `budgets list`), requires something to change, omits unset
  fields.
- `budgets delete <budget_id>` sends `{"id": ...}` — the one `/budget/*`
  endpoint that does not say `budget_id`. Refuses without `--yes` off a TTY;
  `--dry-run` prints the body first.
- Composition: `keys generate --budget-id` / `keys update --budget-id` attach a
  shared budget, and `keys rotate` carries `budget_id` over to the key.
- Workflow: `budgets create` → `keys generate --budget-id` → `budgets info`
  shows the attached key → `budgets update` re-prices the fleet in one call →
  `budgets delete --yes`.

## Customer management coverage (`customers ...`, v0.6.0)

- `customers list` reads `/customer/list`, follows its pagination when the
  proxy sends the `{"customers": [...], "total_pages": ...}` envelope, and
  tolerates the bare-list shape older proxies return
  (`core/customers.as_rows`); `--json` rows are the `normalize` shape
  (user_id, alias, spend, budget, caps, blocked) and `--budget ID` filters
  client-side.
- `customers info <user_id|alias>` resolves an alias against the live list
  first (`/customer/info` is keyed by `user_id` alone).
- `customers create` builds the `/customer/new` body: `--user-id` (what the
  app passes with each request), `--alias`, `--max-budget`, `--budget-id`
  (a shared budget), `--rpm`, `--tpm`. A customer with neither a user id nor
  an alias is refused client-side — the proxy would generate an id nobody
  knows. `--dry-run` prints the exact body.
- `customers update <user_id|alias>` resolves the ref first (unknown → error
  pointing at `customers list`), requires something to change, and omits
  unset fields.
- `customers block` / `customers unblock` send `/customer/block` /
  `/customer/unblock` with `{"user_ids": [id]}`; block is destructive-gated
  (`--yes` off a TTY).
- `customers delete <user_id|alias>` sends `{"user_ids": [id]}` — the
  plural body the family's write endpoints share (`ids_body`), unlike the
  budget family whose delete alone says `id`. Refuses without `--yes` off a
  TTY; deleting a customer stops spend attribution for that end user and
  deletes no key.
- Workflow: `customers create --budget-id` → `customers list --budget` shows
  the customer on the cap → `customers block` → `customers info` shows
  `blocked: true` → `customers unblock` → `customers delete --yes`.

## Request-log coverage (`logs ...`, v0.7.0: `core/logs.py`)

- `logs list` reads `/spend/logs` over the window `spend` uses (`--days`,
  default 7; the log is written asynchronously, so fresh traffic shows up
  late) and shows one row per request, newest first (`--limit`, default 25):
  timestamp, model group, caller, user, call type, tokens, spend, latency,
  cache hit. The row's `api_key` is the sha256 hash of the key — the output
  names callers through the live key list (`(master key)` for our own key)
  or the alias recorded in the row (`svc (gone)`), never the hash.
- `--key` accepts an `sk-…` key (hashed before filtering), a hashed token, or
  an alias resolved against `keys list` — an unknown or ambiguous alias is
  refused before the proxy is called. `--user`, `--team` and `--model` filter
  client-side (so they work even on proxies that ignore the query params),
  and the output carries `matched` (rows in the window that survive the
  filters) next to `shown`.
- `logs summary` aggregates the same filtered rows: request count, spend,
  token totals, cache hits, latency p50/p95/max and a per-model breakdown
  sorted by spend with each model's own latency percentiles — the traffic
  and latency view, next to `spend`'s money view.
- Core tolerates the shape variants proxies emit: `startTime`/`start_time`
  (ISO-8601 or epoch), the proxy's `ending_latency_s` fallback for rows with
  no usable `endTime` (failed calls), `model_group` `or` `model`, and hashes
  hidden in `metadata`.
- Workflow: `spend --by key` names a key burning budget → `logs list --key
  <alias>` names the requests behind that number (same log, drill-down view).

## Tag spend coverage (`tags`, v0.8.0: `core/tags.py`)

- A tag is a free label on a virtual key (LiteLLM's chargeback dimension
  between keys and models): the proxy copies the key's `metadata.tags` — set
  with `--tags` on `keys generate` / `keys update` — into the spend log, where
  each row's `request_tags` records what the request carried. `keys rotate`
  already carried tags and metadata over to the replacement key; now the rest
  of the lifecycle can set them (`keys list` shows a TAGS column, from
  `metadata.tags` or the flat `tags` older proxies emit).
- `spend --by tag` is the money view per tag, aggregated client-side from
  `/spend/logs` like every other `spend` grouping. Unlike those, a row can
  carry several tags at once: such a request is counted under *each* of its
  tags, and rows with no tags are counted once, as `(untagged)`. Sorted by
  spend.
- `logs list --tag T` / `logs summary --tag T` filter the request rows
  client-side (a request names every tag it carried) — the drill-down behind
  one tag's number. `logs list` rows carry the row's tags as `tags`
  (list or null); the human table is unchanged.
- Core tolerates the shape variants proxies emit: `request_tags` is a *text*
  column (a JSON-encoded list on current proxies, a bare list or
  comma-separated string on others, `null` on rows without tags — invalid
  JSON is still comma-split rather than dropped), and key tags come from
  `metadata.tags` or a flat `tags`.
- A `--tags` value that survives parsing with nothing usable (`" , ,"`) is
  refused before the proxy is called.
  `keys update --tags` merges over the key's existing metadata: `/key/update`
  replaces the whole object, otherwise a retag would silently drop the other
  metadata fields.
- Workflow: `keys generate --tags feat-x` → `spend --by tag` bills the
  feature → `logs list --tag feat-x` names the requests → `keys update --tags`
  moves later traffic onto the new label (dry-run shows the merged metadata).

## Usage report coverage (`usage report`, v0.9.0: `core/usage.py`)

- `usage report` reads `/global/spend/report` — the proxy's own aggregation of
  its spend log in the database (the numbers behind the Admin UI's charts) —
  so a wide money view is one small response instead of the raw-log download
  `spend` / `logs summary` perform.
- `--by day` (default) sums the report's entity rows client-side into one row
  per day (`spend`, token totals); `--by team|api_key|model|customer` maps
  straight to the endpoint's `group_by` and keeps one row per (day, entity).
- The window is `--days` (the same inclusive one `spend` uses, ending
  tomorrow) or an explicit `--start`/`--end` in YYYY-MM-DD for reports wider
  than any sensible log download (a month, a quarter). One-sided ranges, bad
  dates and inverted ranges are refused before the proxy is called.
- api_key rows are the log's sha256(key) hash — named exactly like
  `spend --by key`: through the live key list, an `api_key_alias` the proxy
  recorded at request time, `(master key)` for our own key, or
  `(unknown hh…)` for a hash nobody names; the hash itself never reaches the
  output. A row that names no group is reported as `(unattributed)` rather
  than dropped; number fields arrive as JSON strings or nulls and are coerced.
- `--limit N` caps the newest rows shown; the header/`--json` roll-up
  (`spend`, days, token totals) comes from the full report. There is no
  per-request drill-down from the report — narrow the window and use
  `logs list`.
- Workflow: `spend --by key` (raw log, client-side) and
  `usage report --by api_key` (server-side report) name the same caller the
  same way and agree on the total; `logs list --key <alias>` names the
  requests behind it.

## Usage analytics coverage (`usage activity` / `usage predict`, v0.16.0: `core/usage.py`)

The other half of the Admin UI's Usage tab: the proxy's server-side
`/global/activity/*` endpoints (traffic, exceptions, latency — the data the
spend report does not carry) and the `/global/predict/spend/fixed_duration`
forecast. Both reads are `POST` with the same `{start_date, end_date}` body
the spend report's window builds, so one `--days/--start/--end` answer serves
`usage report`, `usage activity` and `usage predict` alike.

- `usage activity --by user` (default) is
  `/global/activity/daily_active_users_and_spend` — daily active end users
  with the day's spend alongside; `--by model` is `/global/activity/model` —
  the day's `value` dict (model → requests) split client-side into one row
  per model per day, the way `spend --by tag` splits a day's tags;
  `--by exception` / `--by latency` are per model group
  (`/global/activity/exceptions|latency/<group>`, group URL-quoted so names
  with `/` stay one path segment) and refuse to run without `--model`, before
  the proxy is called.
- Row shapes vary across proxy versions, so normalization is tolerant the way
  every reader here is: `num_daily_active_users` / `active_users` / a scalar
  `value` all name the user count, dict `value` rows expand (a `None` model
  key is the day total, named `(all)`), the latency metrics flatten onto the
  day row, non-dict junk rows are dropped, dates are cut to YYYY-MM-DD and
  rows sort newest day first.
- `usage predict` posts the window (the *next* window of the same length is
  what the proxy forecasts from it) and normalizes the response: money fields
  (`spend`, `predicted_spend`, `estimated_spend`) coerced, the predicted
  dates kept, unknown/absent fields stayed absent, anything non-dict becomes
  nulls rather than a crash.
- Workflow: `usage report --by day` and `usage activity --by user --days 7`
  and `usage predict --days 7` send the identical window — the money view,
  the traffic view and the forecast of the same period, each one small
  response instead of a log download.
- The `POST` shape and the `value`-dict nesting were taken from the proxy's
  analytics endpoints; the family was not run live, so a differing live shape
  is a fixture and a normalize-tolerance tweak, not a crash.

## MCP gateway coverage (`mcp ...`, `keys --mcp-*`, v0.10.0: `core/mcp.py`)

Fixtures reproduce LiteLLM v1.106.3 (`tests/mcp_fixtures.py`):

| Fixture | Source (litellm/ in v1.106.3) |
|---|---|
| `mcp_server()` / `SERVERS` | `LiteLLM_MCPServerTable` (`models/mcp_server.py`) as `fetch_all_mcp_servers` returns it after `_redact_mcp_credentials` (`proxy/management_endpoints/mcp_management_endpoints.py`); config rows per `build_mcp_server_table` (`proxy/_experimental/mcp_server/mcp_server_manager.py`). Checked field-for-field against a live v1.106.3 `GET /v1/mcp/server`. |
| `health()` | `health_check_servers` — a bare `[{server_id, status}]` list. |
| `tool()` / `TOOLS` | `get_mcp_tools` — `{"tools": [Tool.model_dump(by_alias=True)]}`, names from `add_server_prefix_to_name` (`proxy/_experimental/mcp_server/utils.py`). |
| `GROUPS` | `get_mcp_access_groups` — `{"access_groups": sorted(...)}`. |
| `SESSIONS` / `session()` / `terminated()` | `MCPGatewaySessionsResponse`, `MCPGatewaySession`, `MCPGatewaySessionsTerminateResponse` (`types/mcp.py`), from `get_mcp_gateway_sessions_report` (`proxy/_experimental/mcp_server/server.py`). |
| `permission()` | `LiteLLM_ObjectPermissionTable` (`proxy/schema.prisma`) as `attach_object_permission_to_dict` (`proxy/management_helpers/object_permission_utils.py`) attaches it; matches a live v1.106.3 `/key/info`. |
| `key()` | `/key/list?return_full_object=true` rows from `_list_key_helper` (`proxy/management_endpoints/key_management_endpoints.py`), which attaches `object_permission`. |

- `mcp list` reads `/v1/mcp/server` and makes no server connection unless
  `--health` (then `/v1/mcp/server/health`); rows are `normalize` (name =
  alias or server_name, `source` config|db, URL origin only). No fixture
  secret (URL query, header, env var) reaches the output.
- `mcp info` resolves an alias/name to the id first and fetches
  `/v1/mcp/server/{id}`; output is `redact_server` (credential field names
  only). Unknown refs point at `mcp list`.
- `mcp health` exits 2 when any server is unhealthy and lists those first;
  named servers are sent as `server_ids`.
- `mcp tools` counts tools per server (longest label wins, so `ha_admin-x` is
  not filed under `ha`) and `--server` filters by id, alias or name.
- `mcp groups` lists group members and `allow_all_keys` servers; `mcp access`
  computes groups ∪ named servers ∪ open servers per key, shows keys with
  no grant as inherited only where a team, org or admin owner can grant (else `(none)`, since v0.11.0), honours the `no-mcp-servers` sentinel, filters by
  `--server`.
- `mcp add`: `--dry-run` prints the body with the credential masked (`**** (from
  $VAR)`) and sends nothing; the real POST carries the secret and the printed
  row does not. Refused before the proxy: `-` in name/alias, missing URL,
  stdio, reserved ids, unknown auth types, a credential without
  `--auth-type`, an unset `--auth-value-env`.
- `mcp update` PUTs only the flags given (`''` clears a list,
  `--no-allow-all-keys` sends `false`); nothing to change is an error. Config
  servers are refused by `update` and `delete`.
- `mcp delete` is dry-runnable, refuses without `--yes` off a TTY, and names
  the keys whose own grant still names the deleted server.
- `mcp sessions` / `sessions-close`: the selector is required and the prefix
  length checked client-side; dry-run, `--yes` gating, query params, and a
  clean error on the proxy's 403 for non-admin keys.
- `keys generate|update --mcp-groups/--mcp-servers` build `object_permission`
  (unknown group or server refused before the proxy; `none` → the opt-out
  sentinel; an MCP-only update is enough). `keys rotate` carries the grant
  without the old row id.
- Workflows: add a server → health → grant a key by server (the proxy's
  per-field merge simulated, devtools grant kept) → `mcp access` → delete
  names the stale grant; and incident triage: `mcp health` exit 2 →
  `mcp access --server <unhealthy>` names the affected keys.

## Guardrail coverage (`guardrails ...`, v0.11.0: `core/guardrails.py`)

Fixtures reproduce LiteLLM v1.106.3 (`tests/guardrail_fixtures.py`):

| Fixture | Source (litellm/ in v1.106.3) |
|---|---|
| `guardrail()` / `GUARDS` / `V2_LIST` | `GuardrailInfoResponse` / `ListGuardrailsResponse` (`types/guardrails.py`) as `list_guardrails_v2` and `get_guardrail_info` (`proxy/guardrails/guardrail_endpoints.py`) build them, masked by `get_masked_values` (`litellm_core_utils/litellm_logging.py`, reproduced by `proxy_mask`) |
| `V1_LIST` | `list_guardrails` → `_get_guardrails_list_response` (config.yaml only) |
| `created()` | `create_guardrail` → `GuardrailRegistry.add_guardrail_to_db` (`proxy/guardrails/guardrail_registry.py`): the request plus `guardrail_id`, unmasked |
| `deleted()` | `delete_guardrail_from_db`: `{"message": "Guardrail <id> deleted successfully"}` |
| `OVERVIEW` / `EMPTY_OVERVIEW` | `UsageOverviewResponse` / `_EMPTY_OVERVIEW` (`proxy/guardrails/usage_endpoints.py`, `guardrails_usage_overview`) |
| `DETAIL` | `UsageDetailResponse` (`guardrails_usage_detail`) |
| `LOGS` / `log_entry()` | `UsageLogsResponse` / `UsageLogEntry` (`guardrails_usage_logs`, `_usage_log_entry_from_row`) |
| `SUBMISSIONS` / `APPROVED` | `ListGuardrailSubmissionsResponse` (`list_guardrail_submissions`, `_row_to_submission_item`), `approve_guardrail_submission` |

- `guardrails list` is unchanged (config only); `--all` reads
  `/v2/guardrails/list` and tags rows `SRC=config|db`. No fixture secret (key,
  URL query) reaches any output, including the unmasked echo from `add`.
- `guardrails add`: dry-run prints the exact body and sends nothing. Refused
  before the proxy: a literal `--api-key`, a secret-named literal `--param`,
  bad modes.
- `guardrails update` PATCHes only the given fields (`default_on` inside
  `litellm_params`). A changed `mode`/integration is refused, as are config
  guardrails and "nothing to update".
- `guardrails delete`: dry-run, `--yes` gating, config refusal, keys whose
  metadata still lists the guardrail.
- `guardrails test`: passed / modified / blocked (exit 3, from a 4xx). Text can
  come from stdin. 404 and 401 are errors, not verdicts.
- `guardrails usage`: window params, exit 2 on `critical`, the empty overview,
  the per-guardrail detail by name, and the >366-day refusal before the proxy.
- `guardrails logs`: guardrail id, page size and action passed through. The
  `--limit` bound is checked, and snippets only appear with `--snippets`.
- `guardrails submissions/approve/reject`: redacted listing, approve gated by
  `--yes` and dry-runnable, reject ungated.
- Workflows: add (dry-run first) → test (blocked) → usage (critical) → turn
  `default_on` off → delete; and team review: submissions → approve → visible
  in `list --all`.
- MCP reviewer pin (`tests/test_mcp.py`): a team-less, org-less key whose
  owner is not an admin shows `(none)` / `reaches: []`. It still reaches
  `allow_all_keys` servers. Team, org and admin-owner keys show
  `(inherited: …)` with `inherits_from`. An unreadable user list assumes no
  admin. `users list` falls back to v1.106.3's `/user/list`.

## Routing resilience coverage (`fallbacks ...`, `models block|unblock`, `health latest|history`, v0.12.0: `core/fallbacks.py`, `core/health.py`)

- `health` with no subcommand still calls `GET /health` (`--model` passed
  through). `--model` before a subcommand is a usage error.
- `health latest`: calls `/health/latest` and `/v1/model/info`, never
  `/health`. Exit 2 only for a live, unpaused unhealthy deployment: `gone`
  rows (deleted deployments) and `blocked` rows don't fail it. A deployment
  never checked shows as `unknown`. `--unhealthy` filters. No secret from the
  upstream error reaches the output.
- `health history`: `model`, `status_filter`, `limit`, `offset` passed
  through, newest first, and a "more" hint when a page is full. A limit
  outside 1..1000 is refused before the proxy is called.
- `models list` shows PAUSED (`blocked`, `blocked_replicas`).
- `models block`: dry-run prints the exact body, it refuses without `--yes`
  off a TTY, and the confirmation names how many replicas keep serving (or
  "LAST serving replica"). Group names, config deployments and unknown ids
  are refused before the proxy. The DB row the proxy returns is never
  echoed. A 403 surfaces.
- `models unblock` is idempotent (no call when the deployment is already
  unpaused) and ungated.
- `fallbacks list`: rows from all three lists with `source`, filtered by
  type or by model (own rule plus `*`). `router show` includes the lists.
- `fallbacks show`: `GET /fallback/{model}` with `fallback_type` when the
  name has no `/` (`resolved_by: proxy`). For a slash-named group, the route
  isn't even tried. On a 404 (the real `{"detail": "Not Found"}` body) the
  chain is resolved locally from `/router/settings`
  (`core/fallbacks.effective_chain`: exact, bare, stripped, provider-prefixed,
  `*`). A 404 never prints "(none)". Any other error is an error.
- `fallbacks delete` of a slash-named group: exit 1, nothing sent (with or
  without `--yes`, and under `--dry-run`), and the alternatives named. A
  route-level 404 from `DELETE` is an error, never "deleted".
- Slash-named groups in bodies and queries (`fallbacks set`, `health history
  --model`, `models block` by id) are unaffected. A slash-named group name
  given to `models block` is refused with its ids.
- `health latest` / `health history` tables keep a multi-line upstream error
  on one row; `--json` keeps the newlines.
- `fallbacks set`: the exact dry-run body, the replaced chain in the output,
  and refusals before the proxy for unknown groups, self-fallback and
  config-owned lists. The proxy's `STORE_MODEL_IN_DB` 400 surfaces.
- `fallbacks delete`: `--yes` gate, a dry-run with the query, the `*`
  catch-all that still covers the model named, and unknown or config-owned
  rules refused.
- `fallbacks test`: the chain is resolved like `show` (a slash-named group
  is tested off its `/router/settings` rule), the mock flag per type, `failed_over` (exit 0) from the
  `x-litellm-model-id` header, `not_triggered` and `chain_failed` (exit 2,
  error redacted), no chain → an error with no completion sent, 401 → an
  error rather than a verdict, and dry-run sends nothing.
- `drift` exits 2 on a DB-only fallback rule. `fleet diff` compares chains.
- Workflows: a backend incident (`health latest` → `health history` →
  `models block` → `fallbacks set` → `fallbacks test` → `health latest`
  passes → `models unblock`), and a fallback set through the API showing as
  drift until the config in git says the same.

## Response-cache coverage (`cache ...`, v0.13.0: `core/cache.py`)

None of the `/cache/*` shapes could be checked against a live proxy: every
route of the family is proxy-admin (`route_checks._raise_admin_only_route_exception`)
and the house key is not one — the live v1.106.3 proxy answered the 401
`ADMIN_DENIED` body reproduced in the fixtures, which is the one live-captured
shape. Everything else comes from the v1.106.3 source, cited per fixture.

Fixtures reproduce LiteLLM v1.106.3 (`tests/cache_fixtures.py`):

| Fixture | Source (litellm/ in v1.106.3) |
|---|---|
| `ping_redis()` / `ping_local()` / `ping_no_cache_text()` | `cache_ping` (`proxy/caching_routes.py`): `CachePingResponse` (`types/caching.py`) — `litellm_cache_params` is a JSON *string* of the masked `vars(litellm.cache)` (the facade holds type/ttl/namespace, not the connection); `health_check_cache_params` is `HealthCheckCacheParams` over the backend's vars (host/port live inside `redis_kwargs`); no cache → 503 `ProxyException` whose message is a `safe_dumps` string |
| `proxy_mask()` | `SensitiveDataMasker.mask_value` (`litellm_core_utils/sensitive_data_masker.py`): 4+4 characters visible — what the proxy leaves of a credential; the CLI masks fully |
| `redis_info()` | `cache_redis_info` (`proxy/caching_routes.py`): `num_clients` (-1 + placeholder when CLIENT LIST is restricted), client rows, and redis-py's `info()` dict with `dbN` keyspace entries |
| `service_unhealthy_text()` / `cache_delete_failed_text()` | the handlers' `except Exception` wrapping: info/flushall re-raise every failure (their own inner HTTPExceptions included) as 503 `Service Unhealthy (<inner>)`; delete rewraps as 500 `Cache Delete Failed(<inner>)` |
| `settings_response()` / `settings_updated()` | `get_cache_settings` / `update_cache_settings` (`proxy/management_endpoints/cache_settings_endpoints.py`): `CacheSettingsResponse` — `current_values` = decrypted DB row ⊕ REDIS_* env, url precedence applied, `redis_type` derived, credentials as `***REDACTED***` (`_redact_credentials`); `CacheSettingsField` metadata from `types/management_endpoints/cache_settings_endpoints.py` |
| `cache_test_ok()` / `cache_test_failed()` / `cache_test_not_redis()` | `test_cache_connection` → `RedisCache.test_connection` (`caching/redis_cache.py`) — always HTTP 200 |
| `admin_denied_body()` | the live-captured 401 body (house v1.106.3 proxy, 2026-10-25) |

- `cache ping`: exit 0 with the params table (facade + backend, where the
  connection lives); exit 2 on the 503 (no cache / unhealthy) with the
  redacted error; a non-redis cache shows "no ping / no set". The admin 401
  is an error, never a verdict. No fixture secret reaches any output.
- `cache info`: the curated summary (version, memory, maxmemory policy,
  hit rate, evictions, total keys summed over the keyspace) and the full
  INFO + clients in `--json`; `CLIENT LIST` unavailability is flagged.
- `cache settings`: the redacted current_values table; sentinel/cluster
  `redis_type` derivation; url precedence (a stored url hides host/port).
- `cache settings test`: the merged body (markers preserved for the proxy to
  restore), exit 0 on success / 2 on failure, the not-redis message, dry-run
  sends nothing, and refusals (no `--set`, bad `--set`, literal secret).
- `cache settings update`: the merged POST body (nothing dropped, `redis_type`
  never re-sent), the dry-run body, the anti-replay warning when a target
  change drops the stored password (and its absence when a new credential
  rides along), the `--yes` gate + refusal text when the proxy reports no
  stored settings (config.yaml owns the cache), the STORE_MODEL_IN_DB 500, and
  the live-target guard (settings naming another Redis than `cache ping`'s:
  `show` warns, `update` refuses without `--set host=` or `--yes`, no check
  when the ping 503s).
- `cache delete`: dry-run body, `--yes` gate, multi-key body, and the
  rewrapped 500 error text. `cache flushall`: dry-run, `--yes` gate, and
  the wrapped 503 shapes.
- Workflows: stale-response invalidation (ping → info → settings → delete);
  re-pointing the cache (test with credentials → update → the warning when
  the credential is missing); flushall after a prompt change.
- Subprocess (`_resolve_cli`): `cache --help` lists every verb, an
  unreachable proxy fails loudly, and a literal `--set password` is refused
  with the `os.environ/NAME` pointer without any proxy contact.

## Tag-table coverage (`tags list/update/delete`, v0.14.0: `core/tags.py`)

The tag *table* (`/tag/*` — LiteLLM's Tag Management) completes the chargeback
story: keys carry tags, `spend --by tag` bills per tag, and a table row gives
the tag itself a `budget_id` the proxy applies to every request carrying the
tag, across all the keys riding it. The endpoints are `GET /tag/list`,
`POST /tag/update` (an upsert — there is no `/tag/create`) and
`POST /tag/delete` (body `{"tags": [...]}`); the family was not run live, and
the readers are tolerant of the envelope shapes the other list commands
already handle, so a differing live shape is a fixture, not a crash.

- `tags list`: every envelope (bare list, `{"tags": [...]}`, `{"data": [...]}`,
  `None`, junk keys) and items as table rows or bare tag-name strings
  (config-declared names show only their name, no invented fields); the name
  is read off `tag` / `tag_id` / `name`, and a nested `litellm_budget_table`
  budget surfaces as `budget_id`.
- `tags update`: dry-run prints the exact request (the current row's fields
  merged in, each flag overriding — `/tag/update` replaces the whole row, as
  `/key/update` does for keys), a name not in the list is created by the
  upsert and the output says "created", a flagless call is refused before the
  proxy, and `--models` / `--keys` go through the same comma-parser as
  `--tags`.
- `tags delete`: an unknown tag is refused pointing at `tags list`, off-TTY
  without `--yes` is refused, dry-run prints `{"tags": [<tag>]}` and the real
  call posts exactly that.
- Workflow: the chargeback loop end to end — `keys generate --tags` puts the
  tag on the key, `tags update --budget-id` stores the budget on the tag
  table row, `spend --by tag` bills per tag (tagged row and `(untagged)`) and
  `tags list` shows the stored budget.

## Logging-callback coverage (`callbacks list/config/add/delete`, v0.15.0: `core/callbacks.py`)

The proxy keeps its logging integrations in two views the admin API exposes and
this CLI never could reach before: the `CallbacksByType` runtime view
(`GET /callbacks/list` — the `logging_callback_manager.get_callbacks_by_type()`
output) and the stored one (`GET /get/config/callbacks`, `proxy_server.get_config`).
The mutations are `POST /config/update` (partial sections, `success_callback`
unioned, `environment_variables` encrypted at rest and merged per key) and
`POST /config/callback/delete` (only the stored `success_callback` list, name
lower-cased). The fixtures (`tests/callback_fixtures.py`) reproduce the
v1.106.3 shapes and name the source function of each; the mutating bodies were
not run live (admin-only with the DB required — the fixtures carry the 400 the
proxy raises before the write).

- `callbacks list`: canonical active names per event type; scalar and missing
  list members tolerated.
- `callbacks config`: one row per callback with its source (`stored` /
  `runtime`), `type` defaulted, and every credential-named variable masked — on
  the admin reply, whose values are real, and the non-admin reply, whose are
  `REDACTED` already. `available` lists the addable callbacks and the variables
  each expects; `--alerts` adds the alerting rows, slack webhook masked.
- `callbacks add dry-run`: the body is exactly what the real call sends, with
  the resolved `os.environ/NAME` secrets printed as `****` (the plain,
  non-secret values are not masked — they are needed for checking).
- `callbacks add`: only `success_callback` is sent (the proxy unions it;
  anything else in `litellm_settings` would be a replace) with
  `environment_variables` when `--env` values were given; an already-configured
  name, a read-only runtime name and a blank name are refused client-side.
- `callbacks delete dry-run`: prints `{"callback_name": <lower-cased>}` and
  sends nothing. The real call posts exactly that after `--yes`.
- `callbacks delete` refusals are the proxy's own limits, said out loud: no
  stored row matches, the row is runtime (`read_only`), or the row is a
  failure / success_and_failure callback (`/config/callback/delete` only
  removes from `success_callback`).
- Workflow: the stored view is the view of record — it drives the add's
  "already configured" refusal, the dry-run body, the `--yes` gate and, after
  the delete, the agreement of both views on what is left.

## Per-request trace coverage (`logs get`, v0.17.0: `core/logs.py`)

The paged log route (`GET /spend/logs/v2`, what `logs list` / `logs summary`
read) leaves out the `request`/`response` columns — the payload fields that
OOM-killed the unpaged route. The proxy serves one request's full row (the
columns the Admin UI's request drawer reads) on
`GET /spend/log/{request_id}`; the fixtures here reproduce that row with
JSON-string payloads carrying an auth header, an `x-api-key`, a token inside
a plain-text field and an `os.environ/` reference.

- `detail_path` quotes the request id into the path segment (a proxy that
  reads it bare would route `…/log/a/b` elsewhere) and refuses an empty id
  before the proxy is called.
- `unwrap` tolerates the shapes seen across proxy versions: a bare row,
  `{"result": …}` / `{"log": …}` / `{"data": …}`, or a one-element list; a
  list, `None` or a scalar with no row in it is `None` — the CLI says "no
  request with that id in the log" instead of showing a junk shape.
- `payload` parses the JSON-*string* columns (an unparsable one stays as
  text, tokens scrubbed) and `redact` masks values under credential-named
  keys at any depth (`authorization`/`x-api-key` headers, anything whose
  name carries a credential segment) while keeping `os.environ/NAME` refs
  (they name a variable, not a secret) and *not* treating bare `key` names
  as credentials (`key_alias`, `model_group` stay readable); any `sk-…`
  token seen inside a payload string is masked in place.
- `detail` is the `logs list` `normalize` row plus the end time, the call's
  recorded status and the two redacted payloads; absent columns are `None`.
- The command pins the path `/spend/log/<id>`, turns a 404 into a pointer at
  `logs list` (the log is written asynchronously and only kept for a while),
  and supports `--no-payload`; every output (`--json` and human) carries no
  secret — asserted against the fixture header and key material.
- Workflow: a row from `logs list` (hash-named caller, no payloads) becomes
  its full trace under the same request id — the hash still hidden, the
  payloads' auth header masked.

## Audit log coverage (`audit list` / `audit show`, v0.18.0: `core/audit.py`)

The proxy records one row per admin-route mutation into `LiteLLM_AuditLogTable`
and serves them on `GET /audit/logs` (page/page_size/start_date/end_date, filters
`action` / `table_name` / `object_id`) — the Admin UI's Audit Logs tab. There is
no get-one route, so `audit show` is the same list with the `object_id` filter.

- `fetch` builds the paged GET: page and page_size clamped to the endpoint's
  bounds (`page ge=1`, `page_size ge=1, le=100`), filters sent only when asked,
  and `--days` becomes a server-side `start_date` (a YYYY-MM-DD the datetime
  route accepts). The friendly names (`key`, `team`, `budget`, `model`, …) map
  back to their Prisma models for `table_name`; anything else is refused
  before the proxy sees a filter that could match nothing.
- The envelope is read tolerantly ({"results": …}, {"data": …}, bare list); a
  missing count falls back to the rows returned, and a meta-less dict stays
  usable.
- Rows: `action` lowercased, the Prisma `table` named the way admins name it
  (`LiteLLM_VerificationTokenTable` → `key`) with `table_name` read as the
  same field (some proxies repeat it), timestamps parsed like the spend log's
  (naive UTC datetimes or ISO strings or epoch seconds) and printed ISO, and
  unknown tables keep their own name (a plugin's model rows still list).
- `diff_of` parses the JSON-*string* `object_diff` column both ways it is
  written: `{"before": …, "after": …}` for a diff-recorded change, or the
  object whole (then `before` stays empty — with a note — rather than being
  invented, and `after` is the state the change moved to, including for a
  create). Unparsable diffs stay as text, scrubbed.
- Secrets: the diff and the `request_metadata` column can quote what was
  stored — `redact` masks values under credential-named keys at any depth (an
  `os.environ/NAME` ref stays), any `sk-…` token inside a string is masked in
  place, and `changed_by_api_key` is never exported at all. Both outputs
  (`--json` and human) carry no key material — asserted against the fixtures.
- The commands: `audit list` filters and pages like the endpoint; `audit show`
  turns an empty result into "no audit rows for object …" with the reason
  (audit logging has to be on in the proxy, and retention kept the row)
  instead of an empty table; proxy errors (401 and the rest) come out as the
  status and LiteLLM's own text.
- Workflow: a row from `audit list --json` names its object; `audit show` on
  that object carries the state either side of the newest change.

## Results

`pytest tests --cov=cli_anything --cov-fail-under=70 -q`: 573 passed, 95.15% coverage (v0.20.0; the router-strategy units and commands — 6 unit tests in `tests/test_core.py`, 7 e2e/workflow tests in `tests/test_full_e2e.py`, `core/router.py` 100%). `pytest tests --cov=cli_anything --cov-fail-under=70 -q`: 560 passed, 95.10% coverage (v0.19.0; the models-update units and commands — 7 unit tests in `tests/test_core.py`, 8 e2e tests plus 1 workflow test in `tests/test_full_e2e.py`, `core/models.py` 99%). v0.18.0: 542 passed, 95.03% (the audit-log units and commands — 18 unit tests, 11 e2e/workflow tests, `core/audit.py` 100%). v0.17.0: 506 passed, 94.91% (the per-request-trace units and commands — 9 unit tests, 7 e2e/workflow tests, `core/logs.py` 95%). v0.16.0: 489 passed, 94.89% (the usage-analytics units and commands — 13 unit tests, 8 e2e/workflow tests, `core/usage.py` 98%). v0.15.0: the callback units and commands in `tests/test_core.py` and `tests/test_full_e2e.py` — 11 unit tests, 8 e2e/workflow tests, `core/callbacks.py` 99%). `ruff check cli_anything/` and `ruff format --check cli_anything/` (the CI scope) are clean, and so are `tests/test_cache.py` and `tests/cache_fixtures.py`, along with the MCP, guardrail and resilience test files. A repo-wide `ruff check .` (ruff 0.17.2) still reports the findings in `tests/test_core.py` / `tests/test_full_e2e.py` that predate this release, and `ruff format --check .` the same 5 files as main.

(v0.13.0: 428 passed, 94% coverage — the cache units, commands and workflows in `tests/test_cache.py`, `core/cache.py` 100%. v0.12.0: 374 passed, 94% coverage. v0.11.0: 310 passed, 92%. v0.10.0: 262 passed, 90.3%. v0.9.0: 190 passed, 87.9% coverage.)
