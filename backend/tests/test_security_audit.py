"""Regresión de la auditoría de seguridad: cada test reproduce un ataque real
que funcionaba antes del arreglo."""
import asyncio
import json
from types import SimpleNamespace

import app.core.mqtt_client as mqtt_module
import pytest
from app.core.config import settings
from app.core.security import create_step_token, hash_password
from app.models.audit import AuditLog
from app.models.circuit import Circuit
from app.models.lightpoint import LightPoint
from app.models.role import Role
from app.models.user import User
from app.services import device_registry, role_store, totp

from tests.test_auth_api import (  # noqa: F401 — `client` es un fixture
    _auth, _create_user, _id_of, _register, _setup_two_projects, _token, client,
)


@pytest.fixture(autouse=True)
def _default_ranks():
    """El catálogo de rangos es global al proceso: cada test parte de fábrica."""
    from app.services import ranks

    def reset():
        ranks.RANKS.clear()
        ranks.RANKS.update({r: dict(d, permissions=set(d["permissions"]))
                            for r, d in ranks.DEFAULT_RANKS.items()})
        ranks.RANK_ORDER[:] = ranks.BUILTIN_RANK_ORDER
    reset()
    yield
    reset()


def _db():
    from app.core.database import get_db
    from app.main import app
    return next(app.dependency_overrides[get_db]())


def _assign(client, own, username, *project_ids):
    client.post("/api/v1/projects/assign-user",
                json={"user_id": _id_of(client, own, username), "project_ids": list(project_ids)},
                headers=_auth(own))


def _director(client, own, username, *project_ids):
    _create_user(client, own, username, rank="admin_proyecto")
    _assign(client, own, username, *project_ids)
    return _token(client, username)


# --- Sesión: el reto intermedio del login no es una sesión -------------------
def test_login_challenge_token_is_not_a_session(client):
    """Con solo la contraseña se obtenía un reto de 90 s que servía como sesión
    completa: permitía borrar el patrón y el 2FA sin conocerlos."""
    _register(client, "boss")
    db = _db()
    user = db.query(User).filter(User.username == "boss").one()
    user.pattern_hash = hash_password("01258")
    user.totp_secret, user.totp_enabled = totp.generate_secret(), True
    db.commit()

    step1 = client.post("/api/v1/auth/login",
                        data={"username": "boss", "password": "secret123"}).json()
    assert step1["access_token"] is None
    challenge = step1["challenge_token"]

    assert client.get("/api/v1/auth/me", headers=_auth(challenge)).status_code == 401
    assert client.delete("/api/v1/auth/totp", headers=_auth(challenge)).status_code == 401
    assert client.delete("/api/v1/auth/pattern", headers=_auth(challenge)).status_code == 401
    # El flujo legítimo sigue avanzando con ese mismo reto.
    step2 = client.post("/api/v1/auth/login/pattern",
                        json={"challenge_token": challenge, "pattern": "01258"})
    assert step2.status_code == 200 and step2.json()["next_step"] == "totp"


def test_login_challenge_token_rejected_by_websocket(client):
    from starlette.websockets import WebSocketDisconnect
    _register(client, "boss")
    challenge = create_step_token("boss", step=1)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/api/v1/ws?token={challenge}") as ws:
            ws.receive_json()


def test_open_panel_is_revalidated_and_frees_its_db_connection(client, monkeypatch):
    """Un panel abierto retenía una conexión de BD (con 16 se colgaba la API) y
    seguía recibiendo datos aunque se desactivara al usuario."""
    from app.api.v1 import realtime
    from starlette.websockets import WebSocketDisconnect
    monkeypatch.setattr(realtime, "RECHECK_SECONDS", 0.05)
    closed = []
    real_close = realtime.Session.close
    monkeypatch.setattr(realtime.Session, "close", lambda self: (closed.append(1), real_close(self))[1])
    _register(client, "boss"); own = _token(client, "boss")
    _create_user(client, own, "exempleado", rank="operador"); ex = _token(client, "exempleado")
    closed.clear()
    with client.websocket_connect(f"/api/v1/ws?token={ex}") as ws:
        assert ws.receive_json()["type"] == "snapshot"
        assert closed, "la conexión de BD sigue retenida con el panel abierto"
        db = _db(); db.query(User).filter(User.username == "exempleado").one().is_active = False; db.commit()
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
    assert e.value.code == 4401


@pytest.mark.parametrize("bad", ["a.b.c", "x.y.z===", "é.é.é", "..", "a.b.AAAAA"])
def test_malformed_token_is_401_not_500(client, bad):
    from app.core.security import TokenError, decode_access_token
    with pytest.raises(TokenError):
        decode_access_token(bad)


# --- Escalada de privilegios --------------------------------------------------
def _rrhh_role(client, own):
    """Rango a medida que gestiona usuarios pero no opera el alumbrado."""
    role_store.seed_default_roles(_db())
    r = client.post("/api/v1/roles", json={
        "id": "rrhh", "label": "RRHH", "level": 3,
        "permissions": ["cabinet:read", "user:view", "user:manage"]}, headers=_auth(own))
    assert r.status_code == 201, r.text


def test_cannot_grant_permissions_you_lack_nor_edit_peers(client):
    _register(client, "owner"); own = _token(client, "owner")
    _rrhh_role(client, own)
    _create_user(client, own, "hector", rank="rrhh")
    _create_user(client, own, "dire", rank="admin_proyecto")
    _create_user(client, own, "peon", rank="operador")
    hr = _token(client, "hector")
    grant = {"extra_permissions": ["role:manage", "cabinet:manage"], "denied_permissions": []}

    # A uno mismo, a un superior y a un subordinado con permisos que no tienes.
    for who in ("hector", "dire", "peon"):
        uid = _id_of(client, own, who)
        r = client.post(f"/api/v1/users/{uid}/permissions", json=grant, headers=_auth(hr))
        assert r.status_code == 403, who
    # Lo que sí tiene puede delegarlo hacia abajo.
    ok = client.post(f"/api/v1/users/{_id_of(client, own, 'peon')}/permissions",
                     json={"extra_permissions": ["user:view"], "denied_permissions": []},
                     headers=_auth(hr))
    assert ok.status_code == 200
    # El owner conserva todo.
    assert client.post(f"/api/v1/users/{_id_of(client, own, 'peon')}/permissions",
                       json=grant, headers=_auth(own)).status_code == 200


def test_cannot_promote_yourself_or_edit_superior_profile(client):
    _register(client, "owner"); own = _token(client, "owner")
    _rrhh_role(client, own)
    _create_user(client, own, "hector", rank="rrhh")
    _create_user(client, own, "dire", rank="admin_proyecto")
    hr = _token(client, "hector")
    r = client.patch(f"/api/v1/users/{_id_of(client, own, 'dire')}/profile",
                     json={"national_id": "X"}, headers=_auth(hr))
    assert r.status_code == 403
    assert client.post(f"/api/v1/users/{_id_of(client, own, 'dire')}/promote",
                       headers=_auth(hr)).status_code == 403
    # Editar la ficha propia sigue permitido.
    assert client.patch(f"/api/v1/users/{_id_of(client, own, 'hector')}/profile",
                        json={"phone": "600"}, headers=_auth(hr)).status_code == 200


def test_restart_keeps_permissions_the_admin_removed(client):
    """El backfill de data:transfer devolvía en cada arranque cualquier permiso
    que el admin hubiera quitado a un rango de serie."""
    db = _db()
    role_store.seed_default_roles(db)
    ing = db.get(Role, "ingeniero")
    ing.permissions = ["cabinet:read"]
    db.commit()
    role_store.seed_default_roles(db)
    assert db.get(Role, "ingeniero").permissions == ["cabinet:read"]


def test_upgrade_adds_data_transfer_once(client):
    """BD anterior al permiso: se añade una vez, sin resucitar lo retirado, y si
    el admin lo quita después no vuelve."""
    db = _db()
    db.add(Role(id="ingeniero", level=4, label="Ingeniero", description="",
                permissions=["cabinet:read", "cabinet:manage"], is_builtin=True, is_owner=False))
    db.commit()
    role_store.seed_default_roles(db)
    assert set(db.get(Role, "ingeniero").permissions) == {
        "cabinet:read", "cabinet:manage", "data:transfer"}
    role_store.update_role(db, db.get(Role, "ingeniero"), label=None, description=None,
                           permissions=["cabinet:read"], level=None, actor_username="owner")
    role_store.seed_default_roles(db)
    assert db.get(Role, "ingeniero").permissions == ["cabinet:read"]


# --- Aislamiento entre ciudades ----------------------------------------------
def test_audit_log_is_scoped_to_the_directors_city(client):
    own, mad, bcn = _setup_two_projects(client)
    ana = _director(client, own, "ana", mad)
    berta = _director(client, own, "berta", bcn)
    client.post("/api/v1/cabinets/CAB-BCN/relay", json={"state": "off"}, headers=_auth(berta))
    client.post("/api/v1/cabinets/CAB-MAD/relay", json={"state": "off"}, headers=_auth(ana))
    client.post("/api/v1/cabinets/CAB-MAD/dim", json={"level": 40}, headers=_auth(own))

    seen = client.get("/api/v1/audit?limit=500", headers=_auth(ana)).json()
    assert not [e for e in seen if e["username"] == "berta" or e["target"] in ("CAB-BCN", "berta")]
    # Lo suyo sí, también si lo hizo el owner sobre uno de sus cuadros.
    assert any(e["username"] == "ana" and e["target"] == "CAB-MAD" for e in seen)
    assert any(e["username"] == "owner" and e["target"] == "CAB-MAD" for e in seen)

    sec = client.get("/api/v1/audit/security", headers=_auth(ana)).json()
    assert sec and all(e["username"] == "ana" for e in sec)
    assert any(e["username"] == "berta" for e in
               client.get("/api/v1/audit?limit=500", headers=_auth(own)).json())


def test_shared_user_does_not_leak_the_other_city(client):
    """Un ingeniero de dos ciudades no convierte a Madrid en espía de Barcelona."""
    own, mad, bcn = _setup_two_projects(client)
    ana = _director(client, own, "ana", mad)
    _create_user(client, own, "inge", rank="ingeniero"); _assign(client, own, "inge", mad, bcn)
    inge = _token(client, "inge")
    client.post("/api/v1/cabinets/CAB-BCN/relay", json={"state": "off"}, headers=_auth(inge))
    client.post("/api/v1/circuits", json={"cabinet_code": "CAB-BCN", "number": 7}, headers=_auth(inge))
    targets = [e["target"] for e in
               client.get("/api/v1/audit?limit=500", headers=_auth(ana)).json()]
    assert not [t for t in targets if (t or "").startswith("CAB-BCN")]


def test_emergency_detail_hides_the_other_citys_cabinets(client):
    own, mad, bcn = _setup_two_projects(client)
    ana = _director(client, own, "ana", mad)
    _create_user(client, own, "inge", rank="ingeniero"); _assign(client, own, "inge", mad, bcn)
    inge = _token(client, "inge")
    client.post("/api/v1/emergency/all-on", headers=_auth(inge))
    rows = client.get("/api/v1/audit?action=emergency.all_on", headers=_auth(ana)).json()
    assert [r["detail"]["cabinets"] for r in rows] == [["CAB-MAD"]]


def test_lightpoint_cannot_hang_from_another_citys_circuit(client):
    own, mad, bcn = _setup_two_projects(client)
    ana = _director(client, own, "ana", mad)
    db = _db()
    foreign = Circuit(cabinet_code="CAB-BCN", number=1, expected_power_w=500.0)
    mine = Circuit(cabinet_code="CAB-MAD", number=1)
    db.add_all([foreign, mine]); db.commit()

    bad = client.post("/api/v1/lightpoints", json={
        "cabinet_code": "CAB-MAD", "circuit_id": foreign.id, "number": 1, "power_w": 9999},
        headers=_auth(ana))
    assert bad.status_code == 422
    good = client.post("/api/v1/lightpoints", json={
        "cabinet_code": "CAB-MAD", "circuit_id": mine.id, "number": 1, "power_w": 80},
        headers=_auth(ana))
    assert good.status_code == 201
    assert client.patch(f"/api/v1/lightpoints/{good.json()['id']}",
                        json={"circuit_id": foreign.id}, headers=_auth(ana)).status_code == 422
    db.expire_all()
    assert db.get(Circuit, foreign.id).expected_power_w == 500.0


# --- Defensa de red -----------------------------------------------------------
def test_director_cannot_toggle_siege_through_the_banlist(client):
    """El modo asedio es solo del owner, pero se guardaba como una 'IP' especial
    que cualquier gestor de usuarios podía borrar o crear."""
    own, mad, _ = _setup_two_projects(client)
    ana = _director(client, own, "ana", mad)
    for ip in ("__siege__", "wl:1.2.3.4", "no-es-una-ip"):
        assert client.post("/api/v1/security/bans", json={"ip": ip},
                           headers=_auth(ana)).status_code == 422
    for ip in ("__siege__", "wl:1.2.3.4"):
        assert client.delete(f"/api/v1/security/bans/{ip}", headers=_auth(ana)).status_code == 422
    assert client.get("/api/v1/security/siege", headers=_auth(own)).json()["on"] is False
    assert client.post("/api/v1/security/bans", json={"ip": "203.0.113.7"},
                       headers=_auth(ana)).status_code == 201


def _req(peer, xff=None):
    headers = {"x-forwarded-for": xff} if xff else {}
    return SimpleNamespace(headers=headers, client=SimpleNamespace(host=peer))


def test_forwarded_header_only_trusted_from_the_proxy(monkeypatch):
    """Falsificando X-Forwarded-For se esquivaba el baneo por IP y el asedio."""
    from app.services.ip_guard import client_ip
    assert client_ip(_req("203.0.113.9", "10.0.0.1")) == "203.0.113.9"
    assert client_ip(_req("127.0.0.1", "198.51.100.4")) == "198.51.100.4"
    # El cliente antepone una IP falsa; el proxy añade la real al final.
    assert client_ip(_req("127.0.0.1", "1.1.1.1, 198.51.100.4")) == "198.51.100.4"
    monkeypatch.setattr(settings, "trusted_proxies", ["172.18.0.0/16"])
    assert client_ip(_req("172.18.0.5", "198.51.100.4")) == "198.51.100.4"
    assert client_ip(_req("127.0.0.1", "198.51.100.4")) == "127.0.0.1"


# --- MQTT ----------------------------------------------------------------------
@pytest.mark.parametrize("code", ["CAB/../X", "CAB-001/cmd/relay", "#", "+x", "A\u0000B"])
def test_cabinet_code_cannot_inject_mqtt_topics(client, code):
    _register(client, "boss"); boss = _token(client, "boss")
    assert client.post("/api/v1/cabinets/registry", json={"code": code},
                       headers=_auth(boss)).status_code == 422


def _msg(topic, payload):
    return SimpleNamespace(topic=topic, payload=payload)


def test_cabinet_cannot_publish_telemetry_for_another(monkeypatch):
    bus = mqtt_module.MQTTBus()
    got = []

    async def fake_ingest(m):
        got.append(m.cabinet_id)
    monkeypatch.setattr(bus, "ingest", fake_ingest)
    body = {"cabinet_id": "CAB-002", "voltage_v": 230, "current_a": 0,
            "active_power_w": 0, "power_factor": 0}
    asyncio.run(bus._dispatch(_msg("phoenix/cabinets/CAB-001/telemetry", json.dumps(body).encode())))
    assert got == []
    asyncio.run(bus._dispatch(_msg("phoenix/cabinets/CAB-002/telemetry", json.dumps(body).encode())))
    assert got == ["CAB-002"]


@pytest.mark.parametrize("payload", [b"5", b"[]", b"null", b"\x80abc", b'"x"'])
def test_garbage_status_message_does_not_kill_the_listener(payload):
    bus = mqtt_module.MQTTBus()
    asyncio.run(bus._dispatch(_msg("phoenix/cabinets/CAB-001/status", payload)))


def test_strict_mode_rejects_unbound_cabinet_without_serial(client, monkeypatch):
    from contextlib import contextmanager
    monkeypatch.setattr(device_registry, "SessionLocal", contextmanager(lambda: iter([_db()])))
    assert device_registry.allow_telemetry("CAB-X", None, strict=True)[0] is False
    assert device_registry.allow_telemetry("CAB-X", "S-1", strict=True)[0] is False
    assert device_registry.allow_telemetry("CAB-X", None, strict=False)[0] is True


# --- Entradas hostiles ----------------------------------------------------------
def test_restore_validates_values(client):
    _register(client, "boss"); H = _auth(_token(client, "boss"))
    client.post("/api/v1/cabinets/registry", json={"code": "CAB-R"}, headers=H)
    url = "/api/v1/cabinets/CAB-R/restore"
    for body in (
        {"cabinet": {"dimming_mode": "pwned"}},
        {"cabinet": {"street_profile": 7}},
        {"circuits": [{"number": 1, "phase": {"a": 1}}]},
        {"circuits": [{"number": 1}], "lightpoints": [{"number": 1, "circuit_number": 1, "power_w": "mucho"}]},
        {"circuits": [{"number": 1}], "lightpoints": [{"number": 1, "circuit_number": "x"}]},
        {"circuits": [{"number": 1}], "lightpoints": [{"number": 1, "circuit_number": 1, "power_w": -5}]},
    ):
        assert client.post(url, json=body, headers=H).status_code == 422, body
    assert client.get("/api/v1/circuits?cabinet_code=CAB-R", headers=H).json() == []


def test_nan_and_impossible_coordinates_never_reach_the_db(client):
    """Python acepta NaN/Infinity en JSON y en float(): una sola farola así
    dejaba /topology en error 500 para toda la ciudad."""
    _register(client, "boss"); H = _auth(_token(client, "boss"))
    J = {**H, "Content-Type": "application/json"}
    client.post("/api/v1/cabinets/registry", json={"code": "CAB-N"}, headers=H)
    cid = client.post("/api/v1/circuits", json={"cabinet_code": "CAB-N"}, headers=H).json()["id"]
    lp = '{"cabinet_code":"CAB-N","circuit_id":%d,"number":1,"%s":%s}'
    for field, value in (("power_w", "Infinity"), ("power_w", "NaN"), ("latitude", "NaN"),
                         ("latitude", "500"), ("longitude", "-181")):
        r = client.post("/api/v1/lightpoints", content=lp % (cid, field, value), headers=J)
        assert r.status_code == 422, (field, value)
    assert client.post("/api/v1/cabinets/registry", json={"code": "CAB-P", "latitude": 500},
                       headers=H).status_code == 422
    csv = "Nº,CM,W\r\n1,CAB-N,inf\r\n2,CAB-N,nan\r\n3,CAB-N,-4\r\n4,CAB-N,80\r\n"
    r = client.post("/api/v1/lightpoints/import", json={"csv": csv}, headers=H).json()
    assert r["created"] == 1 and len(r["errors"]) == 3
    assert client.get("/api/v1/topology", headers=H).status_code == 200


def test_import_undoes_the_excel_formula_guard(client):
    _register(client, "boss"); H = _auth(_token(client, "boss"))
    client.post("/api/v1/cabinets/registry", json={"code": "CAB-F"}, headers=H)
    client.post("/api/v1/lightpoints/import",
                json={"csv": "Nº,CM,Modelo,Calle\r\n1,CAB-F,'-X2,'t Hof\r\n"}, headers=H)
    p = client.get("/api/v1/lightpoints?cabinet_code=CAB-F", headers=H).json()[0]
    assert p["model"] == "-X2" and p["street"] == "'t Hof"


def test_oversized_body_is_rejected(client):
    _register(client, "boss"); H = _auth(_token(client, "boss"))
    big = "x" * (settings.max_body_mb * 1024 * 1024 + 10)
    assert client.post("/api/v1/lightpoints/import", json={"csv": big}, headers=H).status_code == 413
    # También sin Content-Length (chunked), que es como se esquiva ese control.
    r = client.post("/api/v1/lightpoints/import", content=(b"x" * (1 << 20) for _ in range(settings.max_body_mb + 2)),
                    headers={**H, "Content-Type": "application/json"})
    assert r.status_code == 413


def test_validation_errors_do_not_echo_the_input(client):
    r = client.post("/api/v1/auth/register", json={"username": "ab", "password": "mi-clave"})
    assert r.status_code == 422 and "input" not in r.json()["detail"][0]


def test_bad_date_is_422_not_500(client):
    _register(client, "boss"); H = _auth(_token(client, "boss"))
    client.post("/api/v1/cabinets/registry",
                json={"code": "CAB-S", "latitude": 40.4, "longitude": -3.7}, headers=H)
    assert client.get("/api/v1/cabinets/CAB-S/sun?date=ayer", headers=H).status_code == 422


def test_failed_login_does_not_store_unbounded_text(client):
    client.post("/api/v1/auth/login", data={"username": "u" * 5000, "password": "x"})
    row = _db().query(AuditLog).order_by(AuditLog.id.desc()).first()
    assert len(row.username) <= 64


# --- Despliegue ------------------------------------------------------------------
def test_production_refuses_weak_secret_and_demo_owner(client, monkeypatch):
    from app import main
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "lockout_enabled", True)
    for weak in ("", "corto", main.DEFAULT_JWT_SECRET):
        monkeypatch.setattr(settings, "jwt_secret", weak)
        with pytest.raises(RuntimeError):
            main._check_production_safety()
    monkeypatch.setattr(settings, "jwt_secret", "k" * 48)
    main._check_production_safety()

    db = _db()
    db.add(User(username="phoenix", password_hash=hash_password("phoenix123"), rank="owner"))
    db.commit()
    with pytest.raises(RuntimeError):
        main._check_demo_owner(db)
    db.query(User).one().password_hash = hash_password("otra-clave-larga"); db.commit()
    main._check_demo_owner(db)


def test_csp_only_allows_the_exact_external_scripts(client):
    """Permitir todo unpkg.com deja cargar cualquier paquete npm: anula la CSP."""
    csp = client.get("/health").headers["content-security-policy"]
    script = csp.split("script-src", 1)[1].split(";", 1)[0].split()
    assert "https://unpkg.com" not in script and "https://cdnjs.cloudflare.com" not in script
    assert all(s == "'self'" or s.endswith(".js") for s in script)
    assert "frame-src 'none'" in csp
