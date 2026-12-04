from __future__ import annotations

import pytest

from synology_admin_mcp.client import SynoClient, SynoError


def make_client() -> SynoClient:
    return SynoClient(host="nas.local", port=5001, user="admin", password="x")


def test_login_stores_sid_and_token(monkeypatch):
    client = make_client()
    seen = {}

    def fake_request(path, params):
        seen["path"] = path
        seen["params"] = params
        return {"success": True, "data": {"sid": "SID123", "synotoken": "TOK"}}

    monkeypatch.setattr(client, "_request", fake_request)
    client.login()

    assert client.sid == "SID123"
    assert client.token == "TOK"
    assert seen["path"] == "/webapi/auth.cgi"
    assert seen["params"]["session"] == "webui"
    assert seen["params"]["enable_syno_token"] == "yes"


def test_login_error_is_translated(monkeypatch):
    client = make_client()
    monkeypatch.setattr(client, "_request", lambda *a, **k: {
        "success": False, "error": {"code": 404},
    })
    with pytest.raises(SynoError) as exc:
        client.login()
    assert "2FA" in str(exc.value)
    assert exc.value.code == 404


def test_call_uses_max_version_and_returns_data(monkeypatch):
    client = make_client()
    client.sid = "SID"
    calls = []

    monkeypatch.setattr(client, "api_info", lambda refresh=False: {
        "SYNO.Core.System": {"path": "entry.cgi", "minVersion": 1, "maxVersion": 3},
    })

    def fake_request(path, params):
        calls.append(params)
        return {"success": True, "data": {"model": "DS920+"}}

    monkeypatch.setattr(client, "_request", fake_request)
    assert client.call("SYNO.Core.System", "info") == {"model": "DS920+"}
    assert calls[0]["version"] == 3


def test_call_relogins_once_on_119(monkeypatch):
    client = make_client()
    client.sid = "OLD"

    monkeypatch.setattr(client, "api_info", lambda refresh=False: {
        "SYNO.Core.System": {"maxVersion": 1},
    })
    responses = [
        {"success": False, "error": {"code": 119}},
        {"success": True, "data": {"ok": True}},
    ]

    def fake_request(path, params):
        if path.endswith("auth.cgi"):
            return {"success": True, "data": {"sid": "NEW"}}
        return responses.pop(0)

    monkeypatch.setattr(client, "_request", fake_request)
    assert client.call("SYNO.Core.System", "info") == {"ok": True}
    assert client.sid == "NEW"


def test_call_raises_permission_error(monkeypatch):
    client = make_client()
    client.sid = "SID"
    monkeypatch.setattr(client, "api_info", lambda refresh=False: {"A": {"maxVersion": 1}})
    monkeypatch.setattr(client, "_request", lambda *a, **k: {
        "success": False, "error": {"code": 105},
    })
    with pytest.raises(SynoError) as exc:
        client.call("A", "list")
    assert exc.value.code == 105
    assert "administradores" in str(exc.value)


def test_try_call_returns_none_for_unsupported(monkeypatch):
    client = make_client()
    client.sid = "SID"
    monkeypatch.setattr(client, "api_info", lambda refresh=False: {})
    monkeypatch.setattr(client, "_request", lambda *a, **k: {
        "success": False, "error": {"code": 102},
    })
    assert client.try_call("SYNO.Does.Not.Exist", "list") is None


def test_try_call_propagates_other_errors(monkeypatch):
    client = make_client()
    client.sid = "SID"
    monkeypatch.setattr(client, "api_info", lambda refresh=False: {"A": {"maxVersion": 1}})
    monkeypatch.setattr(client, "_request", lambda *a, **k: {
        "success": False, "error": {"code": 105},
    })
    with pytest.raises(SynoError):
        client.try_call("A", "list")


def test_http_without_optin_is_refused():
    with pytest.raises(SynoError):
        SynoClient(host="nas.local", port=5000, user="admin", password="x", https=False)
