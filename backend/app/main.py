"""Phoenix-Light backend entry point.

Bootstraps the MQTT bus, exposes the FastAPI app and mounts the v1 routers.
Run with: `uvicorn app.main:app --reload`.
"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.api.v1 import alarms, audit, auth, cabinets, control, devices, license, projects, realtime, roles, security, tariff, topology, users
from app.core.config import settings
from app.core.database import SessionLocal, get_db, init_db
from app.core.body_limit import BodySizeLimitMiddleware
from app.core.mqtt_client import bus
from app.core.security import verify_password
from app.core.version import APP_VERSION, BUILD_ID
from app.models.user import User
from app.services import ip_guard, role_store
from app.services.seed import seed_demo_admin, seed_demo_cabinets

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("phoenix")


DEFAULT_JWT_SECRET = "dev-secret-change-me"


def _check_production_safety() -> None:
    """Aborta el arranque si quedan defaults inseguros con el modo demo
    apagado. La idea es no estrenar producción con el secreto de ejemplo
    olvidado en ``.env``: una omisión muda que se ha cargado a más de un
    despliegue. Se ejecuta en cada lifespan; con ``demo_mode=true`` (la
    forma por defecto de la demo) no hace nada."""
    if settings.demo_mode:
        return
    problems: list[str] = []
    if settings.jwt_secret == DEFAULT_JWT_SECRET or len(settings.jwt_secret) < 24:
        problems.append(
            "PHOENIX_JWT_SECRET sigue en el valor por defecto o es demasiado corto. "
            "Genera una clave aleatoria larga y exporta PHOENIX_JWT_SECRET."
        )
    if not settings.lockout_enabled:
        problems.append(
            "PHOENIX_LOCKOUT_ENABLED=false con demo apagado: el anti-fuerza"
            "-bruta está desactivado. Actívalo (true) antes de producción."
        )
    if problems:
        raise RuntimeError("Configuración insegura para producción:\n - " + "\n - ".join(problems))


def _check_demo_owner(db: Session) -> None:
    """La cuenta demo sobrevive en la BD al apagar el modo demo, y su contraseña
    es pública (viene en el código y en el arranque)."""
    demo = db.query(User).filter(User.username == settings.demo_admin_username).first()
    if demo and demo.is_active and verify_password(settings.demo_admin_password, demo.password_hash):
        raise RuntimeError(
            f"El usuario de demostración '{demo.username}' conserva su contraseña pública. "
            "Arranca en modo demo, cámbiala (menú de usuario → Mi contraseña) y vuelve a apagar el modo demo."
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    _check_production_safety()
    init_db()
    with SessionLocal() as db:
        if not settings.demo_mode:
            _check_demo_owner(db)
        # Seed the editable role catalogue on first boot, then hydrate the
        # in-memory RANKS view from the table. Runs in every mode (not just
        # demo) so the editor has something to show out of the box.
        role_store.seed_default_roles(db)
        if settings.demo_mode:
            seed_demo_admin(db, settings.demo_admin_username, settings.demo_admin_password)
            seed_demo_cabinets(db)
        # Zona horaria de display: "auto" → deducir de la ubicación de los
        # cuadros (Canarias vs península); si no, usar la configurada.
        from app.core import tz as _tz
        if settings.display_timezone == "auto":
            from sqlalchemy import func as _f
            from app.models.cabinet import Cabinet
            row = db.query(_f.avg(Cabinet.latitude), _f.avg(Cabinet.longitude)).first()
            lat, lon = (row or (None, None))
            _tz.set_display_tz(_tz.tz_from_coords(lat, lon))
            logger.info("Zona horaria de display (auto) → %s (centro lat=%s lon=%s)",
                        _tz.display_tz(), lat, lon)
        else:
            _tz.set_display_tz(settings.display_timezone)
    await bus.start()
    yield
    await bus.stop()


# Health and the static UI are exempt so a banned admin can still reach the
# panel when the ban lapses.
_IP_GUARD_EXEMPT_PREFIXES = ("/health", "/ui/")


async def ip_guard_dependency(
    request: Request, db: Session = Depends(get_db),
) -> None:
    """Per-HTTP-router gate: blocks any request from an IP on the banlist (or
    any IP that isn't whitelisted while siege mode is on). Applied at router
    level (not global) so WebSocket routes — which don't get a Request — keep
    working. WS endpoints check the IP guard manually if they need to."""
    if request.url.path.startswith(_IP_GUARD_EXEMPT_PREFIXES):
        return
    ip = ip_guard.client_ip(request)
    try:
        blocked, reason = ip_guard.check_blocked(db, ip)
    except OperationalError:
        # First boot before init_db() finished — fail open.
        return
    if blocked:
        raise HTTPException(status_code=403, detail=f"Acceso bloqueado: {reason}")


app = FastAPI(title=settings.app_name, version=APP_VERSION, lifespan=lifespan)
_HTTP_GUARD = [Depends(ip_guard_dependency)]

app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_mb * 1024 * 1024)

# Open CORS by default so integrator dashboards (ETRA/SICE Smart City portals)
# can call the API from a browser. Tighten via PHOENIX_CORS_ORIGINS in prod.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Content Security Policy: el frontend YA no tiene <script> inline (el JS vive
# en app.js), así que script-src puede ir estricto y bloquear cualquier
# inyección. Recursos por origen (Leaflet desde unpkg, QR para 2FA desde
# cdnjs, fuentes desde Google, tiles desde CARTO/OSM/ArcGIS, geocoder
# Nominatim). style-src queda con 'unsafe-inline' porque el panel usa
# style="..." y CSS inyectado por JS en cientos de sitios — meterlo en
# strict ahora rompe el render sin ganar mucho frente al XSS (el vector real
# es script, no style). Eso queda como pulido a futuro.
_CSP = (
    "default-src 'self'; "
    # Ficheros exactos, no el dominio: unpkg/cdnjs sirven cualquier paquete, así
    # que permitir el host entero deja a un atacante cargar el suyo.
    "script-src 'self' https://unpkg.com/leaflet@1.9.4/dist/leaflet.js "
    "https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js; "
    "style-src 'self' 'unsafe-inline' https://unpkg.com https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data: https://*.basemaps.cartocdn.com https://*.tile.openstreetmap.org "
    "https://server.arcgisonline.com https://unpkg.com; "
    "connect-src 'self' ws: wss: https://nominatim.openstreetmap.org; "
    "frame-src 'none'; "
    "frame-ancestors 'self'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "object-src 'none'"
)


@app.middleware("http")
async def _security_headers(request, call_next):
    """Cabeceras de seguridad seguras (no rompen el render). CSP estricta para
    script-src (bloquea XSS reflejado/almacenado) y permisiva para style-src
    por el uso histórico de `style="..."` en el panel."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Content-Security-Policy", _CSP)
    return response


@app.exception_handler(RequestValidationError)
async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    """Errores 422 sin devolver el dato recibido: podía ser una contraseña, y un
    Infinity en él convertía el 422 en un 500."""
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": list(e["loc"]), "msg": e["msg"].removeprefix("Value error, "), "type": e["type"]}
        for e in exc.errors()]})


app.include_router(auth.router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
app.include_router(users.router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
app.include_router(roles.router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
app.include_router(projects.router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
app.include_router(audit.router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
app.include_router(security.router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
app.include_router(cabinets.router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
app.include_router(topology.router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
app.include_router(devices.router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
app.include_router(alarms.router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
app.include_router(control.router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
app.include_router(control.emergency_router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
app.include_router(tariff.router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
app.include_router(license.router, prefix=settings.api_v1_prefix, dependencies=_HTTP_GUARD)
# realtime carries WebSocket endpoints — they don't get a Request, so the
# guard is skipped for them. WS connections still go through auth.
app.include_router(realtime.router, prefix=settings.api_v1_prefix)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": settings.app_name,
            "version": APP_VERSION, "build": BUILD_ID}


# Serve the Phoenix Light web panel (single-page app) if present.
_frontend_dir = Path(__file__).resolve().parents[2] / "frontend"
if _frontend_dir.exists():
    app.mount("/ui", StaticFiles(directory=str(_frontend_dir), html=True), name="ui")

    @app.get("/")
    async def root() -> RedirectResponse:
        return RedirectResponse(url="/ui/")
