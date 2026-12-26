"""End-to-end and workflow tests: CLI commands over a mocked proxy."""

from __future__ import annotations

import json
import os
from unittest import mock

from cli_anything.litellm import litellm_cli as cli_mod

from test_harness import dep, live, run


# ── models add ────────────────────────────────────────────────────────────


def test_models_add_dry_run_prints_body_sends_nothing():
    post = mock.Mock()
    r = run(
        [
            "--dry-run",
            "models",
            "add",
            "--name",
            "qwen",
            "--model",
            "hosted_vllm/qwen",
            "--api-base",
            "http://n9:8000/v1",
            "--api-key",
            "os.environ/K",
        ],
        post=post,
    )
    body = json.loads(r.output)["body"]
    assert body["model_name"] == "qwen" and body["litellm_params"] == {
        "model": "hosted_vllm/qwen",
        "api_base": "http://n9:8000/v1",
        "api_key": "os.environ/K",
    }
    post.assert_not_called()


def test_models_add_posts_and_reports_id():
    post = mock.Mock(return_value={"data": {"model_info": {"id": "dep-x"}}})
    r = run(
        [
            "models",
            "add",
            "--name",
            "qwen",
            "--model",
            "openai/gpt-4o",
            "--mode",
            "chat",
            "--max-input-tokens",
            "131072",
        ],
        post=post,
    )
    body = {
        "model_name": "qwen",
        "litellm_params": {"model": "openai/gpt-4o"},
        "model_info": {"mode": "chat", "max_input_tokens": 131072},
    }
    post.assert_called_once()
    assert post.call_args.args[1] == "/model/new" and post.call_args.args[2] == body
    assert "added qwen (dep-x)" in r.output


def test_models_add_missing_model_fails_before_the_proxy():
    post = mock.Mock()
    r = run(["models", "add", "--name", "qwen"], post=post)
    assert r.exit_code != 0 and "--model" in r.output
    post.assert_not_called()


# ── models delete ─────────────────────────────────────────────────────────


def test_models_delete_by_id_dry_run_exact_body():
    get = lambda c, p, **k: {"data": [live(dep(1)), live(dep(2, db=True))]} if p == "/v1/model/info" else {}
    r = run(["--dry-run", "models", "delete", "node-2"], get=get)
    assert json.loads(r.output)["body"] == {"id": "node-2"}


def test_models_delete_by_id_refuses_without_yes_off_tty():
    get = lambda c, p, **k: {"data": [live(dep(1))]} if p == "/v1/model/info" else {}
    post = mock.Mock()
    r = run(["models", "delete", "node-1"], get=get, post=post)
    assert r.exit_code != 0 and "without --yes" in r.output
    post.assert_not_called()


def test_models_delete_by_group_name_counts_replicas():
    get = lambda c, p, **k: (
        {"data": [live(dep(1)), live(dep(2)), live(dep(3, name="embed", mode="embedding"))]}
        if p == "/v1/model/info"
        else {}
    )
    post = mock.Mock(return_value={"message": "Model deleted"})
    r = run(["models", "delete", "qwen", "--yes"], get=get, post=post)
    assert post.call_args.args[1:] == ("/model/delete", {"model_name": "qwen"})
    assert "all 2 replicas" in r.output and "Model deleted" in r.output


def test_models_delete_unknown_ref_is_an_error():
    get = lambda c, p, **k: {"data": [live(dep(1))]} if p == "/v1/model/info" else {}
    r = run(["models", "delete", "ghost", "--yes"], get=get)
    assert r.exit_code != 0 and "no live deployment matches 'ghost'" in r.output


# ── models update ─────────────────────────────────────────────────────────


def test_models_update_dry_run_sends_only_the_edits():
    get = lambda c, p, **k: {"data": [live(dep(1)), live(dep(2, db=True))]} if p == "/v1/model/info" else {}
    post = mock.Mock()
    r = run(
        [
            "--dry-run",
            "models",
            "update",
            "node-2",
            "--api-base",
            "http://n9:9000/v1",
            "--max-input-tokens",
            "262144",
        ],
        get=get,
        post=post,
    )
    out = json.loads(r.output)
    assert out["would"] == "POST /model/update"
    assert out["body"] == {
        "model_id": "node-2",
        "litellm_params": {"api_base": "http://n9:9000/v1"},
        "model_info": {"max_input_tokens": 262144},
    }
    post.assert_not_called()


def test_models_update_posts_and_summarizes_the_change():
    get = lambda c, p, **k: {"data": [live(dep(2, db=True))]} if p == "/v1/model/info" else {}
    post = mock.Mock(return_value={"message": "Deployment updated"})
    r = run(["models", "update", "node-2", "--api-base", "http://n9:9000/v1"], get=get, post=post)
    post.assert_called_once_with(
        mock.ANY, "/model/update", {"model_id": "node-2", "litellm_params": {"api_base": "http://n9:9000/v1"}}
    )
    assert r.exit_code == 0 and "updated node-2 (qwen): changed api_base" in r.output


def test_models_update_json_names_the_fields_it_changed():
    get = lambda c, p, **k: {"data": [live(dep(2, db=True, mode="chat"))]} if p == "/v1/model/info" else {}
    post = mock.Mock(return_value={"message": "ok"})
    r = run(
        ["--json", "models", "update", "node-2", "--model", "hosted_vllm/qwen3", "--mode", "embedding"],
        get=get,
        post=post,
    )
    out = json.loads(r.output)
    assert out == {"model_id": "node-2", "model_name": "qwen", "changed": ["mode", "model"]}


def test_models_update_refuses_a_group_name_with_the_ids():
    get = lambda c, p, **k: {"data": [live(dep(1)), live(dep(2, db=True))]} if p == "/v1/model/info" else {}
    post = mock.Mock()
    r = run(["models", "update", "qwen", "--api-base", "http://n9:9000/v1"], get=get, post=post)
    assert r.exit_code != 0 and "takes one deployment id" in r.output and "node-1, node-2" in r.output
    post.assert_not_called()


def test_models_update_refuses_config_owned_deployments():
    get = lambda c, p, **k: {"data": [live(dep(1))]} if p == "/v1/model/info" else {}
    post = mock.Mock()
    r = run(["models", "update", "node-1", "--api-base", "http://n9:9000/v1"], get=get, post=post)
    assert r.exit_code != 0 and "config.yaml" in r.output and "edits only DB deployments" in r.output
    post.assert_not_called()


def test_models_update_unknown_id_is_an_error_before_the_proxy():
    get = lambda c, p, **k: {"data": [live(dep(1))]} if p == "/v1/model/info" else {}
    post = mock.Mock()
    r = run(["models", "update", "ghost", "--api-base", "http://n9:9000/v1"], get=get, post=post)
    assert r.exit_code != 0 and "no live deployment has id 'ghost'" in r.output
    post.assert_not_called()


def test_models_update_with_no_effective_change_is_a_clear_error():
    get = lambda c, p, **k: {"data": [live(dep(2, db=True))]} if p == "/v1/model/info" else {}
    post = mock.Mock()
    r = run(["models", "update", "node-2", "--api-base", "http://n2:8000/v1"], get=get, post=post)
    assert r.exit_code != 0 and "nothing to update" in r.output
    post.assert_not_called()


def test_models_update_rejects_empty_value_before_the_proxy():
    get = lambda c, p, **k: {"data": [live(dep(2, db=True))]} if p == "/v1/model/info" else {}
    post = mock.Mock()
    r = run(["models", "update", "node-2", "--api-base", ""], get=get, post=post)
    assert r.exit_code != 0 and "empty" in r.output
    post.assert_not_called()


# ── workflows (new commands combined with existing ones) ──────────────────


def test_workflow_drift_gap_closed_by_models_add_then_visible_in_list():
    """A model group the proxy lacks (drift would flag `only_in_config`) is added
    with `models add` as a DB replica and then shows up in `models list` as SRC=db."""
    state = {"added": False}

    def get(c, p, **k):
        if p == "/v1/model/info":
            deps = [live(dep(1))]
            if state["added"]:
                deps.append(live(dep(9, name="embed", mode="embedding", db=True)))
            return {"data": deps}
        return {}

    def post(c, path, body=None, **k):
        assert path == "/model/new"
        assert body["model_name"] == "embed"
        state["added"] = True
        return {"data": {"model_info": {"id": "node-9"}}}

    r = run(
        [
            "models",
            "add",
            "--name",
            "embed",
            "--model",
            "hosted_vllm/embed",
            "--api-base",
            "http://n9:8000/v1",
            "--mode",
            "embedding",
            "--max-input-tokens",
            "8192",
        ],
        get=get,
        post=post,
    )
    assert "added embed (node-9)" in r.output

    r = run(["--json", "models", "list", "--deployments"], get=get)
    rows = json.loads(r.output)
    assert [row["id"] for row in rows] == ["node-1", "node-9"]
    assert [row["source"] for row in rows] == ["config", "db"]


def test_workflow_delete_db_only_deployment_found_by_resolve(capsys):
    """The drift story the other way: `drift` says `only_live / db_model: true`,
    `models delete node-9` removes exactly that replica, by id, after --yes."""
    deps = {"data": [live(dep(1)), live(dep(9, db=True))]}

    def get(c, p, **k):
        return deps if p == "/v1/model/info" else {}

    post = mock.Mock(return_value={"message": "Model deleted"})
    r = run(["--json", "models", "delete", "node-9", "--yes"], get=get, post=post)
    assert r.exit_code == 0
    post.assert_called_once_with(mock.ANY, "/model/delete", {"id": "node-9"})


def test_workflow_backup_replica_repointed_by_update_not_delete_add():
    """A drift-flagged DB replica points at a dead backend. The repair keeps the
    deployment's id and settings: `models update` touches only the edit, `models
    list` shows the new backend for the same id, and nothing was deleted."""
    deps = {"data": [live(dep(1)), live(dep(2, db=True))]}
    deleted = []

    def get(c, p, **k):
        return deps if p == "/v1/model/info" else {}

    def post(c, path, body=None, **k):
        if path == "/model/delete":
            deleted.append(body)
            return {"message": "Model deleted"}
        assert path == "/model/update"
        assert body == {"model_id": "node-2", "litellm_params": {"api_base": "http://n2b:8000/v1"}}
        deps["data"][1]["litellm_params"]["api_base"] = "http://n2b:8000/v1"
        return {"message": "Deployment updated"}

    r = run(["models", "update", "node-2", "--api-base", "http://n2b:8000/v1"], get=get, post=post)
    assert "updated node-2 (qwen): changed api_base" in r.output

    r = run(["--json", "models", "list", "--deployments"], get=get)
    row = next(x for x in json.loads(r.output) if x["id"] == "node-2")
    assert row["api_base"] == "http://n2b:8000/v1" and row["source"] == "db"
    assert deleted == []  # no delete+add happened: id, row and settings intact


# ── users ─────────────────────────────────────────────────────────────────


def users_page(users, total_pages=1):
    return lambda c, p, **k: (
        {"users": users, "total_pages": total_pages, "total_count": len(users)}
        if p == "/user/get_users"
        else {}
    )


def proxy_user(uid, role="internal_user", teams=("eng",), email=None):
    return {
        "user_id": uid,
        "user_email": email or f"{uid}@corp.io",
        "user_role": role,
        "teams": list(teams),
        "spend": 1.5,
    }


def test_users_create_dry_run_prints_body_sends_nothing():
    post = mock.Mock()
    r = run(
        [
            "--dry-run",
            "users",
            "create",
            "--user-id",
            "svc-bot",
            "--email",
            "svc@corp.io",
            "--teams",
            "eng,sre",
            "--max-budget",
            "5",
        ],
        post=post,
    )
    assert json.loads(r.output)["body"] == {
        "user_id": "svc-bot",
        "user_email": "svc@corp.io",
        "teams": ["eng", "sre"],
        "max_budget": 5.0,
        "auto_create_key": False,
    }
    assert "POST /user/new" in r.output
    post.assert_not_called()


def test_users_create_posts_no_key_and_reports_created():
    post = mock.Mock(return_value={"user_id": "svc-bot"})
    r = run(["users", "create", "--user-id", "svc-bot", "--role", "proxy_admin_viewer"], post=post)
    body = {"user_id": "svc-bot", "user_role": "proxy_admin_viewer", "auto_create_key": False}
    post.assert_called_once_with(mock.ANY, "/user/new", body)
    assert '"created"' in r.output and "svc-bot" in r.output


def test_users_create_rejects_unknown_role_before_the_proxy():
    post = mock.Mock()
    r = run(["users", "create", "--user-id", "x", "--role", "root"], post=post)
    assert r.exit_code != 0 and "LiteLLM roles" in r.output
    post.assert_not_called()


def test_users_create_without_identity_fails_before_the_proxy():
    post = mock.Mock()
    r = run(["users", "create"], post=post)
    assert r.exit_code != 0 and "--user-id" in r.output and "--email" in r.output
    post.assert_not_called()


def test_users_list_json_and_filters():
    users = [proxy_user("a", role="proxy_admin"), proxy_user("b"), proxy_user("c", teams=("sre",))]
    r = run(["--json", "users", "list"], get=users_page(users))
    rows = json.loads(r.output)
    assert [row["user_id"] for row in rows] == ["a", "b", "c"]
    assert rows[0]["role"] == "proxy_admin" and rows[0]["teams"] == ["eng"]
    r = run(["--json", "users", "list", "--role", "proxy_admin"], get=users_page(users))
    assert [row["user_id"] for row in json.loads(r.output)] == ["a"]
    r = run(["--json", "users", "list", "--team", "sre"], get=users_page(users))
    assert [row["user_id"] for row in json.loads(r.output)] == ["c"]
    r = run(["users", "list"], get=users_page(users))  # human: still the columns
    assert "USER_ID" in r.output and "ROLE" in r.output


def test_users_info_by_email_resolves_then_fetches_by_id():
    def get(c, p, **k):
        if p == "/user/get_users":
            return {"users": [proxy_user("svc-bot", email="svc@corp.io")], "total_pages": 1}
        if p == "/user/info":
            assert k["params"] == {"user_id": "svc-bot"}
            return {
                "user_info": {
                    "user_id": "svc-bot",
                    "user_email": "svc@corp.io",
                    "user_role": "internal_user",
                },
                "keys": [{"token": "abcd", "key_alias": "svc", "expires": "2027-01-01"}],
            }
        return {}

    r = run(["--json", "users", "info", "svc@corp.io"], get=get)
    out = json.loads(r.output)
    assert out["user"]["user_id"] == "svc-bot" and out["keys"][0]["alias"] == "svc"


def test_users_info_unknown_email_is_an_error():
    r = run(["users", "info", "ghost@corp.io"], get=users_page([proxy_user("a")]))
    assert r.exit_code != 0 and "no user matches" in r.output


def test_users_delete_unknown_ref_is_an_error():
    post = mock.Mock()
    r = run(["users", "delete", "ghost", "--yes"], get=users_page([proxy_user("a")]), post=post)
    assert r.exit_code != 0 and "no live user matches 'ghost'" in r.output and "`users list`" in r.output
    post.assert_not_called()


def test_users_delete_refuses_without_yes_off_tty():
    post = mock.Mock()
    r = run(["users", "delete", "svc-bot"], get=users_page([proxy_user("svc-bot")]), post=post)
    assert r.exit_code != 0 and "without --yes" in r.output
    post.assert_not_called()


def test_users_delete_dry_run_sends_user_id():
    r = run(
        ["--dry-run", "users", "delete", "svc@corp.io"],
        get=users_page([proxy_user("svc-bot", email="svc@corp.io")]),
    )
    assert json.loads(r.output)["body"] == {"user_id": "svc-bot"}


# ── workflows (new commands combined with existing ones) ──────────────────


def test_workflow_onboard_user_issue_key_then_delete_user():
    """The onboarding story end to end: create the identity, mint a named key
    for it, confirm both through the read commands, then remove the identity —
    and see that the key it owned is named in the output."""
    created = {"u": False, "k": False}
    keys = []

    def get(c, p, **k):
        if p == "/user/get_users":
            users = (
                [
                    proxy_user("svc-bot", email="svc@corp.io"),
                ]
                if created["u"]
                else []
            )
            return {"users": users, "total_pages": 1, "total_count": len(users)}
        if p == "/key/list":
            return {"keys": keys if created["k"] else [], "total_pages": 1}
        if p == "/user/info":
            assert k["params"] == {"user_id": "svc-bot"}
            return {
                "user_info": {
                    "user_id": "svc-bot",
                    "user_email": "svc@corp.io",
                    "user_role": "internal_user",
                    "teams": ["eng"],
                    "spend": 0,
                },
                "keys": list(keys),
            }
        return {}

    def post(c, path, body=None, **k):
        if path == "/user/new":
            assert body["auto_create_key"] is False
            created["u"] = True
            return {"user_id": "svc-bot"}
        if path == "/key/generate":
            assert body["user_id"] == "svc-bot" and body["key_alias"]
            keys.append(
                {
                    "token": "sk-new",
                    "key_alias": body["key_alias"],
                    "user_id": "svc-bot",
                    "expires": "2027-01-01",
                }
            )
            created["k"] = True
            return {"key": "sk-new"}
        assert path == "/user/delete"
        return {}

    r = run(
        ["users", "create", "--user-id", "svc-bot", "--email", "svc@corp.io", "--teams", "eng"],
        get=get,
        post=post,
    )
    assert '"created"' in r.output
    r = run(["keys", "generate", "--alias", "svc", "--user", "svc-bot"], get=get, post=post)
    assert "sk-new" in r.output
    r = run(["--json", "users", "list", "--team", "eng"], get=get)
    assert [row["user_id"] for row in json.loads(r.output)] == ["svc-bot"]
    r = run(["users", "delete", "svc-bot", "--yes"], get=get, post=post)
    assert "deleted user svc-bot" in r.output
    # the JSON form says the same thing, with the invalidated tokens named
    r = run(["--json", "users", "delete", "svc-bot", "--yes"], get=get, post=post)
    out = json.loads(r.output)
    assert out["deleted"] == {"user_id": "svc-bot"} and out["keys_removed"] == [
        {"alias": "svc", "token": "sk-new"}
    ]


# ── teams ─────────────────────────────────────────────────────────────────


def proxy_team(tid, alias=None, members=(), blocked=None):
    return {
        "team_id": tid,
        "team_alias": alias or tid,
        "members_with_roles": [{"user_id": m} for m in members],
        "spend": 0,
        "blocked": blocked,
    }


def test_teams_create_dry_run_prints_body_sends_nothing():
    post = mock.Mock()
    r = run(
        [
            "--dry-run",
            "teams",
            "create",
            "--alias",
            "eng",
            "--team-id",
            "team-eng",
            "--models",
            "qwen, embed",
            "--max-budget",
            "50",
            "--member",
            "u1",
            "--member",
            "new@corp.io",
            "--member-role",
            "admin",
        ],
        post=post,
    )
    assert json.loads(r.output)["body"] == {
        "team_alias": "eng",
        "team_id": "team-eng",
        "models": ["qwen", "embed"],
        "max_budget": 50.0,
        "members_with_roles": [
            {"user_id": "u1", "team_member_role": "admin"},
            {"user_email": "new@corp.io", "team_member_role": "admin"},
        ],
    }
    post.assert_not_called()


def test_teams_create_posts_and_reports_created():
    post = mock.Mock(return_value={"team_id": "team-eng", "team_alias": "eng"})
    r = run(["teams", "create", "--alias", "eng", "--tpm", "20000"], post=post)
    post.assert_called_once_with(mock.ANY, "/team/new", {"team_alias": "eng", "tpm_limit": 20000})
    assert '"created"' in r.output and "team-eng" in r.output


def test_teams_create_rejects_unknown_member_role_before_the_proxy():
    post = mock.Mock()
    r = run(["teams", "create", "--alias", "eng", "--member-role", "owner"], post=post)
    assert r.exit_code != 0 and "not one of 'admin', 'user'" in r.output
    post.assert_not_called()


def test_teams_update_resolves_alias_to_id_and_replaces_models():
    post = mock.Mock(return_value={})
    get = lambda c, p, **k: [proxy_team("t-1", "eng")] if p == "/team/list" else {}
    r = run(["teams", "update", "eng", "--models", "qwen", "--max-budget", "20"], get=get, post=post)
    assert post.call_args.args[1:] == (
        "/team/update",
        {"team_id": "t-1", "models": ["qwen"], "max_budget": 20.0},
    )


def test_teams_update_with_no_flags_is_a_clear_error():
    r = run(["teams", "update", "eng"], get=lambda c, p, **k: [proxy_team("t-1", "eng")])
    assert r.exit_code != 0 and "nothing to update" in r.output


def test_teams_delete_resolves_alias_lists_invalidated_keys_and_needs_yes():
    post = mock.Mock()
    get = lambda c, p, **k: (
        [proxy_team("t-1", "eng")]
        if p == "/team/list"
        else {"keys": [{"token": "sk-t", "key_alias": "eng-bot", "team_id": "t-1"}], "total_pages": 1}
        if p == "/key/list"
        else {}
    )
    r = run(["teams", "delete", "eng"], get=get, post=post)
    assert r.exit_code != 0 and "without --yes" in r.output and post.assert_not_called() is None
    r = run(["--json", "teams", "delete", "eng", "--yes"], get=get, post=post)
    out = json.loads(r.output)
    assert out["deleted"] == {"team_ids": ["t-1"]} and out["keys_removed"] == [
        {"alias": "eng-bot", "token": "sk-t"}
    ]
    assert post.call_args.args[1] == "/team/delete"


def test_teams_delete_unknown_ref_is_an_error():
    r = run(
        ["teams", "delete", "ghost", "--yes"],
        get=lambda c, p, **k: [proxy_team("t-1")] if p == "/team/list" else {},
    )
    assert r.exit_code != 0 and "no live team matches 'ghost'" in r.output and "`teams list`" in r.output


def test_teams_block_dry_run_sends_team_ids_and_block_needs_yes():
    post = mock.Mock()
    get = lambda c, p, **k: [proxy_team("t-1", "eng")] if p == "/team/list" else {}
    r = run(["--dry-run", "teams", "block", "eng"], get=get, post=post)
    assert json.loads(r.output)["body"] == {"team_ids": ["t-1"]}
    post.assert_not_called()
    r = run(["teams", "block", "eng"], get=get, post=post)
    assert r.exit_code != 0 and "without --yes" in r.output
    post.assert_not_called()
    r = run(["teams", "unblock", "eng", "--yes"], get=get, post=post)
    assert post.call_args.args[1] == "/team/unblock"


def test_teams_member_add_by_name_resolves_the_user_by_email():
    get = lambda c, p, **k: (
        [proxy_team("t-1", "eng")]
        if p == "/team/list"
        else {"users": [proxy_user("svc-bot", email="svc@corp.io")], "total_pages": 1}
        if p == "/user/get_users"
        else {}
    )
    post = mock.Mock(return_value={})
    r = run(["teams", "member-add", "eng", "--user", "svc@corp.io"], get=get, post=post)
    assert post.call_args.args[1:] == (
        "/team/member_add",
        {"team_id": "t-1", "member": [{"user_email": "svc@corp.io"}]},
    )


def test_teams_member_add_unknown_bare_name_is_an_error():
    get = lambda c, p, **k: (
        [proxy_team("t-1", "eng")] if p == "/team/list" else {"users": [], "total_pages": 1}
    )
    post = mock.Mock()
    r = run(["teams", "member-add", "eng", "--user", "nobody"], get=get, post=post)
    assert r.exit_code != 0 and "no user matches 'nobody'" in r.output
    post.assert_not_called()


def test_teams_member_delete_body_uses_user_id_or_email():
    get = lambda c, p, **k: [proxy_team("t-1", "eng")] if p == "/team/list" else {}
    post = mock.Mock(return_value={})
    r = run(["teams", "member-delete", "eng", "--user", "svc-bot"], get=get, post=post)
    assert post.call_args.args[2] == {"team_id": "t-1", "user_id": "svc-bot"}
    r = run(["teams", "member-delete", "eng", "--user", "svc@corp.io"], get=get, post=post)
    assert post.call_args.args[2] == {"team_id": "t-1", "user_email": "svc@corp.io"}


# ── workflow: team lifecycle feeding keys and users ───────────────────────


def test_workflow_onboard_team_issue_team_key_then_delete_team():
    """The team story end to end: create the team, mint a key for it, see both
    in the read commands, then delete the team — and the key it owned is named."""
    created = {"t": False, "k": False}
    key = {"token": "sk-eng", "key_alias": "eng-bot", "team_id": "team-eng"}

    def get(c, p, **k):
        if p == "/team/list":
            return [proxy_team("team-eng", "eng", members=("svc-bot",))] if created["t"] else []
        if p == "/key/list":
            return {"keys": [key] if created["k"] else [], "total_pages": 1}
        return {}

    def post(c, path, body=None, **k):
        if path == "/team/new":
            assert body["team_alias"] == "eng"
            created["t"] = True
            return {"team_id": "team-eng"}
        if path == "/key/generate":
            assert body.get("team_id") == "team-eng"
            created["k"] = True
            return {"key": "sk-eng"}
        assert path == "/team/delete"
        return {}

    r = run(
        ["teams", "create", "--alias", "eng", "--team-id", "team-eng", "--member", "svc-bot"],
        get=get,
        post=post,
    )
    assert '"created"' in r.output
    r = run(["keys", "generate", "--alias", "eng-bot", "--team", "team-eng"], get=get, post=post)
    assert "sk-eng" in r.output
    r = run(["--json", "teams", "list"], get=get)
    team_row = json.loads(r.output)[0]
    assert team_row["team_id"] == "team-eng" and team_row["members"] == 1
    r = run(["teams", "delete", "eng", "--yes"], get=get, post=post)
    assert "deleted team team-eng" in r.output
    r = run(["--json", "teams", "delete", "eng", "--yes"], get=get, post=post)
    out = json.loads(r.output)
    assert out["keys_removed"] == [{"alias": "eng-bot", "token": "sk-eng"}]


# ── budgets ───────────────────────────────────────────────────────────────


def budget_row(i="1", **kw):
    return {
        "budget_id": f"bud-{i}",
        "max_budget": 100.0,
        "soft_budget": None,
        "tpm_limit": 20000,
        "rpm_limit": 60,
        "max_parallel_requests": None,
        "budget_duration": "30d",
        "model_max_budget": None,
        **kw,
    }


def bud_state(rows):
    """Stub /budget/list (both the bare-list and envelope shapes) and /budget/info."""
    state = {"rows": list(rows)}

    def get(c, p, **k):
        if p == "/budget/list":
            return state["rows"]  # old proxies return a bare list
        if p == "/budget/info":
            hit = next(r for r in state["rows"] if r.get("budget_id") == k["params"]["budget_id"])
            return {
                "info": hit,
                "keys": state.get("keys", []),
                "teams": [{"team_alias": "eng", "team_id": "t-1"}],
            }
        return {}

    return state, get


def test_budgets_create_dry_run_prints_body_sends_nothing():
    post = mock.Mock()
    r = run(
        [
            "--dry-run",
            "budgets",
            "create",
            "--budget-id",
            "eng-2026",
            "--max-budget",
            "100",
            "--duration",
            "30d",
            "--model-max-budget",
            '{"gpt-4o": 0.01}',
        ],
        post=post,
    )
    assert json.loads(r.output)["body"] == {
        "budget_id": "eng-2026",
        "max_budget": 100.0,
        "budget_duration": "30d",
        "model_max_budget": {"gpt-4o": 0.01},
    }
    assert "POST /budget/new" in r.output
    post.assert_not_called()


def test_budgets_create_with_no_cap_fails_before_the_proxy():
    post = mock.Mock()
    r = run(["budgets", "create", "--budget-id", "eng-2026"], post=post)
    assert r.exit_code != 0 and "something to cap" in r.output
    post.assert_not_called()


def test_budgets_create_posts_and_reports_the_id():
    post = mock.Mock(return_value={"budget_id": "eng-2026"})
    r = run(
        ["budgets", "create", "--budget-id", "eng-2026", "--max-budget", "100", "--soft-budget", "90"],
        post=post,
    )
    post.assert_called_once_with(
        mock.ANY, "/budget/new", {"budget_id": "eng-2026", "max_budget": 100.0, "soft_budget": 90.0}
    )
    assert "created eng-2026" in r.output


def test_budgets_list_json_and_envelope_shapes_and_table():
    state, get = bud_state([budget_row("1"), budget_row("2", max_budget=5.0)])
    r = run(["--json", "budgets", "list"], get=get)
    rows = json.loads(r.output)
    assert [row["budget_id"] for row in rows] == ["bud-1", "bud-2"] and rows[1]["max_budget"] == 5.0
    r = run(["budgets", "list"], get=lambda c, p, **k: {"data": [budget_row("1")]})  # envelope shape
    assert "BUDGET" in r.output and "RESET" in r.output
    post = mock.Mock(return_value={})  # /budget/list is a read; posts must stay absent
    r = run(["budgets", "list"], get=get, post=post)
    post.assert_not_called()


def test_budgets_info_names_the_keys_and_teams_on_the_budget():
    state, get = bud_state([budget_row("eng", budget_id="eng-2026")])
    r = run(["--json", "budgets", "info", "eng-2026"], get=get)
    out = json.loads(r.output)
    assert out["budget"]["budget_id"] == "eng-2026" and out["budget"]["max_budget"] == 100.0
    assert out["keys"] == [] and out["teams"] == [{"team_alias": "eng", "team_id": "t-1"}]
    state["keys"] = [{"key_alias": "svc", "key_name": "sha-svc"}]
    r = run(["budgets", "info", "eng-2026"], get=get)
    assert "keys 1  teams 1 on this budget" in r.output and "svc" in r.output
    r = run(["budgets", "info", "eng-2026"], get=get)
    assert "teams 1 on this budget" in r.output


def test_budgets_update_unknown_id_is_an_error_before_the_proxy():
    post = mock.Mock()
    state, get = bud_state([budget_row("1")])
    r = run(["budgets", "update", "ghost", "--max-budget", "2"], get=get, post=post)
    assert r.exit_code != 0 and "no live budget matches 'ghost'" in r.output
    post.assert_not_called()


def test_budgets_update_omits_unset_fields():
    post = mock.Mock(return_value={"budget_id": "bud-1"})
    state, get = bud_state([budget_row("1")])
    r = run(["budgets", "update", "bud-1", "--max-budget", "200", "--duration", "7d"], get=get, post=post)
    post.assert_called_once_with(
        mock.ANY, "/budget/update", {"budget_id": "bud-1", "max_budget": 200.0, "budget_duration": "7d"}
    )
    assert r.exit_code == 0


def test_budgets_update_with_nothing_to_change_fails_before_the_proxy():
    post = mock.Mock()
    state, get = bud_state([budget_row("1")])
    r = run(["budgets", "update", "bud-1"], get=get, post=post)
    assert r.exit_code != 0 and "something to cap" in r.output
    post.assert_not_called()


def test_budgets_delete_dry_run_uses_id_and_needs_yes_off_tty():
    state, get = bud_state([budget_row("1")])
    r = run(["--dry-run", "budgets", "delete", "bud-1"], get=get)
    assert json.loads(r.output)["body"] == {"id": "bud-1"}
    post = mock.Mock()
    r = run(["budgets", "delete", "bud-1"], get=get, post=post)
    assert r.exit_code != 0 and "without --yes" in r.output
    post.assert_not_called()
    post = mock.Mock(return_value={})
    r = run(["budgets", "delete", "bud-1", "--yes"], get=get, post=post)
    post.assert_called_once_with(mock.ANY, "/budget/delete", {"id": "bud-1"})
    assert '"deleted"' in r.output


def test_keys_generate_and_update_accept_budget_id():
    post = mock.Mock(return_value={"key": "sk-k"})
    r = run(["keys", "generate", "--alias", "svc", "--budget-id", "eng-2026"], post=post)
    body = {"key_alias": "svc", "budget_id": "eng-2026"}
    post.assert_called_once_with(mock.ANY, "/key/generate", body)


def test_rotate_carries_the_budget_id_to_the_new_key():
    info = {"info": {"key_alias": "svc", "models": ["m"], "budget_id": "eng-2026"}}
    r = run(["--dry-run", "keys", "rotate", "sk-old"], get=lambda c, p, **k: info)
    steps = json.loads(r.output)["steps"]
    assert steps[1]["body"]["budget_id"] == "eng-2026"


def test_workflow_budget_create_attach_reprice_delete():
    """The spend-control story: cap a fleet of keys through one budget."""
    state, get = bud_state([])
    state["keys"] = []

    def post(c, path, body=None, **k):
        if path == "/budget/new":
            state["rows"].append(dict(body))
            return dict(body)
        if path == "/key/generate":
            state["keys"].append({"key_alias": body["key_alias"], "key_name": "sha-svc"})
            return {"key": "sk-svc"}
        if path == "/budget/update":
            state["rows"][0]["max_budget"] = body["max_budget"]
            return {"budget_id": body["budget_id"]}
        if path == "/budget/delete":
            state["rows"] = [r for r in state["rows"] if r.get("budget_id") != body["id"]]
            return {}
        assert False, path
        return {}

    r = run(
        ["budgets", "create", "--budget-id", "eng-2026", "--max-budget", "100", "--duration", "30d"],
        get=get,
        post=post,
    )
    assert "created eng-2026" in r.output

    r = run(["--json", "keys", "generate", "--alias", "svc", "--budget-id", "eng-2026"], get=get, post=post)
    assert state["keys"] and state["keys"][0]["key_alias"] == "svc"

    r = run(["--json", "budgets", "info", "eng-2026"], get=get, post=post)
    out = json.loads(r.output)
    assert out["budget"]["max_budget"] == 100.0 and out["keys"][0]["key_alias"] == "svc"

    # Re-price every attached key in one update, not one per key.
    r = run(["--json", "budgets", "update", "eng-2026", "--max-budget", "200"], get=get, post=post)
    assert state["rows"][0]["max_budget"] == 200.0

    r = run(["budgets", "delete", "eng-2026", "--yes"], get=get, post=post)
    assert r.exit_code == 0 and state["rows"] == []


# ── customers ─────────────────────────────────────────────────────────────


def proxy_customer(i="1", **kw):
    return {
        "user_id": f"cust-{i}",
        "alias": f"cust-{i}",
        "spend": 0.91234,
        "max_budget": 20,
        "budget_id": None,
        "tpm_limit": 500,
        "rpm_limit": 10,
        "blocked": False,
        **kw,
    }


def cust_state(rows, envelope=False):
    """Stub /customer/list (both response shapes) and /customer/info."""
    state = {"rows": list(rows)}

    def get(c, p, **k):
        if p == "/customer/list":
            if envelope:
                return {"customers": state["rows"], "total_pages": 1, "page": 1}
            return state["rows"]  # older proxies return a bare list
        if p == "/customer/info":
            hit = next(
                (r for r in state["rows"] if r.get("user_id") == (k.get("params") or {}).get("user_id")), {}
            )
            return dict(hit)
        return {}

    return state, get


def test_customers_list_json_shapes_and_table():
    state, get = cust_state([proxy_customer(1), proxy_customer(2, max_budget=5.0)])
    r = run(["--json", "customers", "list"], get=get)
    rows = json.loads(r.output)
    assert [row["user_id"] for row in rows] == ["cust-1", "cust-2"] and rows[1]["max_budget"] == 5.0
    r = run(["customers", "list"], get=get)
    assert "USER_ID" in r.output and "BUDGET" in r.output
    post = mock.Mock(return_value={})  # a read; posts must stay absent
    r = run(["customers", "list"], get=get, post=post)
    post.assert_not_called()


def test_customers_list_tolerates_the_paginated_envelope():
    state, get = cust_state([proxy_customer(1)], envelope=True)
    r = run(["--json", "customers", "list"], get=get)
    assert [row["user_id"] for row in json.loads(r.output)] == ["cust-1"]


def test_customers_list_follows_pagination():
    def get(c, p, **k):
        if p == "/customer/list":
            if k["params"]["page"] == 1:
                return {"customers": [proxy_customer(1)], "total_pages": 2}
            return {"customers": [proxy_customer(2)], "total_pages": 2}
        return {}

    r = run(["--json", "customers", "list"], get=get)
    assert [row["user_id"] for row in json.loads(r.output)] == ["cust-1", "cust-2"]


def test_customers_list_filter_by_budget():
    state, get = cust_state([proxy_customer(1), proxy_customer(2, budget_id="eng-2026")])
    r = run(["--json", "customers", "list", "--budget", "eng-2026"], get=get)
    assert [row["user_id"] for row in json.loads(r.output)] == ["cust-2"]


def test_customers_info_resolves_an_alias_to_the_user_id():
    state, get = cust_state([proxy_customer(1, alias="acme")])
    r = run(["customers", "info", "acme"], get=get)
    assert "acme" in r.output and "cust-1" in r.output


def test_customers_create_dry_run_prints_body_sends_nothing():
    post = mock.Mock()
    r = run(
        [
            "--dry-run",
            "customers",
            "create",
            "--user-id",
            "cust-x",
            "--alias",
            "acme",
            "--max-budget",
            "20",
            "--budget-id",
            "eng-2026",
            "--rpm",
            "10",
        ],
        post=post,
    )
    assert json.loads(r.output)["body"] == {
        "user_id": "cust-x",
        "alias": "acme",
        "max_budget": 20.0,
        "budget_id": "eng-2026",
        "rpm_limit": 10,
    }
    assert "POST /customer/new" in r.output
    post.assert_not_called()


def test_customers_create_needs_a_user_id_or_alias():
    post = mock.Mock()
    r = run(["customers", "create", "--max-budget", "20"], post=post)
    assert r.exit_code != 0 and "--user-id" in r.output and "--alias" in r.output
    post.assert_not_called()


def test_customers_create_posts_the_body():
    post = mock.Mock(return_value={"user_id": "cust-x"})
    r = run(["customers", "create", "--user-id", "cust-x", "--max-budget", "20"], post=post)
    post.assert_called_once_with(mock.ANY, "/customer/new", {"user_id": "cust-x", "max_budget": 20.0})
    assert "created cust-x" in r.output


def test_customers_update_unknown_ref_is_an_error_before_the_proxy():
    post = mock.Mock()
    state, get = cust_state([proxy_customer(1)])
    r = run(["customers", "update", "ghost", "--max-budget", "2"], get=get, post=post)
    assert (
        r.exit_code != 0 and "no live customer matches 'ghost'" in r.output and "`customers list`" in r.output
    )
    post.assert_not_called()


def test_customers_update_resolves_alias_and_omits_unset_fields():
    post = mock.Mock(return_value={"user_id": "cust-1"})
    state, get = cust_state([proxy_customer(1, alias="acme")])
    r = run(["customers", "update", "acme", "--max-budget", "30"], get=get, post=post)
    post.assert_called_once_with(mock.ANY, "/customer/update", {"user_id": "cust-1", "max_budget": 30.0})
    assert r.exit_code == 0
    post = mock.Mock()
    r = run(["customers", "update", "acme"], get=get, post=post)
    assert r.exit_code != 0 and "nothing to update" in r.output
    post.assert_not_called()


def test_customers_block_unblock_resolve_speak_plural_and_block_needs_yes():
    state, get = cust_state([proxy_customer(1, alias="acme")])
    r = run(["--dry-run", "customers", "block", "acme"], get=get)
    assert json.loads(r.output)["body"] == {"user_ids": ["cust-1"]}
    post = mock.Mock()
    r = run(["customers", "block", "acme"], get=get, post=post)
    assert r.exit_code != 0 and "without --yes" in r.output
    post.assert_not_called()
    post = mock.Mock(return_value={"blocked": ["cust-1"]})
    r = run(["customers", "unblock", "acme"], get=get, post=post)  # unblock is not destructive
    assert post.call_args.args[1:] == ("/customer/unblock", {"user_ids": ["cust-1"]})
    r = run(["customers", "block", "acme", "--yes"], get=get, post=post)
    post.assert_called_with(mock.ANY, "/customer/block", {"user_ids": ["cust-1"]})


def test_customers_delete_dry_run_uses_user_ids_and_gates_on_yes():
    state, get = cust_state([proxy_customer(1)])
    r = run(["--dry-run", "customers", "delete", "cust-1"], get=get)
    assert json.loads(r.output)["body"] == {"user_ids": ["cust-1"]}  # the family's plural outlier
    post = mock.Mock()
    r = run(["customers", "delete", "cust-1"], get=get, post=post)
    assert r.exit_code != 0 and "without --yes" in r.output
    post.assert_not_called()
    post = mock.Mock(return_value={})
    r = run(["customers", "delete", "cust-1", "--yes"], get=get, post=post)
    post.assert_called_once_with(mock.ANY, "/customer/delete", {"user_ids": ["cust-1"]})
    assert '"deleted"' in r.output


def test_workflow_budget_capped_customer_blocked_then_deleted():
    """The end-user story: a customer onboarded onto a shared budget, blocked
    when it is abused, unblocked, then removed."""
    state, get = cust_state([], envelope=True)

    def post(c, path, body=None, **k):
        if path == "/customer/new":
            state["rows"].append(dict(body, spend=0, blocked=False))
            return dict(body)
        if path in ("/customer/block", "/customer/unblock"):
            for r_ in state["rows"]:
                if r_.get("user_id") in body["user_ids"]:
                    r_["blocked"] = path == "/customer/block"
            return {"blocked": body["user_ids"]}
        assert path == "/customer/delete", path
        state["rows"] = [r_ for r_ in state["rows"] if r_.get("user_id") not in body["user_ids"]]
        return {}

    r = run(
        ["customers", "create", "--user-id", "cust-x", "--alias", "acme", "--budget-id", "eng-2026"],
        get=get,
        post=post,
    )
    assert "created cust-x" in r.output

    r = run(["--json", "customers", "list", "--budget", "eng-2026"], get=get)
    rows = json.loads(r.output)
    assert [row["user_id"] for row in rows] == ["cust-x"] and rows[0]["budget_id"] == "eng-2026"

    r = run(["customers", "block", "acme", "--yes"], get=get, post=post)
    assert r.exit_code == 0
    r = run(["--json", "customers", "info", "acme"], get=get)
    assert json.loads(r.output)["blocked"] is True
    r = run(["customers", "unblock", "acme"], get=get, post=post)
    assert r.exit_code == 0
    r = run(["--json", "customers", "info", "acme"], get=get)
    assert json.loads(r.output)["blocked"] is False

    r = run(["customers", "delete", "cust-x", "--yes"], get=get, post=post)
    assert r.exit_code == 0 and state["rows"] == []


# ── logs list / logs summary ──────────────────────────────────────────────

import hashlib

SVC_TOKEN, OTHER_TOKEN = "b" * 64, "c" * 64
MASTER_HASH = hashlib.sha256(b"sk-master").hexdigest()


def log_row(i, **kw):
    """A /spend/logs row, as the proxy writes it (sha256 key, ISO timestamps)."""
    row = {
        "request_id": f"req-{i}",
        "call_type": "/chat/completion",
        "model": "bedrock/qwen-2.5",
        "model_group": "qwen",
        "api_key": SVC_TOKEN,
        "user": "svc-bot",
        "team_id": "eng",
        "prompt_tokens": 100,
        "completion_tokens": 50,
        "spend": 0.0005,
        "startTime": f"2026-10-11T00:0{i}:00",
        "endTime": f"2026-10-11T00:0{i}:02",
        "cache_hit": False,
        "metadata": {"user_api_key_alias": "svc"},
    }
    row.update(kw)
    return row


def log_proxy(rows):
    def get(c, p, **k):
        if p.startswith("/spend/logs"):
            return rows
        if p == "/key/list":
            return {
                "keys": [
                    {"key_alias": "svc", "token": SVC_TOKEN},
                    {"key_alias": "web", "token": OTHER_TOKEN},
                ],
                "total_pages": 1,
            }
        return {}

    return get


def test_logs_list_rows_newest_first_with_named_caller():
    r = run(["--json", "logs", "list", "--days", "2"], get=log_proxy([log_row(2), log_row(1)]))
    d = json.loads(r.output)
    assert d["matched"] == 2 and d["window_days"] == 2
    assert [row["request_id"] for row in d["rows"]] == ["req-2", "req-1"]
    assert d["rows"][0]["caller"] == "svc" and SVC_TOKEN not in r.output
    assert d["rows"][0]["spend"] == 0.0005 and d["rows"][0]["latency_ms"] == 2000.0


def test_logs_list_names_the_master_key_and_later_gone_keys():
    r = run(
        ["--json", "logs", "list"],
        get=log_proxy(
            [
                log_row(1, api_key=MASTER_HASH),
                log_row(2, api_key="f" * 64, metadata={"user_api_key_alias": "old-svc"}),
            ]
        ),
    )
    callers = {row["caller"] for row in json.loads(r.output)["rows"]}
    assert callers == {"(master key)", "old-svc (gone)"}


def test_logs_list_filters_by_alias_user_team_model():
    rows = [
        log_row(1),
        log_row(2, user="web-end", model_group="embed", model="embed", api_key=OTHER_TOKEN, team_id=None),
        log_row(3, model_group="embed", model="embed", api_key=OTHER_TOKEN, team_id="ops"),
    ]

    def get(c, p, **k):
        if p.startswith("/spend/logs"):
            return rows
        if p == "/key/list":
            return {
                "keys": [
                    {"key_alias": "svc", "token": SVC_TOKEN},
                    {"key_alias": "web", "token": OTHER_TOKEN},
                ],
                "total_pages": 1,
            }
        return {}

    d = json.loads(run(["--json", "logs", "list", "--key", "svc"], get=get).output)
    assert [row["request_id"] for row in d["rows"]] == ["req-1"] and d["filters"]["key"] == "svc"
    assert json.loads(run(["--json", "logs", "list", "--user", "web-end"], get=get).output)["matched"] == 1
    assert json.loads(run(["--json", "logs", "list", "--team", "ops"], get=get).output)["matched"] == 1
    d = json.loads(run(["--json", "logs", "list", "--model", "embed", "--limit", "1"], get=get).output)
    assert d["matched"] == 2 and len(d["rows"]) == 1 and d["rows"][0]["request_id"] == "req-3"


def test_logs_list_refuses_ambiguous_alias_before_the_proxy():
    saw_logs = []

    def get(c, p, **k):
        if p.startswith("/spend/logs"):
            saw_logs.append(True)
            return [log_row(1)]
        if p == "/key/list":
            return {
                "keys": [
                    {"key_alias": "svc", "token": SVC_TOKEN},
                    {"key_alias": "svc", "token": OTHER_TOKEN},
                ],
                "total_pages": 1,
            }
        return {}

    r = run(["--json", "logs", "list", "--key", "svc"], get=get)
    assert r.exit_code != 0 and "matches 2 keys" in r.output and not saw_logs


def test_logs_summary_totals_and_human_output():
    rows = [
        log_row(1, spend=0.5),
        log_row(2, spend=0.5, completion_tokens=0),
        log_row(
            3,
            spend=0.2,
            model_group="embed",
            model="embed",
            startTime="2026-10-11T05:00:00",
            endTime="2026-10-11T05:00:04",
        ),
        log_row(4, spend=0.0, cache_hit=True),
    ]
    r = run(["--json", "logs", "summary"], get=log_proxy(rows))
    s = json.loads(r.output)
    assert s["requests"] == 4 and s["spend"] == 1.2 and s["cache_hits"] == 1
    assert (
        s["latency_ms"]["p50"] == 2000.0
        and s["latency_ms"]["p95"] == 4000.0
        and s["latency_ms"]["max"] == 4000.0
    )
    assert s["models"][0]["model"] == "qwen" and s["models"][0]["latency_ms"]["p50"] == 2000.0
    assert s["models"][1]["model"] == "embed" and s["models"][1]["latency_ms"]["p50"] == 4000.0

    r = run(["logs", "summary"], get=log_proxy(rows))
    assert "4 request(s) in the last 7 day(s): $1.2 · cache 1 hit(s)" in r.output
    assert "p50/p95/max: 2000.0ms / 4000.0ms / 4000.0ms" in r.output


def test_workflow_spend_total_then_logs_drill_down_per_key():
    """`spend --by key` shows a key burning budget; `logs list --key` names the
    requests behind that number — same log, drill-down view."""
    rows = [log_row(1, spend=0.5), log_row(2, spend=0.5), log_row(3, spend=9.0, api_key=OTHER_TOKEN)]

    r = run(["--json", "spend", "--by", "key"], get=log_proxy(rows))
    per_key = {row["key"]: row["spend"] for row in json.loads(r.output)["rows"]}
    assert per_key["svc"] == 1.0 and per_key["web"] == 9.0

    d = json.loads(run(["--json", "logs", "list", "--key", "svc"], get=log_proxy(rows)).output)
    assert d["matched"] == 2
    assert {row["request_id"] for row in d["rows"]} == {"req-1", "req-2"}


# ── tags: key tagging and per-tag spend attribution ───────────────────────


def test_keys_generate_tags_dry_run_sends_metadata_sends_nothing():
    post = mock.Mock()
    r = run(
        ["--dry-run", "keys", "generate", "--alias", "feat", "--tags", "feat-x, team-a,feat-x"], post=post
    )
    assert json.loads(r.output)["body"]["metadata"] == {"tags": ["feat-x", "team-a"]}
    post.assert_not_called()


def test_keys_generate_refuses_a_tag_of_nothing_before_the_proxy():
    post = mock.Mock()
    r = run(["keys", "generate", "--alias", "feat", "--tags", " , ,"], post=post)
    assert r.exit_code != 0 and "no usable tag names" in r.output
    post.assert_not_called()


def test_keys_update_tags_merge_over_existing_metadata():
    keys = {
        "keys": [{"token": "tok-1", "key_alias": "svc", "metadata": {"team": "eng", "tags": ["old"]}}],
        "total_pages": 1,
    }
    post = mock.Mock(return_value={"token": "tok-1"})
    r = run(
        ["--json", "keys", "update", "svc", "--tags", "feat-x,old"], get=lambda c, p, **k: keys, post=post
    )
    body = post.call_args.args[2]
    assert body["key"] == "tok-1"
    assert body["metadata"] == {"team": "eng", "tags": ["feat-x", "old"]}  # tags replaced, rest kept


def test_keys_update_refuses_empty_tags_before_the_proxy():
    post = mock.Mock()
    r = run(["keys", "update", "svc", "--tags", " ,"], post=post)
    assert r.exit_code != 0 and "no usable tag names" in r.output
    post.assert_not_called()


def test_keys_list_rows_carry_tags_from_both_shapes():
    keys = {
        "keys": [
            {"key_alias": "svc", "metadata": {"tags": ["b", "a"]}},
            {"key_alias": "old", "tags": ["z"]},  # older proxies flat-map tags
            {"key_alias": "plain"},
        ],
        "total_pages": 1,
    }
    r = run(["--json", "keys", "list"], get=lambda c, p, **k: keys)
    rows = json.loads(r.output)
    assert [row["tags"] for row in rows] == ["a, b", "z", None]


TAGS = ["feat-x", "team-a"]


def test_spend_by_tag_counts_each_tag_and_untagged_once():
    rows = [
        log_row(1, spend=1.0, request_tags=json.dumps(TAGS)),
        log_row(2, spend=0.5, request_tags=["feat-x"]),
        log_row(3, spend=0.25, request_tags=json.dumps(["team-a"])),
        log_row(4, spend=0.25),  # no tags
    ]
    r = run(["--json", "spend", "--by", "tag"], get=log_proxy(rows))
    d = json.loads(r.output)
    assert d["group_by"] == "tag" and d["log_rows"] == 4
    assert [row["tag"] for row in d["rows"]] == ["feat-x", "team-a", "(untagged)"]
    feat = next(row for row in d["rows"] if row["tag"] == "feat-x")
    assert feat["requests"] == 2 and feat["spend"] == 1.5 and feat["prompt_tokens"] == 200

    r = run(["spend", "--by", "tag"], get=log_proxy(rows))
    assert "feat-x" in r.output and "(untagged)" in r.output


def test_logs_list_and_summary_filter_by_tag():
    rows = [
        log_row(1, request_tags='["feat-x","team-a"]'),
        log_row(2, request_tags=json.dumps(["team-a"])),
        log_row(3),
    ]
    d = json.loads(run(["--json", "logs", "list", "--tag", "feat-x"], get=log_proxy(rows)).output)
    assert d["filters"] == {"tag": "feat-x"} and d["matched"] == 1 and d["rows"][0]["request_id"] == "req-1"
    assert d["rows"][0]["tags"] == ["feat-x", "team-a"]

    s = json.loads(run(["--json", "logs", "summary", "--tag", "team-a"], get=log_proxy(rows)).output)
    assert s["requests"] == 2 and s["filters"] == {"tag": "team-a"}


def test_workflow_tag_chargeback_generate_then_spend_then_logs_drill_down():
    """The point of tags: mint `feat-x` onto a key, then bill the feature from
    the log — `spend --by tag` for the money, `logs list --tag` for the rows,
    `keys update --tags` to move later traffic onto the right label."""
    post = mock.Mock(return_value={"token": "sk-new"})
    r = run(["--json", "keys", "generate", "--alias", "feat", "--tags", "feat-x"], post=post)
    assert post.call_args.args[1:] == (
        "/key/generate",
        {"key_alias": "feat", "metadata": {"tags": ["feat-x"]}},
    )

    rows = [
        log_row(1, request_tags='["feat-x"]', spend=2.0),
        log_row(2, request_tags=json.dumps(["other"]), spend=1.0),
    ]

    def get(c, p, **k):
        if p.startswith("/spend/logs"):
            return rows
        if p == "/key/list":
            return {
                "keys": [{"key_alias": "feat", "token": SVC_TOKEN, "metadata": {"tags": ["feat-x"]}}],
                "total_pages": 1,
            }
        return {}

    per_tag = json.loads(run(["--json", "spend", "--by", "tag"], get=get).output)["rows"]
    assert [row["tag"] for row in per_tag] == ["feat-x", "other"]

    d = json.loads(run(["--json", "logs", "list", "--tag", "feat-x", "--limit", "1"], get=get).output)
    assert d["matched"] == 1 and d["rows"][0]["caller"] == "feat" and d["rows"][0]["tags"] == ["feat-x"]

    # a retag sends the merged metadata; the old tags stop accruing from now on
    post2 = mock.Mock(return_value={"token": SVC_TOKEN})
    r = run(["--dry-run", "keys", "update", "feat", "--tags", "feat-y, feat-x"], get=get, post=post2)
    assert json.loads(r.output)["body"]["metadata"] == {"tags": ["feat-y", "feat-x"]}


# ── usage report (server-side spend aggregation) ──────────────────────────

HASH = "a" * 64
REPORT_ROWS = [
    {"date": "2026-10-02", "api_key": HASH, "spend": 0.25, "prompt_tokens": 40, "completion_tokens": 12},
    {"date": "2026-10-02", "team_id": "team-q", "spend": 1.0},
    {"date": "2026-10-01", "api_key": HASH, "spend": 1.5, "completion_tokens": 30},
    {"data": "not a row"},  # tolerate junk in the envelope rather than crash
]


def test_usage_report_day_totals_group_client_side():
    def get(c, p, **k):
        assert p == "/global/spend/report"
        return REPORT_ROWS

    r = run(["usage", "report", "--days", "7"], get=get)
    assert r.exit_code == 0
    assert "by day: $2.75 over 2 day(s)" in r.output  # 1.5 + 0.25 + 1.0


def test_usage_report_days_window_is_the_query_it_sends():
    seen = {}

    def get(c, p, **k):
        if p == "/global/spend/report":
            seen.update(k.get("params") or {})
        return []

    run(["usage", "report", "--days", "3"], get=get)
    assert "group_by" not in seen  # day has no server-side form: default rows, summed client-side
    from datetime import date, timedelta

    e = date.today() + timedelta(days=1)
    assert seen["start_date"] == (e - timedelta(days=4)).isoformat() and seen["end_date"] == e.isoformat()


def test_usage_report_explicit_range_overrides_days_and_lands_in_the_query():
    seen = {}

    def get(c, p, **k):
        if p == "/global/spend/report":
            seen.update(k.get("params") or {})
        return []

    r = run(["usage", "report", "--days", "3", "--start", "2026-01-01", "--end", "2026-01-31"], get=get)
    assert r.exit_code == 0 and seen == {"start_date": "2026-01-01", "end_date": "2026-01-31"}


def test_usage_report_range_errors_before_the_proxy():
    post = mock.Mock()
    for args in (
        ["usage", "report", "--start", "2026-01-01"],
        ["usage", "report", "--start", "2026-1-1", "--end", "2026-01-31"],
        ["usage", "report", "--start", "2026-02-01", "--end", "2026-01-31"],
    ):
        r = run(args, post=post)
        assert r.exit_code != 0 and "Error" in r.output
    post.assert_not_called()


def test_usage_report_api_key_rows_are_named_like_spend_by_key():
    def get(c, p, **k):
        if p == "/global/spend/report":
            return {"data": REPORT_ROWS}
        if p == "/key/list":
            return {"keys": [{"token": HASH, "key_alias": "svc"}]}
        return {}

    r = run(["--json", "usage", "report", "--by", "api_key", "--days", "7"], get=get)
    assert r.exit_code == 0
    out = json.loads(r.output)
    names = {row["api_key"] for row in out["rows"]}
    assert "svc" in names  # the hash is named through the live key list
    assert HASH not in names  # and the secret-shaped hash never leaks into the output
    first = next(row for row in out["rows"] if row["date"] == "2026-10-02" and row["api_key"] == "svc")
    assert first["spend"] == 0.25 and first["prompt_tokens"] == 40
    assert out["rows"][-1]["api_key"] == "(unattributed)"  # the junk row did not crash the view


def test_usage_report_unknown_hash_is_unknown_not_a_secret():
    def get(c, p, **k):
        if p == "/global/spend/report":
            return {"data": [{"date": "2026-10-01", "api_key": "f" * 64, "spend": 1.0}]}
        return {}

    r = run(["usage", "report", "--by", "api_key", "--days", "7"], get=get)
    assert "svc" not in r.output and HASH not in r.output and "(unknown ffffffffff...)" in r.output


def test_usage_report_entity_sanity_and_limit():
    r = run(
        ["--json", "usage", "report", "--by", "team", "--days", "7", "--limit", "1"],
        get=lambda c, p, **k: REPORT_ROWS if p == "/global/spend/report" else {},
    )
    assert r.exit_code == 0
    out = json.loads(r.output)
    assert len(out["rows"]) == 1
    assert out["window"] == {"start_date": out["window"]["start_date"], "end_date": out["window"]["end_date"]}
    row = out["rows"][0]
    assert row["date"] == "2026-10-02" and row["team"] == "team-q" and row["spend"] == 1.0


# ── workflow: the wide-window money view matches the drill-down window ────


def test_workflow_spend_by_key_and_usage_report_agree_and_logs_drill_down():
    """`spend --by key` (raw log, client-side) and `usage report --by api_key`
    (server-side report) name the same caller the same way; `logs list --key`
    then shows the requests behind it."""
    log_rows = [
        {
            "api_key": HASH,
            "spend": 1.5,
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "startTime": "2026-10-01T10:00:00",
            "endTime": "2026-10-01T10:00:03",
            "model": "qwen",
            "request_tags": '["feat-x"]',
        },
        {
            "api_key": HASH,
            "spend": 0.25,
            "prompt_tokens": 2,
            "completion_tokens": 1,
            "startTime": "2026-10-02T10:00:00",
            "endTime": "2026-10-02T10:00:02",
            "model": "qwen",
        },
    ]

    # the proxy's own report sees the same log: the two requests, per key and day
    report_rows = [
        {"date": "2026-10-01", "api_key": HASH, "spend": 1.5, "prompt_tokens": 10, "completion_tokens": 5},
        {"date": "2026-10-02", "api_key": HASH, "spend": 0.25, "prompt_tokens": 2, "completion_tokens": 1},
    ]

    def get(c, p, **k):
        if p == "/key/list":
            return {"keys": [{"token": HASH, "key_alias": "svc"}]}
        if p.startswith("/spend/logs"):
            return log_rows
        if p == "/global/spend/report":
            return {"data": report_rows}
        return {}

    r1 = run(["spend", "--by", "key", "--days", "7"], get=get)
    assert r1.exit_code == 0 and "svc" in r1.output and "1.75" in r1.output
    r2 = run(["--json", "usage", "report", "--by", "api_key", "--days", "7"], get=get)
    out = json.loads(r2.output)
    assert r2.exit_code == 0 and round(out["spend"], 2) == 1.75 and "svc" in json.dumps(out["rows"])
    r3 = run(["logs", "list", "--key", "svc", "--days", "7"], get=get)
    assert r3.exit_code == 0 and r3.output.count("qwen") == 2


# ── usage activity / usage predict (the /global/activity + forecast reads) ─

DAU_ROWS = {
    "data": [
        {"date": "2026-11-02T00:00:00", "num_daily_active_users": 5, "total_spend": 12.5},
        {"date": "2026-11-01", "num_daily_active_users": 3, "total_spend": 8.0, "junk": "ignored"},
    ],
    "metadata": {"total_daily_active_users": 7},
}


def test_usage_activity_dau_is_the_default_and_posts_the_window():
    post = mock.Mock(return_value=DAU_ROWS)
    r = run(["usage", "activity", "--days", "7"], post=post)
    assert r.exit_code == 0
    assert post.call_args.args[1] == "/global/activity/daily_active_users_and_spend"
    body = post.call_args.args[2]
    assert set(body) == {"start_date", "end_date"}
    assert "2026-11-02" in r.output and "12.5" in r.output and "ACTIVE" in r.output


def test_usage_activity_json_carries_window_by_rows_and_metadata():
    r = run(
        ["--json", "usage", "activity", "--by", "user", "--days", "7"], post=mock.Mock(return_value=DAU_ROWS)
    )
    out = json.loads(r.output)
    assert r.exit_code == 0
    assert out["by"] == "user" and out["window"]["start_date"]
    assert out["rows"][0] == {"date": "2026-11-02", "active_users": 5, "spend": 12.5}
    assert out["metadata"] == {"total_daily_active_users": 7}


def test_usage_activity_model_expands_one_row_per_model():
    res = {"data": [{"date": "2026-11-01", "value": {"qwen": 3, "gpt-4o": "1"}}]}
    r = run(["--json", "usage", "activity", "--by", "model", "--days", "7"], post=mock.Mock(return_value=res))
    out = json.loads(r.output)
    assert r.exit_code == 0 and out["rows"] == [
        {"date": "2026-11-01", "model": "qwen", "requests": 3},
        {"date": "2026-11-01", "model": "gpt-4o", "requests": 1},
    ]
    r2 = run(["usage", "activity", "--by", "model", "--days", "7"], post=mock.Mock(return_value=res))
    assert "qwen" in r2.output and "gpt-4o" in r2.output and "REQUESTS" in r2.output


def test_usage_activity_exception_and_latency_fail_before_the_proxy_without_model():
    post = mock.Mock()
    r = run(["usage", "activity", "--by", "exception", "--days", "7"], post=post)
    assert r.exit_code != 0 and "--model" in r.output
    r2 = run(["usage", "activity", "--by", "latency", "--days", "7"], post=post)
    assert r2.exit_code != 0
    post.assert_not_called()


def test_usage_activity_exception_and_latency_target_the_group_path_and_body():
    post = mock.Mock(
        side_effect=[
            {"data": [{"date": "2026-11-01", "value": {"timeout": 2}}]},
            {
                "data": [
                    {
                        "date": "2026-11-01",
                        "value": {"latency_ms_p50": 4.0, "latency_ms_p95": 5.0, "latency_ms_p99": 5.4},
                    }
                ]
            },
        ]
    )
    args = [
        "--json",
        "usage",
        "activity",
        "--model",
        "hosted_vllm/qwen",
        "--start",
        "2026-11-01",
        "--end",
        "2026-11-02",
    ]
    r = run([*args, "--by", "exception"], post=post)
    out = json.loads(r.output)
    assert post.call_args_list[0].args[1] == "/global/activity/exceptions/hosted_vllm%2Fqwen"
    assert out["window"] == {"start_date": "2026-11-01", "end_date": "2026-11-02"}
    assert out["rows"] == [{"date": "2026-11-01", "exception": "timeout", "count": 2}]
    r2 = run([*args, "--by", "latency"], post=post)
    out2 = json.loads(r2.output)
    assert post.call_args_list[1].args[1] == "/global/activity/latency/hosted_vllm%2Fqwen"
    assert out2["rows"][0]["latency_ms_p95"] == 5.0


def test_usage_predict_posts_the_fixed_duration_and_forecasts():
    res = {
        "spend": 6.5,
        "predicted_spend": 8.1,
        "predicted_start_date": "2026-11-17T00:00:00",
        "predicted_end_date": "2026-11-24",
    }
    post = mock.Mock(return_value=res)
    r = run(["--json", "usage", "predict", "--days", "7"], post=post)
    out = json.loads(r.output)
    assert r.exit_code == 0
    assert post.call_args.args[1] == "/global/predict/spend/fixed_duration"
    assert post.call_args.args[2] == out["window"]
    assert out["predicted_spend"] == 8.1 and out["predicted_start_date"] == "2026-11-17"
    r2 = run(["usage", "predict", "--days", "7"], post=mock.Mock(return_value=res))
    assert "8.1" in r2.output and "2026-11-17 .. 2026-11-24" in r2.output


def test_usage_predict_window_errors_before_the_proxy():
    post = mock.Mock()
    r = run(["usage", "predict", "--start", "2026-11-01"], post=post)
    assert r.exit_code != 0 and "go together" in r.output
    post.assert_not_called()


def test_workflow_usage_report_and_activity_and_predict_share_one_window():
    """The money view, the traffic view and the forecast are asked about the
    same window — one `--days/--start/--end` answer for all three."""
    post = mock.Mock(return_value=DAU_ROWS)
    get = mock.Mock(return_value=[{"date": "2026-11-02", "team_id": "t", "spend": 12.5}])
    r_act = run(["--json", "usage", "activity", "--by", "user", "--days", "7"], get=get, post=post)
    r_rep = run(["--json", "usage", "report", "--by", "day", "--days", "7"], get=get, post=post)
    act, rep = json.loads(r_act.output), json.loads(r_rep.output)
    assert act["window"] == rep["window"]
    body = post.call_args.args[2]
    assert body == act["window"]
    r_pred = run(["--json", "usage", "predict", "--days", "7"], get=get, post=post)
    assert json.loads(r_pred.output)["window"] == act["window"]
    assert rep["spend"] == 12.5


# ── tags (the proxy's tag table) ──────────────────────────────────────────


def tag(name="feat-checkout", **kw):
    return {
        "tag": name,
        "description": "feature work",
        "models": [],
        "keys": ["svc"],
        "budget_id": None,
        **kw,
    }


def test_tags_list_tolerates_string_items_and_shows_rows():
    get = lambda c, p, **k: {"tags": [tag(), "cfg-declared"]} if p == "/tag/list" else {}
    r = run(["tags", "list"], get=get)
    assert r.exit_code == 0 and "feat-checkout" in r.output and "cfg-declared" in r.output
    r2 = run(["--json", "tags", "list"], get=get)
    rows = json.loads(r2.output)
    assert rows[0] == {
        "tag": "feat-checkout",
        "description": "feature work",
        "models": [],
        "keys": ["svc"],
        "budget_id": None,
    }
    assert rows[1]["tag"] == "cfg-declared" and rows[1]["description"] is None


def test_tags_update_dry_run_merges_the_current_row_and_sends_nothing():
    get = lambda c, p, **k: {"tags": [tag(models=["qwen"], keys=["svc"])]} if p == "/tag/list" else {}
    post = mock.Mock()
    r = run(
        ["--dry-run", "tags", "update", "feat-checkout", "--budget-id", "eng-2026"],
        get=get,
        post=post,
    )
    body = json.loads(r.output)["body"]
    assert body == {
        "tag": "feat-checkout",
        "description": "feature work",
        "models": ["qwen"],
        "keys": ["svc"],
        "budget_id": "eng-2026",
    }
    post.assert_not_called()


def test_tags_update_new_tag_upserts_only_its_flags():
    get = lambda c, p, **k: {"tags": [tag()]} if p == "/tag/list" else {}
    post = mock.Mock(return_value={"updated_tag": {"tag": "feat-2", "budget_id": "b1"}})
    r = run(["tags", "update", "feat-2", "--budget-id", "b1", "--models", "qwen,embed"], get=get, post=post)
    post.assert_called_once()
    assert post.call_args.args[1:] == (
        "/tag/update",
        {"tag": "feat-2", "budget_id": "b1", "models": ["qwen", "embed"]},
    )
    assert r.exit_code == 0 and "created" in r.output


def test_tags_update_nothing_to_set_is_refused_before_the_proxy():
    post = mock.Mock()
    r = run(["tags", "update", "feat-checkout"], post=post)
    assert r.exit_code != 0 and "nothing to update" in r.output
    post.assert_not_called()


def test_tags_update_sets_keys_and_description_from_flags():
    get = lambda c, p, **k: {"tags": [tag()]} if p == "/tag/list" else {}
    post = mock.Mock(return_value={})
    r = run(
        ["--json", "tags", "update", "feat-checkout", "--keys", "a,b", "--description", "checkout"],
        get=get,
        post=post,
    )
    post.assert_called_once()
    assert post.call_args.args[1:] == (
        "/tag/update",
        {"tag": "feat-checkout", "description": "checkout", "keys": ["a", "b"]},
    )


def test_tags_delete_refuses_unknown_tag_and_requires_yes():
    get = lambda c, p, **k: {"tags": [tag()]} if p == "/tag/list" else {}
    post = mock.Mock()
    r = run(["tags", "delete", "ghost", "--yes"], get=get, post=post)
    assert r.exit_code != 0 and "no live tag matches 'ghost'" in r.output
    post.assert_not_called()
    r2 = run(["tags", "delete", "feat-checkout"], get=get, post=post)
    assert r2.exit_code != 0 and "without --yes" in r2.output
    post.assert_not_called()


def test_tags_delete_dry_run_exact_body_then_real():
    get = lambda c, p, **k: {"tags": [tag()]} if p == "/tag/list" else {}
    post = mock.Mock(return_value={"deleted_keys": [], "deleted_tags": ["feat-checkout"]})
    r = run(["--dry-run", "tags", "delete", "feat-checkout"], get=get, post=post)
    assert json.loads(r.output)["body"] == {"tags": ["feat-checkout"]}
    post.assert_not_called()
    r2 = run(["--json", "tags", "delete", "feat-checkout", "--yes"], get=get, post=post)
    assert post.call_args.args[1:] == ("/tag/delete", {"tags": ["feat-checkout"]})
    assert json.loads(r2.output) == {"deleted": "feat-checkout"}


# ── workflow: a chargeback tag, capped once, billed per tag ───────────────


def test_workflow_keys_carry_a_tag_the_tag_table_caps_it_and_bills_it():
    """keys generate --tags puts the tag on the key; tags update gives the tag
    its own budget (set once, applied to every key riding it); spend --by tag
    and tags list then both show the same tag."""
    state = {"tag_budget": None}

    def get(c, p, **k):
        if p == "/key/list":
            return {"keys": [], "total_pages": 1}
        if p == "/tag/list":
            return {"tags": [{"tag": "feat-checkout", "budget_id": state["tag_budget"]}]}
        rows = [
            {
                "api_key": "a" * 64,
                "spend": 1.5,
                "model_group": "qwen",
                "prompt_tokens": 10,
                "completion_tokens": 4,
                "request_tags": json.dumps(["feat-checkout"]),
            },
            {"api_key": "b" * 64, "spend": 0.25, "model_group": "qwen", "prompt_tokens": 1},
        ]
        return rows if p.startswith("/spend/logs") else {}

    def post(c, path, body=None, **k):
        if path == "/tag/update":
            state["tag_budget"] = body["budget_id"]
        return {}

    r1 = run(["keys", "generate", "--alias", "svc", "--models", "qwen", "--tags", "feat-checkout"], get=get)
    assert r1.exit_code == 0

    r2 = run(["tags", "update", "feat-checkout", "--budget-id", "eng-2026"], get=get, post=post)
    assert r2.exit_code == 0 and state["tag_budget"] == "eng-2026"

    r3 = run(["--json", "spend", "--by", "tag", "--days", "7"], get=get)
    rows = json.loads(r3.output)["rows"]
    assert [row["tag"] for row in rows] == ["feat-checkout", "(untagged)"]
    assert rows[0]["spend"] == 1.5 and rows[0]["requests"] == 1

    r4 = run(["--json", "tags", "list"], get=get)
    assert [row["budget_id"] for row in json.loads(r4.output)] == ["eng-2026"]


# ── callbacks (logging/observability), v0.15.0 ────────────────────────────


def test_callbacks_list_shows_the_active_loggers_by_event_type():
    from callback_fixtures import by_type_response

    get = lambda c, p, **k: by_type_response() if p == "/callbacks/list" else {}
    r = run(["callbacks", "list"], get=get)
    assert r.exit_code == 0
    assert r.output.strip().splitlines() == [
        "ON       CALLBACK",
        "success  langfuse",
        "success  otel",
    ]
    rows = json.loads(run(["--json", "callbacks", "list"], get=get).output)
    assert rows == [{"type": "success", "callback": "langfuse"}, {"type": "success", "callback": "otel"}]


def test_callbacks_config_masks_every_credential_and_names_the_source():
    from callback_fixtures import (
        LANGFUSE_PUBLIC,
        LANGFUSE_SECRET,
        LAGO_KEY,
        SLACK_WEBHOOK,
        callbacks_config_response,
    )

    res = callbacks_config_response()
    get = lambda c, p, **k: res if p == "/get/config/callbacks" else {}
    r = run(["callbacks", "config", "--alerts"], get=get)
    assert (
        r.exit_code == 0
        and LANGFUSE_SECRET not in r.output
        and LAGO_KEY not in r.output
        and SLACK_WEBHOOK not in r.output
    )
    assert "runtime" in r.output and "otel" in r.output and "addable: datadog, langfuse" in r.output
    out = json.loads(run(["--json", "callbacks", "config", "--alerts"], get=get).output)
    lf = next(row for row in out["callbacks"] if row["name"] == "langfuse")
    assert lf["type"] == "success" and lf["read_only"] is False
    assert lf["variables"] == {
        "LANGFUSE_PUBLIC_KEY": "****",
        "LANGFUSE_SECRET_KEY": "****",
        "LANGFUSE_HOST": "https://cloud.langfuse.com",
    }
    alert = out["alerts"][0]
    assert alert["name"] == "slack" and alert["variables"]["SLACK_WEBHOOK_URL"] == "****"
    assert out["available"] == sorted(["langfuse", "datadog"])
    # the non-admin response is no worse here: its REDACTED passes through untouched
    out2 = json.loads(
        run(
            ["--json", "callbacks", "config"],
            get=lambda c, p, **k: (
                callbacks_config_response(masked=True) if p == "/get/config/callbacks" else {}
            ),
        ).output
    )
    lf2 = next(row for row in out2["callbacks"] if row["name"] == "langfuse")
    assert lf2["variables"]["LANGFUSE_SECRET_KEY"] == "REDACTED"


def test_callbacks_add_dry_run_masks_the_resolved_secret_and_sends_nothing():
    from callback_fixtures import callbacks_config_response

    res = callbacks_config_response()
    post = mock.Mock()
    with mock.patch.dict(os.environ, {"DD_KEY": "dd-key-value-000123"}):
        r = run(
            [
                "--dry-run",
                "callbacks",
                "add",
                "datadog",
                "--env",
                "DD_API_KEY=os.environ/DD_KEY",
                "--env",
                "DD_SITE=us5.datadoghq.com",
            ],
            get=lambda c, p, **k: res if p == "/get/config/callbacks" else {},
            post=post,
        )
    body = json.loads(r.output)["body"]
    assert body["litellm_settings"] == {"success_callback": ["datadog"]}
    assert body["environment_variables"] == {"DD_API_KEY": "****", "DD_SITE": "us5.datadoghq.com"}
    assert "dd-key-value-000123" not in r.output
    post.assert_not_called()


def test_callbacks_add_posts_config_update_with_only_the_new_name():
    from callback_fixtures import callbacks_config_response, update_ok

    res = callbacks_config_response()
    post = mock.Mock(return_value=update_ok())
    r = run(
        ["--json", "callbacks", "add", "datadog"],
        get=lambda c, p, **k: res if p == "/get/config/callbacks" else {},
        post=post,
    )
    post.assert_called_once()
    assert post.call_args.args[1:] == (
        "/config/update",
        {"litellm_settings": {"success_callback": ["datadog"]}},
    )
    assert json.loads(r.output) == update_ok()


def test_callbacks_add_refuses_configured_runtime_and_unknown_before_the_proxy():
    from callback_fixtures import callbacks_config_response

    res = callbacks_config_response()
    post = mock.Mock()
    for name, hint in [
        ("langfuse", "already configured"),
        ("otel", "runtime callback"),
        ("  ", "name the callback"),
    ]:
        r = run(
            ["callbacks", "add", name],
            get=lambda c, p, **k: res if p == "/get/config/callbacks" else {},
            post=post,
        )
        assert r.exit_code != 0 and hint in r.output
    post.assert_not_called()


def test_callbacks_delete_refuses_yes_gate_then_deletes_lower_cased():
    from callback_fixtures import callbacks_config_response, delete_ok

    res = callbacks_config_response()
    post = mock.Mock(return_value=delete_ok())
    get = lambda c, p, **k: res if p == "/get/config/callbacks" else {}
    r = run(["callbacks", "delete", "langfuse"], get=get, post=post)
    assert r.exit_code != 0 and "without --yes" in r.output
    post.assert_not_called()
    r2 = run(["--json", "callbacks", "delete", "LANGFUSE", "--yes"], get=get, post=post)
    assert post.call_args.args[1:] == ("/config/callback/delete", {"callback_name": "langfuse"})
    assert json.loads(r2.output)["removed_callback"] == "langfuse"


def test_callbacks_delete_refuses_what_the_endpoint_cannot_reach():
    from callback_fixtures import callbacks_config_response

    res = callbacks_config_response()
    post = mock.Mock()
    for name, hint in [("otel", "runtime callback"), ("lago", "/config/callback/delete only removes")]:
        r = run(
            ["callbacks", "delete", name, "--yes"],
            get=lambda c, p, **k: res if p == "/get/config/callbacks" else {},
            post=post,
        )
        assert r.exit_code != 0 and hint in r.output
    post.assert_not_called()


# ── workflow: callbacks inspected, added, then deleted ────────────────────


def test_workflow_callbacks_config_add_and_delete_stay_consistent():
    """callbacks config is the view of record: it is what the add's refusal is
    measured against, the dry-run body is the real body, and after the delete
    the stored view and the active list both agree the callback is gone."""
    from callback_fixtures import callbacks_config_response, delete_ok, update_ok

    state: dict = {"rows": [dict(r) for r in callbacks_config_response()["callbacks"]]}

    def get(c, p, **k):
        if p == "/callbacks/list":
            return {
                "success": [r["name"] for r in state["rows"]],
                "failure": [],
                "success_and_failure": [],
            }
        return {"callbacks": state["rows"]} if p == "/get/config/callbacks" else {}

    def post(c, path, body=None, **k):
        if path == "/config/update":
            name = body["litellm_settings"]["success_callback"][0]
            state["rows"].append(
                {"name": name, "type": "success", "variables": body.get("environment_variables", {})}
            )
            return update_ok()
        if path == "/config/callback/delete":
            name = body["callback_name"]
            state["rows"] = [r for r in state["rows"] if r["name"] != name]
            return delete_ok(name, remaining=tuple(r["name"] for r in state["rows"] if r["name"] != "otel"))
        return {}

    r0 = run(["callbacks", "list"], get=get)
    assert "langfuse" in r0.output and "datadog" not in r0.output

    r1 = run(["--dry-run", "callbacks", "add", "datadog"], get=get)
    assert json.loads(r1.output)["body"] == {"litellm_settings": {"success_callback": ["datadog"]}}

    r2 = run(["callbacks", "add", "datadog"], get=get, post=post)
    assert r2.exit_code == 0

    r3 = run(["callbacks", "add", "datadog"], get=get, post=post)
    assert r3.exit_code != 0 and "already configured" in r3.output

    r4 = run(["callbacks", "delete", "datadog"], get=get, post=post)
    assert r4.exit_code != 0 and "without --yes" in r4.output

    r5 = run(["callbacks", "delete", "datadog", "--yes"], get=get, post=post)
    assert r5.exit_code == 0 and "deleted callback datadog" in r5.output

    r6 = run(["callbacks", "delete", "datadog", "--yes"], get=get, post=post)
    assert r6.exit_code != 0 and "no stored callback matches 'datadog'" in r6.output

    r7 = run(["callbacks", "list"], get=get)
    assert "datadog" not in r7.output and "langfuse" in r7.output


# ── logs get (one request, whole trace) ───────────────────────────────────


def trace_row(i, **kw):
    """The `/spend/log/<id>` row: the /spend/logs row plus its payload columns."""
    row = log_row(
        i,
        metadata={"user_api_key_alias": "svc", "status": "success"},
        request=json.dumps(
            {
                "model": "bedrock/qwen-2.5",
                "headers": {"Authorization": "Bearer sk-liveabcdefghij", "x-api-key": "real-secret-1"},
                "messages": [{"role": "user", "content": "count to three"}],
            }
        ),
        response=json.dumps(
            {
                "choices": [{"message": {"role": "assistant", "content": "one two three"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
            }
        ),
    )
    row.update(kw)
    return row


def trace_proxy(row, **logs_rows):
    def get(c, p, **k):
        if p.startswith("/spend/log/"):
            return row if p[11:] == "req-1" else {}
        return log_proxy(logs_rows.get("rows", [log_row(1)]))(c, p, **k)

    return get


def test_logs_get_pins_the_path_and_the_json_shape():
    seen = []

    def get(c, p, **k):
        seen.append(p)
        return trace_proxy(trace_row(1))(c, p, **k)

    d = json.loads(run(["--json", "logs", "get", "req-1"], get=get).output)
    assert seen[0] == "/spend/log/req-1"
    assert d["request_id"] == "req-1" and d["caller"] == "svc" and d["status"] == "success"
    assert d["latency_ms"] == 2000.0 and d["spend"] == 0.0005
    assert (
        d["request"]["headers"]["Authorization"] == "****" and d["request"]["headers"]["x-api-key"] == "****"
    )
    assert d["response"]["choices"][0]["message"]["content"] == "one two three"
    assert "sk-live" not in json.dumps(d) and "real-secret" not in json.dumps(d)


def test_logs_get_quotes_a_weird_id_into_the_path():
    seen_path = []

    def get(c, p, **k):
        seen_path.append(p)
        if p.endswith("chatcmpl%2Fa%20b"):
            return trace_row(1, request_id="chatcmpl/a b")
        return {}

    r = run(["--json", "logs", "get", "chatcmpl/a b"], get=get)
    assert "/spend/log/chatcmpl%2Fa%20b" in seen_path  # first call: the trace itself
    assert json.loads(r.output)["request_id"] == "chatcmpl/a b"


def test_logs_get_human_output_redacts_payloads():
    r = run(["logs", "get", "req-1"], get=trace_proxy(trace_row(1)))
    assert "req-1 · qwen" in r.output and "2000.0ms" in r.output and "caller svc" in r.output
    assert r.output.count("****") == 2 and '"Authorization"' in r.output
    assert "sk-live" not in r.output and "real-secret" not in r.output


def test_logs_get_no_payload_drops_the_columns():
    r = run(["--json", "logs", "get", "req-1", "--no-payload"], get=trace_proxy(trace_row(1)))
    d = json.loads(r.output)
    assert "request" not in d and "response" not in d
    assert d["status"] == "success" and d["latency_ms"] == 2000.0


def test_logs_get_missing_request_is_a_clear_error_not_a_trace():
    r = run(
        ["logs", "get", "req-404"],
        get=lambda c, p, **k: (_ for _ in ()).throw(cli_mod.be.ApiError(404, "Not Found", "http://p" + p)),
    )
    assert r.exit_code != 0 and "no request" in r.output and "asynchronously" in r.output


def test_logs_get_empty_envelope_and_absent_payloads():
    r = run(
        ["--json", "logs", "get", "req-1"], get=trace_proxy({"request_id": "req-1", "model_group": "qwen"})
    )
    d = json.loads(r.output)
    assert d["request_id"] == "req-1" and d["request"] is None and d["response"] is None


def test_workflow_logs_list_row_then_get_the_trace():
    """`logs list` names the row (sha256 key, no payloads); `logs get` reads
    that same request's heavy row — and masks the secrets only the full
    trace carries."""
    rows = [log_row(1)]
    seen = []

    def get(c, p, **k):
        seen.append(p)
        if p.startswith("/spend/log/"):
            return trace_row(1)
        return log_proxy(rows)(c, p, **k)

    d = json.loads(run(["--json", "logs", "list"], get=get).output)
    assert (
        d["rows"][0]["request_id"] == "req-1"
        and "request" not in d["rows"][0]
        and SVC_TOKEN not in json.dumps(d)
    )

    r = run(["--json", "logs", "get", d["rows"][0]["request_id"]], get=get)
    d2 = json.loads(r.output)
    assert d2["request_id"] == "req-1" and d2["request"]["headers"]["Authorization"] == "****"
    assert SVC_TOKEN not in r.output and "sk-live" not in r.output
    assert [p for p in seen if p.startswith("/spend/log/")] == ["/spend/log/req-1"]


# ── audit log ─────────────────────────────────────────────────────────────


def audit_res(**kw):
    """One audit-log envelope, as the endpoint serves it."""
    row = {
        "id": "log-1",
        "created_at": "2026-12-07T10:00:00",
        "updated_at": "2026-12-07T10:00:05",
        "action": "UPDATE",
        "table": "LiteLLM_VerificationTokenTable",
        "object_id": "tok-1",
        "changed_by": "admin@corp.io",
        "request_metadata": json.dumps({"user_id": "u1"}),
        "object_diff": json.dumps(
            {
                "before": {"key_alias": "svc", "max_budget": 5, "secret_key": "sk-abcdefghij1234"},
                "after": {"key_alias": "svc", "max_budget": 11, "secret_key": None},
            }
        ),
    }
    row.update(kw)
    return {"results": [row], "total": 1, "current_page": 1, "total_pages": 1, "page_size": 25}


def get_audit(rows=None, **kw):
    import json as _json

    seen = {}

    def get(conn, path, **call_kw):
        seen["path"], seen["params"] = path, call_kw.get("params", {})
        return rows if rows is not None else _json.loads(_json.dumps(audit_res(**kw)))

    seen["get"] = get
    return seen


def test_audit_list_hits_the_paged_route_and_prints_rows():
    seen = get_audit()
    r = run(["audit", "list"], get=seen["get"])
    assert seen["path"] == "/audit/logs" and seen["params"]["page"] == 1 and seen["params"]["page_size"] == 25
    assert "1 change(s)" in r.output and "update" in r.output and "admin@corp.io" in r.output
    assert "key" in r.output


def test_audit_list_json_carries_meta_and_never_the_key_material():
    r = run(["--json", "audit", "list"], get=get_audit()["get"])
    d = json.loads(r.output)
    assert d["total"] == 1 and d["page"] == 1 and d["pages"] == 1
    assert d["rows"][0]["object"] == "tok-1" and d["rows"][0]["has_diff"] is True
    assert "sk-abcdefghij" not in r.output and "sk-master" not in r.output


def test_audit_list_filters_map_to_the_endpoint_params():
    seen = get_audit()
    r = run(["audit", "list", "--action", "update", "--table", "key", "--days", "30"], get=seen["get"])
    assert r.exit_code == 0
    p = dict(seen["params"])
    assert p["action"] == "update" and p["table_name"] == "LiteLLM_VerificationTokenTable"
    import re

    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.pop("start_date"))
    assert p == {
        "page": 1,
        "page_size": 25,
        "action": "update",
        "table_name": "LiteLLM_VerificationTokenTable",
    }


def test_audit_list_unknown_table_refused_before_the_proxy():
    get = mock.Mock()
    r = run(["audit", "list", "--table", "widgets"], get=get)
    assert r.exit_code != 0 and "unknown table" in r.output
    get.assert_not_called()


def test_audit_list_pages_through_the_endpoint():
    seen = get_audit()
    run(["audit", "list", "--page", "3", "--page-size", "50"], get=seen["get"])
    assert seen["params"]["page"] == 3 and seen["params"]["page_size"] == 50


def test_audit_show_prints_the_diff_of_the_newest_change_secret_masked():
    r = run(["audit", "show", "tok-1"], get=get_audit()["get"])
    out = r.output
    assert "1 change(s) touching object tok-1" in out
    assert "latest change — update by admin@corp.io" in out
    assert '"max_budget": 11' in out
    assert "sk-abcdefghij" not in out and "****" in out  # stored key material masked in place


def test_audit_show_json_reports_latest_diff_and_the_object_history():
    r = run(["--json", "audit", "show", "tok-1"], get=get_audit()["get"])
    d = json.loads(r.output)
    assert d["latest"]["diff"]["before"]["max_budget"] == 5
    assert d["latest"]["diff"]["after"]["max_budget"] == 11
    assert d["latest"]["diff"]["after"]["secret_key"] is None  # dropped in the update itself
    assert d["changes"][0]["object"] == "tok-1"
    assert "sk-abcdefghij" not in r.output


def test_audit_show_server_filters_by_object_id():
    seen = get_audit()
    run(["--json", "audit", "show", "tok-9"], get=seen["get"])
    assert seen["params"]["object_id"] == "tok-9"


def test_audit_nothing_logged_says_so_instead_of_a_stack():
    r = run(["audit", "show", "ghost"], get=lambda c, p, **k: {"results": [], "total": 0})
    assert r.exit_code != 0 and "no audit rows for object ghost" in r.output
    assert "audit logging" in r.output  # why: the feature has to be on in the proxy


def test_audit_proxy_error_is_named_not_traced():
    from cli_anything.litellm.core.backend import ApiError

    r = run(
        ["audit", "list"], get=mock.Mock(side_effect=ApiError(401, "invalid api key", "http://p/audit/logs"))
    )
    assert r.exit_code != 0 and "401" in r.output and "invalid api key" in r.output


def test_workflow_drill_from_list_to_object_history():
    """The workflow the commands are shaped for: audit list finds a change,
    audit show tells what the change did."""
    list_call = dict(get_audit())
    get = mock.Mock(side_effect=list_call["get"])
    r = run(["--json", "audit", "list"], get=get)
    object_id = json.loads(r.output)["rows"][0]["object"]

    def only_show(conn, path, **kw):
        assert path == "/audit/logs" and kw["params"].get("object_id") == object_id
        return list_call["get"](conn, path, **kw)

    r2 = run(["--json", "audit", "show", object_id], get=only_show)
    d = json.loads(r2.output)
    assert d["latest"]["diff"]["after"]["max_budget"] == 11
    assert "sk-abcdefghij" not in r2.output


# ── router set ────────────────────────────────────────────────────────────


def settings(strategy=None, src=None):
    """A GET /router/settings body carrying just the routing_strategy field."""
    return {
        "current_values": ({"routing_strategy": strategy} if strategy else {}),
        "source": ({"routing_strategy": src} if src else {}),
    }


def test_router_set_dry_run_prints_the_exact_body_and_sends_nothing():
    get = mock.Mock(return_value=settings("simple-shuffle", "default"))
    post = mock.Mock()
    r = run(["--dry-run", "router", "set", "usage-based-routing-v2"], get=get, post=post)
    assert json.loads(r.output)["body"] == {"routing_strategy": "usage-based-routing-v2"}
    assert json.loads(r.output)["would"] == "POST /router/settings"
    post.assert_not_called()


def test_router_set_posts_and_reports_the_move():
    get = mock.Mock(return_value=settings("simple-shuffle", "default"))
    post = mock.Mock(return_value=settings("least-busy", "db"))
    r = run(["router", "set", "least-busy"], get=get, post=post)
    post.assert_called_once()
    assert post.call_args.args[1] == "/router/settings"
    assert post.call_args.args[2] == {"routing_strategy": "least-busy"}
    assert "simple-shuffle → least-busy" in r.output


def test_router_set_json_carries_old_and_new():
    get = mock.Mock(return_value=settings("simple-shuffle"))
    post = mock.Mock(return_value=settings("cost-based-routing", "db"))
    r = run(["--json", "router", "set", "cost-based-routing"], get=get, post=post)
    data = json.loads(r.output)
    assert data == {"routing_strategy": "cost-based-routing", "was": "simple-shuffle", "source": None}


def test_router_set_refuses_an_unknown_name_before_the_proxy():
    get = mock.Mock()
    post = mock.Mock()
    r = run(["router", "set", "random"], get=get, post=post)
    assert r.exit_code != 0 and "unknown routing strategy 'random'" in r.output
    assert "latency-based-routing" in r.output  # every valid name is listed
    get.assert_not_called()
    post.assert_not_called()


def test_router_set_refuses_a_config_owned_strategy():
    get = mock.Mock(return_value=settings("simple-shuffle", "config"))
    post = mock.Mock()
    r = run(["router", "set", "least-busy"], get=get, post=post)
    assert r.exit_code != 0
    assert "router_settings.routing_strategy is set in config.yaml" in r.output
    assert "Change the config and redeploy" in r.output
    post.assert_not_called()


def test_router_set_refuses_a_no_change_when_already_set():
    get = mock.Mock(return_value=settings("least-busy", "db"))
    post = mock.Mock()
    r = run(["router", "set", "least-busy"], get=get, post=post)
    assert r.exit_code != 0 and "nothing to change" in r.output
    post.assert_not_called()


def test_router_set_then_show_workflow():
    """The set's own output and a follow-up `router show` agree on the new strategy."""
    state = {"strategy": "simple-shuffle"}

    def get(c, p, **k):
        return settings(state["strategy"], "db") if p == "/router/settings" else {}

    post = mock.Mock(side_effect=lambda c, p, body=None: state.update(strategy=body["routing_strategy"]))

    r = run(["--json", "router", "set", "latency-based-routing"], get=get, post=post)
    assert json.loads(r.output)["routing_strategy"] == "latency-based-routing"

    r = run(["--json", "router", "show"], get=get, post=post)
    assert json.loads(r.output) == {"routing_strategy": "latency-based-routing"}
