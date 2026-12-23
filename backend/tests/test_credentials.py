"""Quitar o cambiar credenciales propias exige la actual, y cambiar la contraseña
cierra las demás sesiones."""
import time

import pytest
from app.core.config import settings
from app.core.security import create_access_token
from app.models.audit import AuditLog
from app.models.user import User
from app.services import totp

from tests.test_auth_api import (  # noqa: F401 — `client` es un fixture
    _auth, _create_user, _id_of, _register, _token, client,
)
from tests.test_security_audit import _db


def _code(secret):
    return totp._hotp(totp._key(secret), int(time.time() // 30))


@pytest.fixture
def boss(client):
    """Cuenta con PIN, patrón y 2FA, y una sesión abierta."""
    _register(client, "boss")
    H = _auth(_token(client, "boss"))
    client.post("/api/v1/auth/pin", json={"pin": "1234"}, headers=H)
    client.post("/api/v1/auth/pattern", json={"pattern": "01258"}, headers=H)
    setup = client.post("/api/v1/auth/totp/setup", headers=H).json()
    assert client.post("/api/v1/auth/totp/verify", json={"code": _code(setup["secret"])},
                       headers=H).status_code == 200
    return H, setup


def _me(client, H):
    return client.get("/api/v1/auth/me", headers=H).json()


def test_open_session_alone_cannot_remove_credentials(client, boss):
    H, _ = boss
    for path, wrong in (("pin/remove", {"current_pin": "9999"}),
                        ("pattern/remove", {"current_pattern": "8765"}),
                        ("totp/disable", {"code": "000000"}),
                        ("totp/recovery", {"code": "000000"})):
        assert client.post(f"/api/v1/auth/{path}", headers=H).status_code == 422, path
        assert client.post(f"/api/v1/auth/{path}", json=wrong, headers=H).status_code == 403, path
    # Las rutas antiguas, que no pedían nada, ya no existen.
    for path in ("pin", "pattern", "totp"):
        assert client.delete(f"/api/v1/auth/{path}", headers=H).status_code in (404, 405), path
    me = _me(client, H)
    assert me["has_pin"] and me["has_pattern"] and me["has_totp"]
    assert me["totp_recovery_remaining"] == 8


def test_current_credential_removes_it(client, boss):
    H, setup = boss
    assert client.post("/api/v1/auth/pin/remove", json={"current_pin": "1234"}, headers=H).status_code == 200
    assert client.post("/api/v1/auth/pattern/remove", json={"current_pattern": "01258"}, headers=H).status_code == 200
    new = client.post("/api/v1/auth/totp/recovery", json={"code": _code(setup["secret"])}, headers=H).json()
    assert len(new["recovery_codes"]) == 8
    # Las claves viejas mueren al regenerar; una nueva sirve si se perdió el móvil.
    assert client.post("/api/v1/auth/totp/disable", json={"code": setup["recovery_codes"][0]},
                       headers=H).status_code == 403
    assert client.post("/api/v1/auth/totp/disable", json={"code": new["recovery_codes"][0]},
                       headers=H).status_code == 200
    me = _me(client, H)
    assert not (me["has_pin"] or me["has_pattern"] or me["has_totp"])


def test_guessing_the_current_credential_locks_the_account(client, boss, monkeypatch):
    H, _ = boss
    monkeypatch.setattr(settings, "lockout_enabled", True)
    for _i in range(settings.auth_max_failed_attempts):
        assert client.post("/api/v1/auth/pin/remove", json={"current_pin": "0000"}, headers=H).status_code == 403
    # Bloqueada: ni con el PIN bueno.
    assert client.post("/api/v1/auth/pin/remove", json={"current_pin": "1234"}, headers=H).status_code == 429
    assert _db().query(AuditLog).filter(AuditLog.action == "auth.reauth_failed").count() == \
        settings.auth_max_failed_attempts


def test_password_change_closes_the_other_sessions(client):
    _register(client, "boss")
    mine, stolen = _auth(_token(client, "boss")), _auth(_token(client, "boss"))
    bad = client.post("/api/v1/auth/password", json={"current_password": "no-es", "password": "nueva-clave"}, headers=mine)
    assert bad.status_code == 403 and client.get("/api/v1/auth/me", headers=stolen).status_code == 200

    r = client.post("/api/v1/auth/password", json={"current_password": "secret123", "password": "nueva-clave"}, headers=mine)
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=stolen).status_code == 401
    assert client.post("/api/v1/auth/unlock", json={"pin": "1234"}, headers=stolen).status_code == 401
    # Quien hizo el cambio sigue dentro con el token nuevo.
    assert client.get("/api/v1/auth/me", headers=_auth(r.json()["access_token"])).status_code == 200
    assert client.get("/api/v1/auth/me", headers=_auth(_token(client, "boss", "nueva-clave"))).status_code == 200


def test_password_change_invalidates_a_login_in_progress(client, boss):
    H, _ = boss
    ch = client.post("/api/v1/auth/login", data={"username": "boss", "password": "secret123", "pin": "1234"}).json()["challenge_token"]
    client.post("/api/v1/auth/password", json={"current_password": "secret123", "password": "nueva-clave"}, headers=H)
    assert client.post("/api/v1/auth/login/pattern", json={"challenge_token": ch, "pattern": "01258"}).status_code == 401


def test_admin_password_reset_closes_that_users_sessions(client):
    _register(client, "boss"); own = _token(client, "boss")
    _create_user(client, own, "alice")
    alice = _auth(_token(client, "alice"))
    client.post(f"/api/v1/users/{_id_of(client, own, 'alice')}/password", json={"password": "otra-clave"}, headers=_auth(own))
    assert client.get("/api/v1/auth/me", headers=alice).status_code == 401
    assert client.get("/api/v1/auth/me", headers=_auth(own)).status_code == 200


def test_sessions_from_before_the_update_still_work(client):
    """Tokens sin ``tv`` y filas sin valor en la columna nueva."""
    from app.core.security import _sign
    _register(client, "boss")
    old = _sign({"sub": "boss", "exp": int(time.time()) + 600})
    assert client.get("/api/v1/auth/me", headers=_auth(old)).status_code == 200
    db = _db(); user = db.query(User).one(); user.token_version = 3; db.commit()
    assert client.get("/api/v1/auth/me", headers=_auth(old)).status_code == 401
    assert client.get("/api/v1/auth/me", headers=_auth(create_access_token("boss", version=3))).status_code == 200


def test_open_panel_closes_after_password_change(client, monkeypatch):
    from app.api.v1 import realtime
    from starlette.websockets import WebSocketDisconnect
    monkeypatch.setattr(realtime, "RECHECK_SECONDS", 0.05)
    _register(client, "boss"); tok = _token(client, "boss")
    with client.websocket_connect(f"/api/v1/ws?token={tok}") as ws:
        ws.receive_json()
        client.post("/api/v1/auth/password", json={"current_password": "secret123", "password": "nueva-clave"}, headers=_auth(tok))
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
    assert e.value.code == 4401
