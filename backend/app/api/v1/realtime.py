"""WebSocket endpoint that pushes live cabinet snapshots to the web panel.

Auth is via a `token` query parameter (the JWT). On connect the client gets the
current snapshot, then a fresh one whenever the bus state changes. Snapshots
carry live fields only; the panel merges them onto the metadata it already
fetched over REST.

R2 hardening: además de validar la firma del token, cargamos el usuario,
comprobamos que sigue activo y que tiene ``cabinet:read``, y filtramos el
snapshot al proyecto del usuario — antes un token válido de un usuario
desactivado o sin permisos seguía abriendo el WS, y owners y no-owners
veían el mismo snapshot global.
"""
import asyncio
import time

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.mqtt_client import bus
from app.core.security import TokenError, decode_session_token
from app.models.user import User
from app.services import ranks, tenancy

router = APIRouter(tags=["realtime"])

# Cada cuánto se revalida un panel abierto (sesión, usuario activo y ciudades).
RECHECK_SECONDS = 60


class _Denied(Exception):
    def __init__(self, code: int) -> None:
        self.code = code


def _authorize(db: Session, token: str) -> set[str] | None:
    """Cuadros visibles para el token (``None`` = todos) o ``_Denied``."""
    try:
        payload = decode_session_token(token)
    except TokenError:
        raise _Denied(4401)
    try:
        user = db.query(User).filter(User.username == payload.get("sub")).first()
        if user is None or not user.is_active:
            raise _Denied(4401)
        if not ranks.has_permission(user, ranks.P_CABINET_READ):
            raise _Denied(4403)
        return tenancy.cabinet_codes_in_scope(db, user, None)
    finally:
        # Devuelve la conexión al pool: retenerla mientras el panel está abierto
        # agota el pool (15) y deja colgada toda la API.
        db.close()


def _filtered(snapshot: list[dict], visible_codes: set[str] | None) -> list[dict]:
    """Recorta el snapshot a los cuadros que el usuario tiene permitido ver.
    ``None`` = sin filtro (owner)."""
    if visible_codes is None:
        return snapshot
    return [c for c in snapshot if c.get("cabinet_id") in visible_codes]


@router.websocket("/ws")
async def live_updates(
    websocket: WebSocket,
    token: str = "",
    db: Session = Depends(get_db),
) -> None:
    try:
        visible = _authorize(db, token)
    except _Denied as denied:
        await websocket.close(code=denied.code)
        return
    checked_at = time.monotonic()

    await websocket.accept()
    queue = bus.subscribe()
    try:
        await websocket.send_json({"type": "snapshot", "cabinets": _filtered(bus.snapshot(), visible)})
        while True:
            try:
                snapshot = await asyncio.wait_for(queue.get(), timeout=RECHECK_SECONDS)
            except asyncio.TimeoutError:
                snapshot = None
            if time.monotonic() - checked_at >= RECHECK_SECONDS:
                visible = _authorize(db, token)
                checked_at = time.monotonic()
            if snapshot is not None:
                await websocket.send_json({"type": "snapshot", "cabinets": _filtered(snapshot, visible)})
    except WebSocketDisconnect:
        pass
    except _Denied as denied:
        await websocket.close(code=denied.code)
    finally:
        bus.unsubscribe(queue)
