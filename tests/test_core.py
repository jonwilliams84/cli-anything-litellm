"""Unit tests for the DB-model management core (models add / models delete)."""

from __future__ import annotations

import hashlib
import json

import pytest

from cli_anything.litellm.core import models as m

from test_harness import dep


# ── new_deployment ────────────────────────────────────────────────────────


def test_new_deployment_minimal_body():
    out = m.new_deployment("qwen", "hosted_vllm/qwen")
    assert out == {"model_name": "qwen", "litellm_params": {"model": "hosted_vllm/qwen"}}


def test_new_deployment_with_params():
    out = m.new_deployment(
        "qwen",
        "hosted_vllm/qwen",
        api_base="http://n1:8000/v1",
        api_key="os.environ/K",
        mode="chat",
        max_input_tokens=131072,
    )
    assert out == {
        "model_name": "qwen",
        "litellm_params": {
            "model": "hosted_vllm/qwen",
            "api_base": "http://n1:8000/v1",
            "api_key": "os.environ/K",
        },
        "model_info": {"mode": "chat", "max_input_tokens": 131072},
    }


@pytest.mark.parametrize("bad", [("", "openai/gpt-4o"), ("qwen", ""), (None, None)])
def test_new_deployment_requires_name_and_model(bad):
    with pytest.raises(ValueError, match="--name.*--model|--model.*--name"):
        m.new_deployment(*bad)


# ── resolve_model_target ──────────────────────────────────────────────────


def test_resolve_target_by_id_names_the_deployment():
    t = m.resolve_model_target([dep(1), dep(2, db=True)], "node-2")
    assert t["by"] == "id" and t["matches"] == ["node-2"] and t["db_model"] is True


def test_resolve_target_by_name_and_flags_db_replica():
    t = m.resolve_model_target([dep(1), dep(2, db=True)], "qwen")
    assert t["by"] == "model_name" and t["matches"] == ["qwen"] and t["db_model"] is True


def test_resolve_target_prefers_id_and_reports_non_db():
    t = m.resolve_model_target([dep(1)], "node-1")
    assert t["by"] == "id" and t["db_model"] is False


def test_resolve_target_unknown_is_none():
    assert m.resolve_model_target([dep(1)], "nope") is None
    assert m.resolve_model_target([], "") is None


# ── update_request (models update) ────────────────────────────────────────


def test_update_request_carries_only_the_edits():
    body, changed = m.update_request(dep(2, db=True), model="hosted_vllm/qwen2", api_base="http://n9:9000/v1")
    assert body == {
        "model_id": "node-2",
        "litellm_params": {"model": "hosted_vllm/qwen2", "api_base": "http://n9:9000/v1"},
    }
    assert sorted(changed) == ["api_base", "model"]


def test_update_request_info_edits_landed_in_model_info():
    body, _ = m.update_request(dep(2, db=True), mode="embedding", max_input_tokens=262144)
    assert body == {
        "model_id": "node-2",
        "model_info": {"mode": "embedding", "max_input_tokens": 262144},
    }


def test_update_request_one_group_per_edit_location():
    body, _ = m.update_request(dep(2, db=True), model="hosted_vllm/qwen2", mode="embedding")
    assert body["litellm_params"] == {"model": "hosted_vllm/qwen2"}
    assert body["model_info"] == {"mode": "embedding"}


def test_update_request_never_re_sends_the_rest_of_the_row():
    """The merge-over-stored-row semantics: api_key and extra_body stay as they
    are server-side, and the masked values /model/info never returns are not
    clobbered — the body carries the edits only."""
    d = dep(2, db=True)
    body, _ = m.update_request(d, api_base="http://n9:9000/v1")
    assert body["litellm_params"] == {"api_base": "http://n9:9000/v1"}
    assert "extra_body" not in body["litellm_params"]


def test_update_request_no_change_returns_none():
    body, changed = m.update_request(dep(2, db=True), api_base="http://n2:8000/v1")
    assert body is None and changed == []


def test_update_request_no_flags_at_all_returns_none():
    body, changed = m.update_request(dep(2, db=True))
    assert body is None and changed == []


@pytest.mark.parametrize("flag", ["model", "api_base", "api_key"])
def test_update_request_rejects_empty_values_before_the_proxy(flag):
    kw = {flag: "" if flag == "model" else ""}  # every flag rejects the empty string
    with pytest.raises(ValueError, match="empty"):
        m.update_request(dep(2, db=True), **kw)


# ── users ─────────────────────────────────────────────────────────────────

from cli_anything.litellm.core import users as u


def user(i, role="internal_user", teams=("eng",), email=None, spend=1.5):
    return {
        "user_id": f"u{i}",
        "user_email": email or f"u{i}@corp.io",
        "user_role": role,
        "teams": list(teams),
        "spend": spend,
        "max_budget": 10,
    }


def test_normalize_names_the_human_fields():
    row = u.normalize(user(1, teams=("eng", "ops"), spend=1.23456))
    assert row == {
        "user_id": "u1",
        "email": "u1@corp.io",
        "role": "internal_user",
        "teams": ["eng", "ops"],
        "max_budget": 10,
        "rpm_limit": None,
        "tpm_limit": None,
        "blocked": None,
        "spend": 1.2346,
        "models": None,
    }


def test_new_user_minimal_never_mints_a_key():
    out = u.new_user(user_id="svc-bot", email="svc@corp.io")
    assert out == {"user_id": "svc-bot", "user_email": "svc@corp.io", "auto_create_key": False}


def test_new_user_full_body():
    out = u.new_user(
        user_id="svc-bot", role="proxy_admin_viewer", teams="a, b", max_budget=5.0, rpm=10, tpm=1000
    )
    assert out == {
        "user_id": "svc-bot",
        "user_role": "proxy_admin_viewer",
        "teams": ["a", "b"],
        "max_budget": 5.0,
        "rpm_limit": 10,
        "tpm_limit": 1000,
        "auto_create_key": False,
    }


@pytest.mark.parametrize("bad", [("", ""), (None, None), (None, "")])
def test_new_user_requires_id_or_email(bad):
    with pytest.raises(ValueError, match="--user-id.*--email|--email.*--user-id"):
        u.new_user(*bad)


def test_new_user_rejects_unknown_role_before_the_proxy():
    with pytest.raises(ValueError, match="unknown --role 'root'.*LiteLLM roles"):
        u.new_user(user_id="x", role="root")


def test_update_user_targets_the_id_and_drops_auto_create_key():
    body = u.update_user(user_id="svc-bot", teams="a,b")
    assert body == {"user_id": "svc-bot", "teams": ["a", "b"]}


def test_update_user_requires_a_target():
    with pytest.raises(ValueError, match="identify the user"):
        u.update_user()


# ── resolve_user_target ───────────────────────────────────────────────────


def test_target_resolved_by_user_id_preferring_the_exact_match():
    t = u.resolve_user_target([user(1), user(2)], "u2")
    assert t["by"] == "user_id" and t["matches"] == ["u2"] and t["user"]["user_id"] == "u2"


def test_target_resolved_by_unique_email():
    t = u.resolve_user_target([user(1)], "u1@corp.io")
    assert t["by"] == "user_email" and t["matches"] == ["u1"]


def test_target_ambiguous_email_is_refused_not_guessed():
    assert (
        u.resolve_user_target(
            [user(1), user(2, email="same@corp.io"), user(3, email="same@corp.io")], "same@corp.io"
        )
        is None
    )


def test_target_unknown_or_empty_is_none():
    assert u.resolve_user_target([user(1)], "ghost") is None
    assert u.resolve_user_target([user(1)], "") is None


# ── teams ─────────────────────────────────────────────────────────────────

from cli_anything.litellm.core import teams as t


def team(i, alias=None, members=1, blocked=None, teams_alias=None):
    return {
        "team_id": f"t-{i}",
        "team_alias": teams_alias or alias or f"team-{i}",
        "members_with_roles": [{"user_id": f"u{j}"} for j in range(members)],
        "spend": 2.25,
        "max_budget": 50,
        "blocked": blocked,
    }


def test_team_normalize_names_the_human_fields():
    row = t.normalize(team(1, members=2, teams_alias="eng"))
    assert row == {
        "team_id": "t-1",
        "alias": "eng",
        "members": 2,
        "spend": 2.25,
        "max_budget": 50,
        "rpm_limit": None,
        "tpm_limit": None,
        "models": None,
        "blocked": None,
    }


def test_new_team_minimal_pinned_id():
    out = t.new_team("eng", "team-eng")
    assert out == {"team_alias": "eng", "team_id": "team-eng"}


def test_new_team_full_body_splits_models_and_members():
    out = t.new_team(
        "eng",
        models="qwen, embed",
        max_budget=50.0,
        rpm=100,
        tpm=20000,
        budget_duration="30d",
        members=("u1", "new@corp.io"),
        member_role="admin",
    )
    assert out == {
        "team_alias": "eng",
        "models": ["qwen", "embed"],
        "max_budget": 50.0,
        "rpm_limit": 100,
        "tpm_limit": 20000,
        "budget_duration": "30d",
        "members_with_roles": [
            {"user_id": "u1", "team_member_role": "admin"},
            {"user_email": "new@corp.io", "team_member_role": "admin"},
        ],
    }


def test_new_team_requires_an_alias():
    with pytest.raises(ValueError, match="--alias"):
        t.new_team(None)


def test_new_team_rejects_unknown_member_role_before_the_proxy():
    with pytest.raises(ValueError, match="unknown --member-role 'owner'.*admin, user"):
        t.new_team("eng", members=("u1",), member_role="owner")


def test_update_team_targets_the_id_and_omits_unset():
    out = t.update_team("t-1", alias="eng", models="qwen, embed", max_budget=20.0)
    assert out == {"team_id": "t-1", "team_alias": "eng", "models": ["qwen", "embed"], "max_budget": 20.0}


def test_update_team_requires_a_target_and_something_to_change():
    with pytest.raises(ValueError, match="identify the team"):
        t.update_team("")
    with pytest.raises(ValueError, match="nothing to update"):
        t.update_team("t-1")


def test_member_entry_by_name_and_email():
    assert t.member_entry("svc-bot") == {"user_id": "svc-bot"}
    assert t.member_entry("svc@corp.io", "admin") == {
        "user_email": "svc@corp.io",
        "team_member_role": "admin",
    }
    with pytest.raises(ValueError, match="user name or email"):
        t.member_entry("")


# ── resolve_team_target ───────────────────────────────────────────────────


def test_team_target_resolved_by_id_preferring_the_exact_match():
    # 't-1' is also a team_alias elsewhere, but an exact team_id wins.
    res = t.resolve_team_target([team(1), team(2, teams_alias="t-1")], "t-1")
    assert res["by"] == "team_id" and res["matches"] == ["t-1"] and res["team"]["team_id"] == "t-1"


def test_team_target_resolved_by_unique_alias_names_the_team_id():
    res = t.resolve_team_target([team(1), team(2)], "team-2")
    assert res["by"] == "team_alias" and res["matches"] == ["t-2"] and res["team"]["team_id"] == "t-2"


def test_team_target_ambiguous_alias_is_refused_not_guessed():
    assert t.resolve_team_target([team(1, teams_alias="dup"), team(2, teams_alias="dup")], "dup") is None


def test_team_target_unknown_or_empty_is_none():
    assert t.resolve_team_target([team(1)], "ghost") is None
    assert t.resolve_team_target([team(1)], "") is None


# ── budgets ───────────────────────────────────────────────────────────────

from cli_anything.litellm.core import budgets as b


def budget_row(i, **kw):
    return {
        "budget_id": f"bud-{i}",
        "max_budget": 100.0,
        "soft_budget": None,
        "tpm_limit": 20000,
        "rpm_limit": 60,
        "max_parallel_requests": None,
        "budget_duration": "30d",
        "model_max_budget": None,
        "created_at": "2026-10-02T00:00:00",
        **kw,
    }


def test_as_rows_tolerates_list_and_envelopes():
    rows = [budget_row(1)]
    assert b.as_rows(rows) == rows
    assert b.as_rows({"data": rows}) == rows
    assert b.as_rows({"budgets": rows}) == rows
    assert b.as_rows({}) == [] and b.as_rows(None) == []


def test_normalize_keeps_the_limit_fields():
    row = b.normalize(budget_row(1, model_max_budget={"gpt-4o": 0.01}))
    assert row == {
        "budget_id": "bud-1",
        "max_budget": 100.0,
        "soft_budget": None,
        "budget_duration": "30d",
        "tpm_limit": 20000,
        "rpm_limit": 60,
        "max_parallel_requests": None,
        "model_max_budget": {"gpt-4o": 0.01},
    }


def test_new_budget_minimal_body_needs_something_to_cap():
    assert b.new_budget("bud-1", max_budget=100) == {"budget_id": "bud-1", "max_budget": 100}
    with pytest.raises(ValueError, match="something to cap"):
        b.new_budget("bud-1")


def test_new_budget_full_body_including_per_model_caps():
    out = b.new_budget(
        "bud-1",
        max_budget=100,
        soft_budget=90,
        rpm=60,
        tpm=20000,
        parallel=5,
        duration="30d",
        model_max_budget='{"gpt-4o": 0.01, "qwen": 0.05}',
    )
    assert out["budget_id"] == "bud-1"
    assert out["soft_budget"] == 90 and out["max_parallel_requests"] == 5
    assert out["budget_duration"] == "30d"
    assert out["model_max_budget"] == {"gpt-4o": 0.01, "qwen": 0.05}


def test_new_budget_accepts_a_dict_and_rejects_bad_json():
    assert b.new_budget(max_budget=1, model_max_budget={"qwen": 0.5}) == {
        "max_budget": 1,
        "model_max_budget": {"qwen": 0.5},
    }
    with pytest.raises(ValueError, match="--model-max-budget"):
        b.new_budget(max_budget=1, model_max_budget="not json")
    with pytest.raises(ValueError, match="--model-max-budget"):
        b.new_budget(model_max_budget='["not","an","object"]')


def test_update_budget_targets_the_id_and_omits_unset():
    out = b.update_budget("bud-1", max_budget=200.0, duration="7d")
    assert out == {"budget_id": "bud-1", "max_budget": 200.0, "budget_duration": "7d"}


def test_update_budget_requires_id_and_something_to_change():
    with pytest.raises(ValueError, match="identify the budget"):
        b.update_budget("", max_budget=1)
    with pytest.raises(ValueError, match="something to cap"):
        b.update_budget("bud-1")


def test_resolve_budget_target_is_an_exact_id_check():
    res = b.resolve_budget_target([budget_row(1), budget_row(2)], "bud-2")
    assert res["by"] == "budget_id" and res["matches"] == ["bud-2"] and res["budget"]["budget_id"] == "bud-2"
    assert b.resolve_budget_target([budget_row(1)], "ghost") is None
    assert b.resolve_budget_target([budget_row(1)], "") is None


def test_budget_delete_body_uses_id_not_budget_id():
    # /budget/delete is the one endpoint of the family that says `id`.
    assert b.DELETE_KEY == "id"


# ── customers ─────────────────────────────────────────────────────────────

from cli_anything.litellm.core import customers as cu


def customer(i, **kw):
    return {
        "user_id": f"cust-{i}",
        "alias": kw.pop("alias", f"cust-{i}"),
        "spend": 0.91234,
        "max_budget": 20,
        "budget_id": None,
        "tpm_limit": 500,
        "rpm_limit": 10,
        "blocked": False,
        **kw,
    }


def test_customers_as_rows_tolerates_list_and_envelopes():
    rows = [customer(1)]
    assert cu.as_rows(rows) == rows
    assert cu.as_rows({"customers": rows}) == rows
    assert cu.as_rows({"data": rows}) == rows
    assert cu.as_rows({}) == [] and cu.as_rows(None) == []


def test_customer_normalize_rounds_spend():
    row = cu.normalize(customer(1))
    assert row == {
        "user_id": "cust-1",
        "alias": "cust-1",
        "spend": 0.9123,
        "max_budget": 20,
        "budget_id": None,
        "tpm_limit": 500,
        "rpm_limit": 10,
        "blocked": False,
    }


def test_new_customer_minimal_needs_some_id():
    assert cu.new_customer("cust-x") == {"user_id": "cust-x"}
    assert cu.new_customer(alias="acme") == {"alias": "acme"}


def test_new_customer_full_body():
    out = cu.new_customer("cust-x", alias="acme", max_budget=20.0, budget_id="bud-1", rpm=10, tpm=500)
    assert out == {
        "user_id": "cust-x",
        "alias": "acme",
        "max_budget": 20.0,
        "budget_id": "bud-1",
        "rpm_limit": 10,
        "tpm_limit": 500,
    }


def test_new_customer_refuses_an_id_nobody_knows():
    # The proxy generates a user_id when both are missing — an unnamed end
    # user is an audit dead end, exactly like an implicitly minted key.
    with pytest.raises(ValueError, match="--user-id.*--alias|--alias.*--user-id"):
        cu.new_customer()


def test_update_customer_targets_the_id_and_omits_unset():
    assert cu.update_customer("cust-x", max_budget=30.0) == {"user_id": "cust-x", "max_budget": 30.0}


def test_update_customer_requires_a_target_and_something_to_change():
    with pytest.raises(ValueError, match="identify the customer"):
        cu.update_customer("", max_budget=1)
    with pytest.raises(ValueError, match="nothing to update"):
        cu.update_customer("cust-x")


def test_ids_body_speaks_plural():
    assert cu.ids_body(["cust-1"]) == {"user_ids": ["cust-1"]}
    assert cu.ids_body("cust-1") == {"user_ids": ["cust-1"]}
    assert cu.DELETE_KEY == "user_ids"
    with pytest.raises(ValueError, match="no customer"):
        cu.ids_body([])


def test_customer_target_resolved_by_user_id_preferring_the_exact_match():
    # 'cust-1' is also another customer's alias, but an exact user_id wins.
    res = cu.resolve_customer_target([customer(1), customer(2, alias="cust-1")], "cust-1")
    assert res["by"] == "user_id" and res["matches"] == ["cust-1"] and res["customer"]["user_id"] == "cust-1"


def test_customer_target_resolved_by_unique_alias_names_the_user_id():
    res = cu.resolve_customer_target([customer(1, alias="acme"), customer(2, alias="acme-2")], "acme-2")
    assert res["by"] == "alias" and res["matches"] == ["cust-2"]


def test_customer_target_ambiguous_alias_is_refused_not_guessed():
    assert cu.resolve_customer_target([customer(1, alias="acme"), customer(2, alias="acme")], "acme") is None


def test_customer_target_unknown_or_empty_is_none():
    assert cu.resolve_customer_target([customer(1)], "ghost") is None
    assert cu.resolve_customer_target([customer(1)], "") is None


# ── logs ──────────────────────────────────────────────────────────────────

from cli_anything.litellm.core import logs as lg


def log(i=1, **kw):
    row = {
        "request_id": f"req-{i}",
        "call_type": "/chat/completion",
        "model": "bedrock/qwen-2.5",
        "model_group": "qwen",
        "api_key": "b" * 64,
        "user": "svc-bot",
        "team_id": "eng",
        "prompt_tokens": 100,
        "completion_tokens": 50,
        "spend": 0.000012,
        "startTime": f"2026-10-11T00:0{i}:00",
        "endTime": f"2026-10-11T00:0{i}:02",
        "cache_hit": False,
        "metadata": {"user_api_key_alias": "svc"},
    }
    row.update(kw)
    return row


def test_latency_ms_from_start_end_and_skips_missing_end():
    assert lg.latency_ms(log()) == 2000.0
    bad = log(endTime=None, end_time=None)
    assert lg.latency_ms(bad) is None


def test_latency_ms_falls_back_to_proxy_latency_and_tolerates_shapes():
    assert lg.latency_ms(log(start_time="2026-10-11T01:00:00Z")) == 2000.0
    assert lg.latency_ms(log(startTime="2026-10-11", endTime="2026-10-11", ending_latency_s=1.25)) == 1250.0
    assert lg.latency_ms(log(startTime=1792000000, endTime=1792000001)) == 1000.0


def test_normalize_names_caller_never_the_hash():
    aliases = {"b" * 64: "svc"}
    n = lg.normalize(log(spend=1.2345678), aliases)
    assert n["request_id"] == "req-1" and n["model"] == "qwen" and n["caller"] == "svc"
    assert n["total_tokens"] == 150 and n["spend"] == 1.234568 and n["latency_ms"] == 2000.0
    assert "b" * 64 not in json.dumps(n)


def test_normalize_calls_gone_unknown_keys():
    assert lg.normalize(log())["caller"] == "svc (gone)"
    n = lg.normalize(log(metadata={}, user=None), {})
    assert n["caller"] == "(unknown bbbbbbbbbb...)"
    assert lg.normalize(log(api_key=None, metadata={}), {})["caller"] is None


def test_normalize_utc_when():
    assert lg.normalize(log())["when"] == "2026-10-11T00:01:00+00:00"


def test_naive_start_time_is_utc_whatever_the_local_zone(monkeypatch):
    import time

    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        assert lg.normalize(log())["when"] == "2026-10-11T00:01:00+00:00"
    finally:
        monkeypatch.undo()
        time.tzset()


def test_filter_logs_by_each_field():
    rows = [
        log(1, model_group="qwen", model="qwen-1"),
        log(2, user="other", model_group="other", model="other-1", api_key="c" * 64),
        log(3, model_group="embed", model="embed-1", api_key="d" * 64),
        log(4, team_id="ops", model_group="qwen", model="qwen-2", api_key="e" * 64),
    ]
    assert [r["request_id"] for r in lg.filter_logs(rows, key="b" * 64)] == ["req-1"]
    assert [r["request_id"] for r in lg.filter_logs(rows, user="other")] == ["req-2"]
    assert [r["request_id"] for r in lg.filter_logs(rows, team="ops")] == ["req-4"]
    assert [r["request_id"] for r in lg.filter_logs(rows, model="qwen")] == ["req-1", "req-4"]
    assert [r["request_id"] for r in lg.filter_logs(rows, model="embed")] == ["req-3"]
    assert lg.filter_logs([log()], key="c" * 64) == []
    assert len(lg.filter_logs(rows)) == 4


def test_filter_logs_key_also_matches_metadata_hash():
    row = log(1, api_key=None)
    row["metadata"]["user_api_key_hash"] = "b" * 64
    assert lg.filter_logs([row], key="b" * 64) == [row]


@pytest.mark.parametrize(
    ("ref", "want"),
    [
        ("sk-secret", hashlib.sha256(b"sk-secret").hexdigest()),
        ("a" * 64, "a" * 64),
        ("svc", "b" * 64),
    ],
)
def test_token_of(ref, want):
    keys = [{"key_alias": "svc", "token": "b" * 64}, {"key_alias": "other", "token": "c" * 64}]
    assert lg.token_of(ref, keys) == want


def test_token_of_refuses_unknown_and_ambiguous_alias():
    keys = [{"key_alias": "svc", "token": "b" * 64}, {"key_alias": "svc", "token": "c" * 64}]
    with pytest.raises(ValueError, match="no key with alias 'nope'"):
        lg.token_of("nope", [])
    with pytest.raises(ValueError, match="matches 2 keys"):
        lg.token_of("svc", keys)


def test_key_alias_map_names_master_key():
    keys = [{"key_alias": "svc", "token": "b" * 64}, {"key_alias": None, "token": "c" * 64, "key_name": "k"}]
    m = lg.key_alias_map(keys, "sk-master")
    assert m == {
        "b" * 64: "svc",
        "c" * 64: "k",
        hashlib.sha256(b"sk-master").hexdigest(): "(master key)",
        "litellm_proxy_master_key": "(master key)",
    }


def test_summary_totals_percentiles_and_per_model_breakdown():
    rows = [
        log(1, spend=0.5, model_group="qwen", model="qwen-1", prompt_tokens=10, completion_tokens=20),
        log(2, spend=0.5, model_group="qwen", model="qwen-1", prompt_tokens=30, completion_tokens=40),
        log(
            3,
            spend=0.2,
            model_group="embed",
            model="embed-1",
            startTime="2026-10-11T02:00:00",
            endTime="2026-10-11T02:00:10",
        ),
        log(4, spend=0.0, cache_hit=True, endTime=None, model_group="qwen", model="qwen-1"),
    ]
    s = lg.summary(rows)
    assert (
        s["requests"] == 4
        and s["spend"] == 1.2
        and s["prompt_tokens"] == 240
        and s["completion_tokens"] == 160
    )
    assert s["cache_hits"] == 1
    assert s["latency_ms"]["p50"] == 2000.0 and s["latency_ms"]["max"] == 10000.0
    assert [m["model"] for m in s["models"]] == ["qwen", "embed"]
    q = s["models"][0]
    assert q["requests"] == 3 and q["spend"] == 1.0 and q["latency_ms"] == {"p50": 2000.0, "p95": 2000.0}


def test_summary_on_no_logs_is_all_zeros():
    s = lg.summary([])
    assert s["requests"] == 0 and s["spend"] == 0 and s["cache_hits"] == 0
    assert s["latency_ms"] == {"p50": None, "p95": None, "max": None} and s["models"] == []


# ── tags ──────────────────────────────────────────────────────────────────

from cli_anything.litellm.core import tags as tg


def test_parse_tags_splits_strips_and_dedupes():
    assert tg.parse_tags("feat-x, team-a ,,feat-x") == ["feat-x", "team-a"]


def test_parse_tags_accepts_a_list_and_refuses_empty():
    assert tg.parse_tags(["feat-x"]) == ["feat-x"]
    assert tg.parse_tags(None) == []
    with pytest.raises(ValueError, match="no usable tag names"):
        tg.parse_tags(" , ,")
    with pytest.raises(ValueError, match="no usable tag names"):
        tg.parse_tags([])


def test_as_metadata_merges_and_requires_tags():
    assert tg.as_metadata(None, ["feat-x"]) == {"tags": ["feat-x"]}
    assert tg.as_metadata({"team": "eng"}, ["feat-x"]) == {"team": "eng", "tags": ["feat-x"]}
    with pytest.raises(ValueError, match="no tags to set"):
        tg.as_metadata({}, [])


def test_key_tags_reads_metadata_and_flat_shapes():
    assert tg.key_tags({"metadata": {"tags": ["b", "a"]}}) == ["a", "b"]
    assert tg.key_tags({"tags": ["feat-x"]}) == ["feat-x"]  # older proxies flat-map it
    assert tg.key_tags({}) == []
    assert tg.key_tags({"metadata": "legacy-string"}) == []


def test_log_row_tags_tolerates_the_json_text_column():
    assert tg.log_row_tags({"request_tags": '["feat-x","team-a"]'}) == ["feat-x", "team-a"]
    assert tg.log_row_tags({"request_tags": ["feat-x"]}) == ["feat-x"]
    assert tg.log_row_tags({"request_tags": "feat-x, team-a"}) == ["feat-x", "team-a"]
    assert tg.log_row_tags({"request_tags": "not-json"}) == ["not-json"]  # garbage tolerated, comma-split


def test_log_row_tags_metadata_fallback_and_absence():
    assert tg.log_row_tags({"metadata": {"tags": ["feat-x"]}}) == ["feat-x"]
    assert tg.log_row_tags({"tags": ["feat-x"]}) == ["feat-x"]
    assert tg.log_row_tags({"request_tags": "null"}) == []
    assert tg.log_row_tags({}) == []


def test_filter_by_tags_matches_rows_carrying_the_tag():
    rows = [{"request_tags": '["feat-x"]'}, {"request_tags": '["team-a"]'}, {}]
    assert [r for r in tg.filter_by_tags(rows, "feat-x")] == [rows[0]]


def test_spend_by_tag_counts_multiples_and_untagged_once():
    rows = [
        {"request_tags": '["feat-x","team-a"]', "spend": 1.0, "prompt_tokens": 10, "completion_tokens": 5},
        {"request_tags": '["feat-x"]', "spend": 0.5, "prompt_tokens": 2, "completion_tokens": 1},
        {"api_key": "hash", "spend": 0.25, "prompt_tokens": 1, "completion_tokens": 1},  # no tags
    ]
    rows = tg.spend_by_tag(rows)
    by_tag = {r["tag"]: r for r in rows}
    assert by_tag["feat-x"] == {
        "tag": "feat-x",
        "requests": 2,
        "spend": 1.5,
        "prompt_tokens": 12,
        "completion_tokens": 6,
    }
    assert by_tag["team-a"]["requests"] == 1
    assert by_tag[tg.UNTAGGED]["requests"] == 1
    assert [r["tag"] for r in rows] == ["feat-x", "team-a", tg.UNTAGGED]  # sorted by spend


# ── usage (server-side spend reports) ─────────────────────────────────────

from datetime import date, timedelta

from cli_anything.litellm.core import usage as usg


def test_window_defaults_to_the_spend_window():
    e = date.today() + timedelta(days=1)
    assert usg.window(7) == {"start_date": (e - timedelta(days=8)).isoformat(), "end_date": e.isoformat()}


def test_window_explicit_range_is_used_as_given():
    assert usg.window(start="2026-01-01", end="2026-01-31") == {
        "start_date": "2026-01-01",
        "end_date": "2026-01-31",
    }


def test_window_rejects_one_sided_and_inverted_ranges():
    with pytest.raises(ValueError, match="go together"):
        usg.window(start="2026-01-01")
    with pytest.raises(ValueError, match="after"):
        usg.window(start="2026-02-01", end="2026-01-31")


def test_window_rejects_non_dates():
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        usg.window(start="next tuesday", end="2026-01-31")


def test_params_maps_entity_dimensions_and_day_has_no_group_by():
    assert usg.params({"start_date": "s", "end_date": "e"}, "team")["group_by"] == "team"
    assert usg.params({"start_date": "s", "end_date": "e"}, "customer")["group_by"] == "customer"
    assert "group_by" not in usg.params({"start_date": "s", "end_date": "e"}, "day")


def test_as_rows_tolerates_the_envelopes():
    assert usg.as_rows([{"date": "d"}]) == [{"date": "d"}]
    assert usg.as_rows({"data": ["x"]}) == ["x"]
    assert usg.as_rows({"daily": ["x"]}) == ["x"]
    assert usg.as_rows({}) == [] and usg.as_rows(None) == []


def test_normalize_names_key_hashes_like_spend_by_key():
    out = usg.normalize(
        [
            {"date": "2026-10-02T12:00:00", "api_key": "a" * 64, "spend": 1.51235, "prompt_tokens": "100"},
            {"date": "2026-10-01", "api_key": "88a8-not-a-hash"},
        ],
        "api_key",
        {"a" * 64: "svc"},
    )
    assert out[0] == {
        "date": "2026-10-02",
        "api_key": "svc",
        "spend": 1.5124,
        "prompt_tokens": 100,
        "completion_tokens": 0,
    }
    assert out[1]["api_key"] == "88a8-not-a-hash"  # not a hash: shown as-is (proxy marker or name)
    # sorted newest day first; equals stay in log order


def test_normalize_unknown_hash_is_named_without_leaking_it():
    only = usg.normalize([{"date": "2026-10-01", "api_key": "f" * 64}], "api_key")[0]
    assert only["api_key"] == "(unknown ffffffffff...)"


def test_normalize_api_key_row_alias_recorded_at_request_time_wins():
    only = usg.normalize([{"date": "d", "api_key": "a" * 64, "api_key_alias": "svc (gone)"}], "api_key")[0]
    assert only["api_key"] == "svc (gone)"


def test_normalize_team_rows_and_the_unattributed_fallback():
    assert usg.normalize([{"date": "d", "team_name": "eng"}], "team")[0]["team"] == "eng"
    assert usg.normalize([{"date": "d"}], "team")[0]["team"] == "(unattributed)"
    assert usg.normalize([{"date": "d", "model": "gpt"}], "model")[0]["model"] == "gpt"


def test_normalize_day_sums_entity_rows_into_one_row_per_day():
    report = {
        "data": [
            {
                "date": "2026-10-01",
                "team_id": "team-eng",
                "spend": 1.0,
                "prompt_tokens": 10,
                "completion_tokens": 4,
            },
            {"date": "2026-10-01", "team_id": "team-q", "spend": 0.5},
            {"date": "2026-10-02", "team_id": "team-eng", "spend": 2.0, "completion_tokens": 7},
        ]
    }
    assert usg.normalize(usg.as_rows(report), "day") == [
        {"date": "2026-10-01", "spend": 1.5, "prompt_tokens": 10, "completion_tokens": 4},
        {"date": "2026-10-02", "spend": 2.0, "prompt_tokens": 0, "completion_tokens": 7},
    ]


def test_totals_roll_up_the_window():
    rows = [
        {"date": "2026-10-01", "spend": 1.0, "prompt_tokens": 10, "completion_tokens": 4},
        {"date": "2026-10-02", "spend": "0.5"},
    ]
    assert usg.totals(rows) == {
        "rows": 2,
        "days": 2,
        "spend": 1.5,
        "prompt_tokens": 10,
        "completion_tokens": 4,
    }
    assert usg.totals([]) == {"rows": 0, "days": 0, "spend": 0.0, "prompt_tokens": 0, "completion_tokens": 0}


def test_activity_path_per_kind_and_per_model_group():
    assert usg.activity_path("user") == "/global/activity/daily_active_users_and_spend"
    assert usg.activity_path("model") == "/global/activity/model"
    assert usg.activity_path("exception", "qwen") == "/global/activity/exceptions/qwen"
    assert usg.activity_path("latency", "gpt-4o") == "/global/activity/latency/gpt-4o"


def test_activity_path_slashes_in_group_names_are_escaped():
    # a group name like hosted_vllm/qwen must survive as one path segment
    assert usg.activity_path("latency", "hosted_vllm/qwen") == "/global/activity/latency/hosted_vllm%2Fqwen"


def test_activity_path_requires_the_model_group_for_exception_and_latency():
    with pytest.raises(ValueError, match="needs --model"):
        usg.activity_path("exception")
    with pytest.raises(ValueError, match="needs --model"):
        usg.activity_path("latency")
    usg.activity_path("user")  # the proxy-wide kinds never need one


def test_activity_rows_tolerate_the_envelopes():
    assert usg.activity_rows([{"date": "d"}]) == [{"date": "d"}]
    assert usg.activity_rows({"data": [{"date": "d"}], "metadata": {"total": 1}}) == [{"date": "d"}]
    assert usg.activity_rows({"daily": ["x"]}) == ["x"]
    assert usg.activity_rows({}) == [] and usg.activity_rows(None) == []


def test_activity_metadata_is_only_a_dict_envelope():
    assert usg.activity_metadata({"metadata": {"n": 1}}) == {"n": 1}
    assert usg.activity_metadata({"data": []}) is None
    assert usg.activity_metadata("junk") is None


def test_normalize_activity_user_names_and_scalar_value_fallback():
    rows = usg.normalize_activity(
        [
            {"date": "2026-11-02T12:00:00", "num_daily_active_users": "5", "total_spend": 12.5},
            {"date": "2026-11-01", "value": 3},  # older shape: the scalar value carries the count
            {"date": "2026-11-01", "active_users": 2, "spend": "1.5"},
            "junk-row",
        ],
        "user",
    )
    assert rows == [
        {"date": "2026-11-02", "active_users": 5, "spend": 12.5},
        {"date": "2026-11-01", "active_users": 3, "spend": 0.0},
        {"date": "2026-11-01", "active_users": 2, "spend": 1.5},
    ]


def test_normalize_activity_model_value_dict_splits_one_row_per_model():
    rows = usg.normalize_activity(
        [{"date": "2026-11-01", "value": {"gpt-4o": 3, "qwen": "4", None: 1}}, "junk"],
        "model",
    )
    assert rows == [
        {"date": "2026-11-01", "model": "gpt-4o", "requests": 3},
        {"date": "2026-11-01", "model": "qwen", "requests": 4},
        {"date": "2026-11-01", "model": "(all)", "requests": 1},  # None key: a day total, not a model
    ]


def test_normalize_activity_scalar_model_value_is_the_day_total():
    assert usg.normalize_activity([{"date": "d", "value": 7}], "model") == [
        {"date": "d", "model": "(all)", "requests": 7}
    ]
    assert usg.normalize_activity([{"date": "d"}], "model") == []  # nothing to count: no row, no fake zero


def test_normalize_activity_exception_dict_and_scalar():
    rows = usg.normalize_activity(
        [{"date": "d", "value": {"timeout": 3, "APIConnectionError": "1"}}, {"date": "d2"}],
        "exception",
    )
    assert rows == [
        {"date": "d2", "exception": "(all)", "count": 0},
        {"date": "d", "exception": "timeout", "count": 3},
        {"date": "d", "exception": "APIConnectionError", "count": 1},
    ]
    scalar = usg.normalize_activity([{"date": "d", "value": 4}], "exception")
    assert scalar == [{"date": "d", "exception": "(all)", "count": 4}]


def test_normalize_activity_latency_flattens_metrics_onto_the_day_row():
    rows = usg.normalize_activity(
        [
            {
                "date": "2026-11-02",
                "value": {"latency_ms_p50": 1.0, "latency_ms_p95": "2.0", "latency_ms_p99": 3},
            }
        ],
        "latency",
    )
    assert rows == [
        {"date": "2026-11-02", "latency_ms_p50": 1.0, "latency_ms_p95": 2.0, "latency_ms_p99": 3.0}
    ]


def test_normalize_activity_scalar_latency_and_newest_day_first():
    rows = usg.normalize_activity([{"date": "d2", "value": 5}, {"date": "d3"}], "latency")
    assert rows[0]["date"] == "d3" and rows[0]["latency_ms_p50"] == 0.0
    assert rows[1] == {"date": "d2", "latency_ms_p50": 5.0, "latency_ms_p95": 0.0, "latency_ms_p99": 0.0}


def test_prediction_normalizes_the_shapes_of_the_fields_it_knows():
    pred = usg.prediction(
        {
            "spend": 7,
            "predicted_spend": "12.54321",
            "predicted_start_date": "2026-11-18T00:00:00",
            "predicted_end_date": "2026-11-25",
        }
    )
    assert pred == {
        "spend": 7.0,
        "predicted_spend": 12.5432,
        "predicted_start_date": "2026-11-18",
        "predicted_end_date": "2026-11-25",
    }


def test_prediction_carries_both_spellings_and_nothing_else():
    assert usg.prediction({"estimated_spend": 4, "spend": 1})["estimated_spend"] == 4.0
    assert usg.prediction({}) == {}  # absent fields stay absent


def test_prediction_keeps_bare_window_dates_so_human_heads_have_something():
    pred = usg.prediction({"start_date": "2026-11-11T00:00", "end_date": "2026-11-18T00:00"})
    assert pred == {"start_date": "2026-11-11", "end_date": "2026-11-18"}
    assert usg.prediction("junk") == {
        "spend": None,
        "predicted_spend": None,
        "predicted_start_date": None,
        "predicted_end_date": None,
    }


# ── tag management (/tag/*) ───────────────────────────────────────────────

from cli_anything.litellm.core import tags as tg


def tag_row(tag="feat-checkout", description="feature work", models=None, keys=None, budget_id=None):
    return {
        "tag": tag,
        "description": description,
        "models": models or [],
        "keys": keys or [],
        "budget_id": budget_id,
    }


def test_tag_as_rows_tolerates_every_envelope_and_string_items():
    rows = [{"tag": "feat", "description": "d", "keys": ["svc"]}, "config-declared-tag"]
    assert tg.as_rows(rows) == [
        {"tag": "feat", "description": "d", "keys": ["svc"]},
        {"tag": "config-declared-tag"},
    ]
    assert tg.as_rows({"tags": rows}) == tg.as_rows(rows)
    assert tg.as_rows({"data": rows}) == tg.as_rows(rows)
    assert tg.as_rows({"unrelated": 1}) == []
    assert tg.as_rows(None) == []
    assert tg.as_rows({"tags": [42]}) == [{"tag": "42"}]


def test_tag_normalize_names_the_row_and_pulls_the_budget():
    assert tg.normalize(tag_row(budget_id="eng-2026"))["tag"] == "feat-checkout"
    nested = {"tag_id": "feat", "litellm_budget_table": {"budget_id": "b1"}, "models": None}
    got = tg.normalize(nested)
    assert got == {"tag": "feat", "description": None, "models": None, "keys": None, "budget_id": "b1"}
    assert tg.normalize({"name": "cfg-tag"})["tag"] == "cfg-tag"


def test_tag_resolve_by_exact_name_and_unknown_is_none():
    rows = [tag_row(), tag_row("other")]
    assert tg.resolve_tag(rows, "feat-checkout")["row"] == rows[0]
    assert tg.resolve_tag(rows, "ghost") is None
    assert tg.resolve_tag(rows, "") is None


def test_tag_update_body_merges_over_the_current_row():
    body = tg.update_body(tag_row(models=["qwen"], keys=["svc"]), "feat-checkout", budget_id="b1")
    assert body == {
        "tag": "feat-checkout",
        "description": "feature work",
        "models": ["qwen"],
        "keys": ["svc"],
        "budget_id": "b1",
    }


def test_tag_update_body_new_tag_carries_only_the_flags():
    body = tg.update_body(None, "new-tag", description="d")
    assert body == {"tag": "new-tag", "description": "d"}


def test_tag_update_body_refuses_noop_and_empty_tag():
    with pytest.raises(ValueError, match="nothing to update"):
        tg.update_body(tag_row(), "feat-checkout")
    with pytest.raises(ValueError, match="TAG"):
        tg.update_body(None, "  ")


def test_tag_delete_body_is_plural_and_requires_a_tag():
    assert tg.delete_body(["feat", "feat2"]) == {"tags": ["feat", "feat2"]}
    with pytest.raises(ValueError, match="TAG"):
        tg.delete_body([" ", ""])


# ── callbacks (logging/observability) — core/callbacks.py ────────────────


import os
from unittest import mock

from cli_anything.litellm.core import callbacks as cb

from callback_fixtures import (
    LANGFUSE_PUBLIC,
    LANGFUSE_SECRET,
    LAGO_KEY,
    SLACK_WEBHOOK,
    by_type_response,
    by_type_scalar_response,
)


def cfg_rows():
    return [
        {
            "name": "langfuse",
            "type": "success",
            "variables": {
                "LANGFUSE_PUBLIC_KEY": "pk",
                "LANGFUSE_SECRET_KEY": "sk",
                "LANGFUSE_HOST": "https://cloud.langfuse.com",
            },
        },
        {"name": "lago", "type": "success_and_failure", "variables": {"LAGO_API_KEY": "lk"}},
        {"name": "otel", "type": "success", "variables": {}, "read_only": True},
    ]


def test_callback_by_type_tolerates_scalar_and_missing_and_none():
    assert cb.as_by_type(by_type_response()) == {
        "success": ["langfuse", "otel"],
        "failure": [],
        "success_and_failure": [],
    }
    assert cb.as_by_type(by_type_scalar_response()) == {
        "success": ["langfuse"],
        "failure": [],
        "success_and_failure": [],
    }
    assert cb.as_by_type(None) == {"success": [], "failure": [], "success_and_failure": []}


def test_callback_alias_folds_to_the_canonical_name():
    assert cb.canonical_name("opentelemetry") == "otel"
    assert cb.canonical_name("s3_v2") == "s3" and cb.canonical_name("aws_sqs") == "sqs"
    assert cb.canonical_name("langfuse") == "langfuse"
    # a proxy storing the alias and one storing the canonical name are the same callback
    rows = [
        {"name": "opentelemetry", "type": "success", "variables": {}},
        {"name": "lago", "type": "success", "variables": {}},
    ]
    assert cb.resolve(rows, "otel")["row"] is rows[0]


def test_callback_as_rows_tolerates_envelopes_and_drops_junk():
    assert cb.as_rows({"callbacks": cfg_rows()}) == cfg_rows()
    assert cb.as_rows(cfg_rows()) == cfg_rows()
    assert cb.as_rows({"data": cfg_rows()}) == cfg_rows()
    assert cb.as_rows(None) == []
    assert cb.as_rows("junk") == []
    assert cb.as_rows({"callbacks": ["langfuse", {"name": "keep"}]}) == [{"name": "keep"}]


def test_callback_normalize_defaults_type_and_redacts_variables():
    got = cb.normalize(
        {"name": "langfuse", "variables": {"LANGFUSE_SECRET_KEY": "sk-lf", "LANGFUSE_HOST": "https://x"}}
    )
    assert got == {
        "name": "langfuse",
        "type": "success",
        "read_only": False,
        "variables": {"LANGFUSE_SECRET_KEY": "****", "LANGFUSE_HOST": "https://x"},
    }
    # a masked-once value (the proxy's or ours) passes through, None stays None
    got = cb.normalize(
        {
            "name": "lago",
            "type": "success_and_failure",
            "variables": {"LAGO_API_KEY": "REDACTED", "SMTP_HOST": None},
        }
    )
    assert got["variables"] == {"LAGO_API_KEY": "REDACTED", "SMTP_HOST": None}
    assert cb.redact_variables("junk") == {}


def test_callback_resolve_is_exact_case_insensitive_and_none():
    rows = cfg_rows()
    assert cb.resolve(rows, "LANGFUSE")["by"] == "name"
    assert cb.resolve(rows, "ghost") is None and cb.resolve(rows, "") is None


def test_callback_parse_envs_resolves_os_environ_and_refuses_literals():
    with mock.patch.dict(os.environ, {"LF_SECRET": "sekret", "SITE": "us5.datadoghq.com"}):
        envs = cb.parse_envs(
            ["LANGFUSE_SECRET_KEY=os.environ/LF_SECRET", "DD_SITE=os.environ/SITE", "LANGFUSE_HOST=https://x"]
        )
    assert envs == {
        "LANGFUSE_SECRET_KEY": "sekret",
        "DD_SITE": "us5.datadoghq.com",
        "LANGFUSE_HOST": "https://x",
    }
    with pytest.raises(ValueError, match="os.environ/NAME"):
        cb.parse_envs(["LANGFUSE_SECRET_KEY=sk-literal"])
    with mock.patch.dict(os.environ, {}, clear=True):
        with pytest.raises(ValueError, match="unset or empty"):
            cb.parse_envs(["LANGFUSE_SECRET_KEY=os.environ/LF_SECRET"])
    with pytest.raises(ValueError, match="KEY=VALUE"):
        cb.parse_envs(["novalue", ""])


def test_callback_add_body_sends_only_the_new_name_and_refuses_duplicates():
    body = cb.add_body("datadog", cfg_rows())
    assert body == {"litellm_settings": {"success_callback": ["datadog"]}}
    with mock.patch.dict(os.environ, {"DD_API_KEY": "dk"}):
        envs = cb.parse_envs(["DD_API_KEY=os.environ/DD_API_KEY"])
    body = cb.add_body("datadog", cfg_rows(), envs)
    assert body["environment_variables"] == {"DD_API_KEY": "dk"}
    # already configured (any type), a runtime row, or no name at all
    with pytest.raises(ValueError, match="already configured"):
        cb.add_body("langfuse", cfg_rows())
    with pytest.raises(ValueError, match="runtime callback"):
        cb.add_body("otel", cfg_rows())
    with pytest.raises(ValueError, match="name the callback"):
        cb.add_body("  ", cfg_rows())


def test_callback_masked_body_hides_env_and_plain_names_only():
    with mock.patch.dict(os.environ, {"DD_API_KEY": "dk"}):
        body = cb.add_body(
            "datadog", cfg_rows(), cb.parse_envs(["DD_API_KEY=os.environ/DD_API_KEY", "DD_SITE=us5"])
        )
    shown = cb.masked_body(body, {"DD_API_KEY": "dk"})
    assert shown["environment_variables"] == {"DD_API_KEY": "****", "DD_SITE": "us5"}
    assert cb.masked_body({"litellm_settings": {"success_callback": ["x"]}}, None) == {
        "litellm_settings": {"success_callback": ["x"]}
    }


def test_callback_delete_body_lowercases_and_refuses_unreachables():
    assert cb.delete_body(cfg_rows(), "LANGFUSE") == {"callback_name": "langfuse"}
    with pytest.raises(ValueError, match="no stored callback"):
        cb.delete_body(cfg_rows(), "galileo")
    with pytest.raises(ValueError, match="runtime callback"):
        cb.delete_body(cfg_rows(), "otel")
    with pytest.raises(ValueError, match="/config/callback/delete only removes"):
        cb.delete_body(cfg_rows(), "lago")


def test_callback_available_and_alerts_read_the_stored_view():
    import callback_fixtures as fx

    res = fx.callbacks_config_response()
    assert cb.available(res)["datadog"] == ["DD_API_KEY", "DD_SITE"]
    assert cb.available("junk") == {}
    alerts = cb.alerts(res)
    assert alerts[0]["name"] == "slack" and alerts[0]["active_alerts"] == ["catch_all", "budget_alerts"]
    assert alerts[0]["variables"]["SLACK_WEBHOOK_URL"] == "****"
    assert alerts[1]["variables"]["SMTP_HOST"] == "smtp.example"
    assert cb.alerts(None) == []


def test_callback_every_fixture_secret_is_masked_in_normalized_rows():
    import callback_fixtures as fx

    for masked in (False, True):
        rows = [
            cb.normalize(r) for r in cb.as_rows(fx.callbacks_config_response(masked=masked).get("callbacks"))
        ]
        flat = json.dumps(rows)
        for secret in (LANGFUSE_SECRET, LAGO_KEY, SLACK_WEBHOOK, "sk-lf", "lago-api-key"):
            assert secret not in flat
        # a public key is masked the same way under both roles (mask-more, never leak)
        assert any(
            r["variables"].get("LANGFUSE_PUBLIC_KEY") == "****" for r in rows if r["name"] == "langfuse"
        )
        assert LANGFUSE_PUBLIC not in flat


# ── logs get (one request, whole trace) ───────────────────────────────────


def trace_row(i=1, **kw):
    row = log(
        i,
        status="success",
        request=json.dumps(
            {
                "model": "bedrock/qwen-2.5",
                "headers": {"Authorization": "Bearer sk-abcdefghij123456", "x-api-key": "veryreal1234"},
                "messages": [{"role": "user", "content": "count to three"}],
            }
        ),
        response=json.dumps(
            {
                "choices": [{"message": {"role": "assistant", "content": "one two three"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 50},
            }
        ),
    )
    row.update(kw)
    return row


def test_detail_path_quotes_the_id_and_refuses_an_empty_one():
    assert lg.detail_path("req-1") == "/spend/log/req-1"
    assert lg.detail_path("chatcmpl/a b") == "/spend/log/chatcmpl%2Fa%20b"
    with pytest.raises(ValueError, match="no request_id"):
        lg.detail_path(" ")


def test_detail_unwraps_envelopes_and_empty_answers():
    row = {"request_id": "req-1"}
    assert lg.unwrap(row) == row
    assert lg.unwrap({"result": row}) == row
    assert lg.unwrap({"data": [row]}) == row
    assert lg.unwrap([row]) == row
    assert lg.unwrap([]) is None
    assert lg.unwrap(None) is None
    assert lg.unwrap("junk") is None
    assert lg.unwrap({"junk": True}) == {"junk": True}


def test_detail_keeps_normalize_and_adds_end_status():
    d = lg.detail(trace_row(), {"b" * 64: "svc"})
    assert d["request_id"] == "req-1" and d["caller"] == "svc" and d["model"] == "qwen"
    assert d["when"] == "2026-10-11T00:01:00+00:00" and d["end_time"] == "2026-10-11T00:01:02+00:00"
    assert d["latency_ms"] == 2000.0 and d["status"] == "success"
    d = lg.detail(trace_row(status=None, status_x=None))
    assert d["status"] is None
    d = lg.detail(trace_row(endTime=None))
    assert d["end_time"] is None and d["latency_ms"] is None


def test_detail_parses_json_string_payloads_and_masks_secret_headers():
    d = lg.detail(trace_row(), {})
    assert d["request"]["model"] == "bedrock/qwen-2.5"  # read, not raw text
    assert d["request"]["headers"]["Authorization"] == "****"  # masked, not parsed apart
    assert d["request"]["headers"]["x-api-key"] == "****"
    assert d["request"]["messages"][0]["content"] == "count to three"  # plain fields pass
    assert d["response"]["choices"][0]["message"]["content"] == "one two three"
    assert "sk-abcdefghij" not in json.dumps(d) and "veryreal" not in json.dumps(d)


def test_detail_masks_a_token_inside_plain_text_and_keeps_environ_refs():
    row = trace_row(
        request=json.dumps({"prompt": "use key sk-abcdefghij123456 to sign", "ref": "os.environ/QWEN_KEY"}),
        response=json.dumps(
            ["a"],
        ),
    )
    d = lg.detail(row, {})
    assert lg.PAYLOAD_MASK in d["request"]["prompt"]
    assert "sk-abcdefghij" not in json.dumps(d)
    assert d["request"]["ref"] == "os.environ/QWEN_KEY"  # names a variable, not a secret


def test_detail_keeps_unparsable_payload_as_scrubbed_text():
    d = lg.detail(trace_row(request="truncated json { sk-abcdefghij123456"), {})
    assert d["request"] == f"truncated json {{ {lg.PAYLOAD_MASK}"


def test_detail_non_dict_json_payload_passes_redacted():
    d = lg.detail(trace_row(request=json.dumps([1, 2]), response="null"), {})
    assert d["request"] == [1, 2]
    assert d["response"] is None  # json "null" parses to None like a blank column


def test_detail_absent_payload_columns_are_none():
    d = lg.detail(log(), {})
    assert d["request"] is None and d["response"] is None and d["status"] is None


def test_redact_does_not_treat_bare_key_names_as_secret():
    tree = {
        "model_group": "qwen",
        "key_alias": "svc",
        "session_token_id": "opaque",
        "nested": {"token_count": 5},
    }
    got = lg.redact(tree)
    assert got["key_alias"] == "svc" and got["model_group"] == "qwen"
    assert got["session_token_id"] == lg.PAYLOAD_MASK  # a credential-named value, at any depth
    assert got["nested"]["token_count"] == 5  # a count named token is not a secret: still passes


# ── audit log ─────────────────────────────────────────────────────────────

from cli_anything.litellm.core import audit as a
from cli_anything.litellm.core import logs as lg


def audit_row(**kw):
    row = {
        "id": "log-1",
        "created_at": "2026-12-07T10:00:00",
        "updated_at": "2026-12-07T10:00:05",
        "action": "UPDATE",
        "table": "LiteLLM_VerificationTokenTable",
        "object_id": "tok-1",
        "changed_by": "admin@corp.io",
        "changed_by_api_key": "sk-mastermastermaster",
        "request_metadata": json.dumps({"user_id": "u1", "secret_value": "veryreal"}),
        "object_diff": json.dumps(
            {
                "before": {"key_alias": "svc", "max_budget": 5, "secret_key": "sk-abcdefghij1234"},
                "after": {"key_alias": "svc", "max_budget": 11, "secret_key": None},
            }
        ),
    }
    row.update(kw)
    return row


def test_fetch_builds_path_and_params():
    seen = {}

    def fake_get(conn, path, **kw):
        seen["path"], seen["params"] = path, kw["params"]
        return {"results": []}

    out = a.fetch({}, page=2, page_size=30, get=fake_get)
    assert out == {"results": []}
    assert seen["path"] == "/audit/logs" and seen["params"] == {"page": 2, "page_size": 30}


def test_fetch_filters_only_what_was_asked():
    seen = {}
    a.fetch(
        {},
        action="update",
        table="LiteLLM_TeamTable",
        object_id="t-1",
        days=30,
        get=lambda c, p, **k: seen.update(params=k["params"]) or {},
    )
    params = seen["params"]
    import re

    # the window is the proxy's clock back 30 days — any date is right, a missing one is not
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", params.pop("start_date"))
    assert params == {
        "page": 1,
        "page_size": 25,
        "action": "update",
        "table_name": "LiteLLM_TeamTable",
        "object_id": "t-1",
    }


def test_fetch_caps_page_size_at_the_endpoint_bound():
    seen = {}
    a.fetch({}, page_size=999, get=lambda c, p, **k: seen.update(params=k["params"]) or {})
    assert seen["params"]["page_size"] == a.PAGE_SIZE_MAX


def test_fetch_no_window_when_days_absent():
    seen = {}
    a.fetch({}, get=lambda c, p, **k: seen.update(params=k["params"]) or {})
    assert "start_date" not in seen["params"]


def test_envelope_reads_the_results_list_and_meta():
    rows, meta = a.envelope(
        {"results": [audit_row()], "total": 9, "current_page": 2, "total_pages": 5, "page_size": 25}
    )
    assert len(rows) == 1 and meta == {"total": 9, "page": 2, "pages": 5, "page_size": 25}


def test_envelope_tolerates_bare_list_and_data_key():
    assert a.envelope([audit_row()]) == ([audit_row()], {})
    rows, meta = a.envelope({"data": [audit_row()]})
    assert len(rows) == 1 and meta["total"] == 1 and meta["page"] is None


def test_envelope_non_list_results_and_non_dict_body():
    empty_meta = {"total": 0, "page": None, "pages": None, "page_size": None}
    assert a.envelope({"results": "junk"}) == ([], empty_meta)
    assert a.envelope(None) == ([], {})  # a bare (meta-less) body is tolerated the same as a list


def test_normalize_maps_the_table_and_lowers_the_action():
    r = a.normalize(audit_row())
    assert r["when"] == "2026-12-07T10:00:05+00:00" and r["action"] == "update"
    assert r["table"] == "LiteLLM_VerificationTokenTable" and r["what"] == "key"
    assert r["object"] == "tok-1" and r["changed_by"] == "admin@corp.io" and r["has_diff"] is True


def test_normalize_table_name_alias_and_epoch_times():
    r = a.normalize(
        audit_row(
            table=None,
            table_name="LiteLLM_TeamTable",
            action="Create",
            updated_at=None,
            created_at=1765101600,
            object_diff="",
        )
    )
    assert r["what"] == "team" and r["action"] == "create" and r["has_diff"] is False
    assert r["when"] == "2025-12-07T10:00:00+00:00"  # 1765101600 epoch seconds


def test_normalize_unknown_table_keeps_its_own_name():
    r = a.normalize(audit_row(table="LiteLLM_SomethingElseTable"))
    assert r["what"] == "LiteLLM_SomethingElseTable"


def test_table_param_maps_friendly_names_and_keeps_prisma_names():
    assert a.table_param("key") == "LiteLLM_VerificationTokenTable"
    assert a.table_param("LiteLLM_VerificationTokenTable") == "LiteLLM_VerificationTokenTable"
    with pytest.raises(ValueError, match="unknown table 'widgets'"):
        a.table_param("widgets")


def test_diff_of_reads_before_after_and_redacts_secrets():
    d = a.diff_of(audit_row())
    assert d["before"]["max_budget"] == 5 and d["after"]["max_budget"] == 11
    assert d["before"]["secret_key"] == lg.PAYLOAD_MASK  # stored key material never prints
    assert d["notes"] == []


def test_diff_of_object_whole_shape_is_after_with_a_note():
    row = audit_row(object_diff=json.dumps({"key_alias": "svc", "max_budget": 5}))
    d = a.diff_of(row)
    assert d["before"] is None and d["after"] == {"key_alias": "svc", "max_budget": 5}
    assert d["notes"] and "before-value" in d["notes"][0]


def test_diff_of_json_string_columns_parse():
    row = audit_row(object_diff='{"before": {"a": 1}, "after": {"a": 2}}')
    assert a.diff_of(row)["after"] == {"a": 2}


def test_diff_of_unparsable_diff_stays_as_scrubbed_text():
    d = a.diff_of(audit_row(object_diff="truncated { sk-abcdefghij123456"))
    assert d["after"].startswith("truncated {") and "sk-abcdefghij" not in d["after"]


def test_diff_of_absent_diff_is_none_not_a_guess():
    assert a.diff_of(audit_row(object_diff=None))["after"] is None


def test_detail_carries_diff_and_redacted_metadata():
    d = a.detail(audit_row())
    assert d["diff"]["before"]["key_alias"] == "svc"
    assert d["request_metadata"]["user_id"] == "u1"
    assert d["request_metadata"]["secret_value"] == lg.PAYLOAD_MASK
    dumped = json.dumps(d)
    assert "sk-mastermaster" not in dumped and d.get("changed_by_api_key") is None  # never exported
    assert d["has_diff"] is True


def test_detail_metadata_unparsable_stays_scrubbed_text():
    d = a.detail(audit_row(request_metadata="{" + " sk-abcdefghij123456"))
    assert d["request_metadata"].startswith("{") and "sk-abcdefghij" not in d["request_metadata"]


# ── router strategy (router set) — core/router.py ─────────────────────────

from cli_anything.litellm.core import router as rt


def settings(cur=None, src=None):
    """A GET /router/settings body with just the routing_strategy field."""
    out = {"current_values": {}, "source": {}}
    if cur is not None:
        out["current_values"][rt.FIELD] = cur
    if src is not None:
        out["source"][rt.FIELD] = src
    return out


def test_strategies_catalogue_names_the_default_and_all_of_the_enum():
    assert rt.DEFAULT == "simple-shuffle"
    assert set(rt.STRATEGIES) == {
        "simple-shuffle",
        "least-busy",
        "usage-based-routing",
        "usage-based-routing-v2",
        "latency-based-routing",
        "cost-based-routing",
        "tag-based-routing",
    }
    assert all(isinstance(v, str) and v for v in rt.STRATEGIES.values())  # each with a what-it-does


def test_set_body_is_the_strategy_alone():
    assert rt.set_body("usage-based-routing-v2") == {"routing_strategy": "usage-based-routing-v2"}


def test_validate_strips_whitespace_and_passes_every_listed_name():
    assert rt.validate(" least-busy ") == "least-busy"
    for name in rt.STRATEGIES:
        assert rt.validate(name) == name


def test_validate_refuses_unknown_empty_and_none_with_the_catalogue():
    for bad in ("random", "", None, "  "):
        with pytest.raises(ValueError, match="known routing strategy|LiteLLM strategies") as e:
            rt.validate(bad)
        assert "usage-based-routing-v2" in str(e.value)  # every name shown
    with pytest.raises(ValueError, match='unknown routing strategy'):
        rt.set_body("random")


def test_config_owned_reads_only_the_fields_own_source_entry():
    assert rt.config_owned(settings(src="config")["source"]) is True
    assert rt.config_owned(settings(src="db")["source"]) is False
    assert rt.config_owned(settings(src="default")["source"]) is False
    assert rt.config_owned(settings()["source"]) is False
    assert rt.config_owned(None) is False


def test_current_reads_the_envelope_and_reports_none_when_absent():
    assert rt.current(settings(cur="simple-shuffle")) == "simple-shuffle"
    assert rt.current(settings()) is None
    assert rt.current(None) is None
