from datetime import datetime, timezone

from fastapi import APIRouter, Cookie, Depends, Form, HTTPException, Request, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    TokenError,
    create_step_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.user import (
    LoginStep1Result,
    LoginStep2,
    LoginStep3,
    PasswordSet,
    PatternRemove,
    PatternSet,
    PinRemove,
    PinSet,
    Token,
    TotpConfirm,
    TotpSetupResult,
    TotpVerify,
    Unlock,
    UserCreate,
    UserDetail,
    UserRead,
)
from app.services import audit_log, auth_guard, device_guard, ip_guard, ranks, totp
from app.services.auth import (
    close_sessions, get_current_user, issue_session, user_detail, user_for_token,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(body: UserCreate, db: Session = Depends(get_db)) -> User:
    """Bootstrap only. Self-registration is allowed *only* to create the very
    first owner account on an empty system. After that, accounts are created by
    an administrator from the Users section."""
    if db.query(User).count() > 0:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "El registro está deshabilitado. Pide acceso a un administrador.",
        )
    user = User(
        username=body.username,
        email=body.email,
        password_hash=hash_password(body.password),
        rank=ranks.BOOTSTRAP_RANK,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    audit_log.record(db, username=user.username, action="auth.bootstrap", detail={"rank": user.rank})
    return user


_STEP1_TTL_SECONDS = 90


def _issue_login_token(db, user, response, phoenix_device, ua, ip, step):
    """Paso final del login (compartido por las 3 ventanas): registra el
    dispositivo, pone la cookie, audita el éxito y devuelve el JWT."""
    device_id, is_new = device_guard.touch_device(
        db, user_id=user.id, username=user.username,
        device_id=phoenix_device, user_agent=ua, ip=ip,
    )
    # Sello del último acceso REAL (no el paso 1): se refleja en la ficha.
    user.last_login_at = datetime.now(timezone.utc)
    user.last_login_ip = ip or ""
    response.set_cookie(
        settings.device_cookie_name, device_id,
        max_age=settings.device_cookie_max_age_days * 86400,
        httponly=True, samesite="lax",
    )
    detail = {"step": step, "ip": ip}
    if is_new:
        detail["new_device"] = True
    auth_guard.register_success(db, user, action="auth.login", detail=detail)
    return LoginStep1Result(
        step=int(step) if str(step).isdigit() else 9,
        rank=user.rank, access_token=issue_session(user),
    )


@router.post("/login", response_model=LoginStep1Result)
def login(
    request: Request,
    response: Response,
    username: str = Form(...),
    password: str = Form(...),
    pin: str | None = Form(default=None),
    phoenix_device: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> LoginStep1Result:
    """Step 1 of the login flow: username + password + PIN (Hydra-style).

    Returns a short-lived ``challenge_token`` (90 s) when the user has a
    pattern configured — the caller must POST it back to ``/login/pattern``
    with the pattern to obtain the real access token. If the user has no
    pattern yet, the full access token is returned here so they can sign in,
    configure their pattern from inside, and rotate next time.
    """
    ip = ip_guard.client_ip(request)
    ua = request.headers.get("user-agent")
    # Búsqueda case-insensitive: "pepe" / "Pepe" / "PEPE" son el mismo usuario.
    user = db.query(User).filter(func.lower(User.username) == (username or "").lower()).first()
    if user and auth_guard.is_locked(user):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Cuenta bloqueada temporalmente. Inténtalo de nuevo en "
            f"{auth_guard.lock_remaining_minutes(user)} min.",
        )
    if not user or not verify_password(password, user.password_hash):
        if user:
            auth_guard.register_failure(db, user, action="auth.login_failed",
                                        target="password")
        else:
            audit_log.record(
                db, username=username or "?", action="auth.login_failed",
                detail={"reason": "unknown_user", "ip": ip},
            )
        ip_guard.register_failure(db, ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario o contraseña inválidos")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Usuario desactivado")

    # If the account has a PIN configured, demand it on every login. PIN is
    # part of step 1, alongside the password — not a substitute for it.
    if user.pin_hash:
        if not pin or not verify_password(pin, user.pin_hash):
            auth_guard.register_failure(db, user, action="auth.login_failed",
                                        target="pin")
            ip_guard.register_failure(db, ip)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "PIN incorrecto")

    user.last_login_at = datetime.now(timezone.utc)
    ip_guard.register_success(ip)

    # Patrón configurado → ventana 2 (patrón). Si no, pero hay 2FA → ventana 3
    # (totp). Si no hay ninguno → login terminado aquí.
    if user.pattern_hash:
        audit_log.record(db, username=user.username, action="auth.login_step1",
                         detail={"next": "pattern", "ip": ip})
        db.commit()
        return LoginStep1Result(
            step=1, rank=user.rank, next_step="pattern",
            challenge_token=create_step_token(user.username, step=1,
                                              version=user.token_version or 0,
                                              expires_seconds=_STEP1_TTL_SECONDS),
            expires_in=_STEP1_TTL_SECONDS,
        )
    if user.totp_enabled:
        db.commit()
        return LoginStep1Result(
            step=1, rank=user.rank, next_step="totp",
            challenge_token=create_step_token(user.username, step=2,
                                              version=user.token_version or 0,
                                              expires_seconds=_STEP1_TTL_SECONDS),
            expires_in=_STEP1_TTL_SECONDS,
        )
    return _issue_login_token(db, user, response, phoenix_device, ua, ip, step="1")


@router.post("/login/pattern", response_model=LoginStep1Result)
def login_step2(
    body: LoginStep2,
    request: Request,
    response: Response,
    phoenix_device: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> LoginStep1Result:
    """Ventana 2: reto del paso 1 + patrón. Si la cuenta tiene 2FA, devuelve
    un nuevo reto para la ventana 3 (código TOTP); si no, emite el JWT."""
    ip = ip_guard.client_ip(request)
    ua = request.headers.get("user-agent")
    try:
        payload = decode_access_token(body.challenge_token)
    except TokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Reto caducado, vuelve a empezar")
    if payload.get("step") != 1:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token de reto inválido")
    user = user_for_token(db, payload)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario no válido")
    if auth_guard.is_locked(user):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Cuenta bloqueada. Vuelve a empezar en "
            f"{auth_guard.lock_remaining_minutes(user)} min.",
        )
    if not user.pattern_hash or not verify_password(body.pattern, user.pattern_hash):
        auth_guard.register_failure(db, user, action="auth.login_failed",
                                    target="pattern")
        ip_guard.register_failure(db, ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Patrón incorrecto")
    # Patrón correcto. Si hay 2FA → ventana 3; si no, emitir token.
    if user.totp_enabled:
        return LoginStep1Result(
            step=2, rank=user.rank, next_step="totp",
            challenge_token=create_step_token(user.username, step=2,
                                              version=user.token_version or 0,
                                              expires_seconds=_STEP1_TTL_SECONDS),
            expires_in=_STEP1_TTL_SECONDS,
        )
    ip_guard.register_success(ip)
    return _issue_login_token(db, user, response, phoenix_device, ua, ip, step="2")


@router.post("/login/totp", response_model=Token)
def login_step3(
    body: LoginStep3,
    request: Request,
    response: Response,
    phoenix_device: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> Token:
    """Ventana 3: reto (step=2) + código 2FA → JWT."""
    ip = ip_guard.client_ip(request)
    ua = request.headers.get("user-agent")
    try:
        payload = decode_access_token(body.challenge_token)
    except TokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Reto caducado, vuelve a empezar")
    if payload.get("step") != 2:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token de reto inválido")
    user = user_for_token(db, payload)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario no válido")
    if auth_guard.is_locked(user):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Cuenta bloqueada. Vuelve a empezar en "
            f"{auth_guard.lock_remaining_minutes(user)} min.",
        )
    # Acepta el código de 6 dígitos de la app, o una clave de recuperación
    # (que se consume al usarse, para quien perdió el móvil).
    ok = user.totp_enabled and totp.verify(user.totp_secret, body.totp)
    used_recovery = False
    if not ok and user.totp_enabled:
        match = totp.verify_recovery(list(user.totp_recovery or []), body.totp)
        if match:
            user.totp_recovery = [h for h in user.totp_recovery if h != match]  # consumir
            db.add(user)
            ok = used_recovery = True
    if not ok:
        auth_guard.register_failure(db, user, action="auth.login_failed", target="totp")
        ip_guard.register_failure(db, ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Código 2FA o clave de recuperación incorrectos")
    if used_recovery:
        audit_log.record(db, username=user.username, action="auth.totp_recovery_used",
                         detail={"remaining": len(user.totp_recovery or [])})
    ip_guard.register_success(ip)
    res = _issue_login_token(db, user, response, phoenix_device, ua, ip, step="3")
    return Token(access_token=res.access_token, rank=user.rank)


@router.get("/me", response_model=UserDetail)
def me(user: User = Depends(get_current_user)) -> UserDetail:
    return user_detail(user)


def _reject_if_locked(user: User) -> None:
    if auth_guard.is_locked(user):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Demasiados intentos fallidos. Vuelve a probar en "
            f"{auth_guard.lock_remaining_minutes(user)} min.",
        )


def _reauth_failed(db: Session, user: User, target: str, message: str) -> HTTPException:
    """Cuenta el fallo como un intento de login: sin eso, una sesión robada
    podría adivinar el PIN a base de probar. 403 y no 401, porque la sesión es
    válida (con 401 el panel la cerraría por un simple error al teclear)."""
    auth_guard.register_failure(db, user, action="auth.reauth_failed", target=target)
    return HTTPException(status.HTTP_403_FORBIDDEN, message)


def _require_current(
    db: Session, user: User, stored: str | None, current: str | None,
    target: str, message: str,
) -> None:
    """Cambiar o quitar una credencial exige presentar la actual. Solo se omite
    cuando aún no hay ninguna (``stored is None``)."""
    if stored is None:
        return
    _reject_if_locked(user)
    if not current or not verify_password(current, stored):
        raise _reauth_failed(db, user, target, message)


def _require_second_factor(db: Session, user: User, code: str) -> None:
    """Igual, para el 2FA: código de la app o una clave de recuperación."""
    if not user.totp_enabled:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No tienes el 2FA activado")
    _reject_if_locked(user)
    if not (totp.verify(user.totp_secret, code)
            or totp.verify_recovery(list(user.totp_recovery or []), code)):
        raise _reauth_failed(db, user, "totp", "Código 2FA o clave de recuperación incorrectos")


@router.post("/password")
def set_password(
    body: PasswordSet,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Cambia la contraseña propia y cierra todas las sesiones abiertas. Devuelve
    un token nuevo para que siga solo la que hizo el cambio."""
    _require_current(db, user, user.password_hash, body.current_password,
                     "password", "Contraseña actual incorrecta")
    user.password_hash = hash_password(body.password)
    close_sessions(user)
    db.commit()
    audit_log.record(db, username=user.username, action="auth.password_set")
    return {"ok": True, "access_token": issue_session(user)}


@router.post("/totp/setup", response_model=TotpSetupResult)
def totp_setup(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> TotpSetupResult:
    """Genera (o regenera, si aún no está confirmado) el secreto TOTP y
    devuelve el secreto + la URI otpauth para escanear/introducir en la app.
    No activa el 2FA todavía: hace falta confirmar un código en /totp/verify."""
    if user.totp_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "El 2FA ya está activado. Desactívalo primero para regenerarlo.")
    # Reutiliza el secreto pendiente si ya se generó uno (p.ej. el usuario
    # reabrió el modal): así el QR/clave que ya escaneó sigue siendo válido.
    secret = user.totp_secret or totp.generate_secret()
    codes = totp.generate_recovery_codes()
    user.totp_secret = secret
    user.totp_recovery = [totp.hash_code(c) for c in codes]  # guardamos hashes
    db.commit()
    audit_log.record(db, username=user.username, action="auth.totp_setup")
    return TotpSetupResult(
        secret=secret,
        otpauth_uri=totp.provisioning_uri(secret, user.username),
        recovery_codes=codes,  # claro solo aquí; el usuario debe guardarlas
    )


@router.post("/totp/verify")
def totp_verify(
    body: TotpVerify,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Confirma el primer código y activa el 2FA."""
    if not user.totp_secret:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Primero genera el 2FA en /totp/setup")
    if not totp.verify(user.totp_secret, body.code):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Código incorrecto. Revisa la hora del dispositivo.")
    user.totp_enabled = True
    db.commit()
    audit_log.record(db, username=user.username, action="auth.totp_enabled")
    return {"ok": True}


@router.post("/totp/disable")
def totp_disable(
    body: TotpConfirm,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Desactiva el 2FA propio y borra el secreto + las claves de recuperación.
    Pide un código: tener la sesión abierta no basta."""
    _require_second_factor(db, user, body.code)
    user.totp_enabled = False
    user.totp_secret = None
    user.totp_recovery = []
    db.commit()
    audit_log.record(db, username=user.username, action="auth.totp_disabled")
    return {"ok": True}


@router.post("/totp/recovery")
def totp_regenerate_recovery(
    body: TotpConfirm,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Regenera las claves de recuperación (invalida las anteriores) y las
    devuelve en claro una sola vez. Pide un código: cada clave vale por un
    segundo factor, así que sin él esto sería una forma de saltárselo."""
    _require_second_factor(db, user, body.code)
    codes = totp.generate_recovery_codes()
    user.totp_recovery = [totp.hash_code(c) for c in codes]
    db.commit()
    audit_log.record(db, username=user.username, action="auth.totp_recovery_regen")
    return {"recovery_codes": codes}


@router.post("/pin")
def set_pin(
    body: PinSet,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """El propio usuario configura su PIN. Si ya hay uno, pide el actual."""
    _require_current(db, user, user.pin_hash, body.current_pin, "pin", "PIN actual incorrecto")
    user.pin_hash = hash_password(body.pin)
    db.commit()
    audit_log.record(db, username=user.username, action="auth.pin_set")
    return {"ok": True}


@router.post("/pin/remove")
def clear_pin(
    body: PinRemove,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    _require_current(db, user, user.pin_hash, body.current_pin, "pin", "PIN actual incorrecto")
    user.pin_hash = None
    db.commit()
    audit_log.record(db, username=user.username, action="auth.pin_clear")
    return {"ok": True}


@router.post("/pattern")
def set_pattern(
    body: PatternSet,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """El propio usuario configura su patrón. Si ya hay uno, pide el actual."""
    _require_current(db, user, user.pattern_hash, body.current_pattern,
                     "pattern", "Patrón actual incorrecto")
    user.pattern_hash = hash_password(body.pattern)
    db.commit()
    audit_log.record(db, username=user.username, action="auth.pattern_set")
    return {"ok": True}


@router.post("/pattern/remove")
def clear_pattern(
    body: PatternRemove,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    _require_current(db, user, user.pattern_hash, body.current_pattern,
                     "pattern", "Patrón actual incorrecto")
    user.pattern_hash = None
    db.commit()
    audit_log.record(db, username=user.username, action="auth.pattern_clear")
    return {"ok": True}


@router.post("/unlock", response_model=Token)
def unlock(
    body: Unlock,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Token:
    """Re-validar la sesión bloqueada con el PIN o el patrón del propio usuario.
    Devuelve un token nuevo (rotación) — la pantalla bloqueada lo guarda.
    Tras demasiados fallos la cuenta se bloquea y obliga a iniciar sesión."""
    if auth_guard.is_locked(user):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Bloqueado por intentos fallidos. Vuelve a iniciar sesión en "
            f"{auth_guard.lock_remaining_minutes(user)} min.",
        )
    method = None
    if body.pin is not None and user.pin_hash and verify_password(body.pin, user.pin_hash):
        method = "pin"
    elif body.pattern is not None and user.pattern_hash and verify_password(
        body.pattern, user.pattern_hash
    ):
        method = "pattern"
    if method is None:
        auth_guard.register_failure(db, user, action="auth.unlock_failed")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Credencial incorrecta")
    auth_guard.register_success(db, user, action="auth.unlock", detail={"method": method})
    return Token(access_token=issue_session(user), rank=user.rank)


@router.get("/info")
def info() -> dict:
    """Public hint for the login screen. Demo credentials are only revealed
    while demo mode is on (turn it off in production)."""
    from app.core.tz import display_tz
    from app.core.version import APP_VERSION, BUILD_ID
    data = {
        "app": settings.app_name,
        "version": APP_VERSION,
        "build": BUILD_ID,
        "timezone": display_tz(),  # hora civil local del despliegue (reloj del panel)
        "demo_mode": settings.demo_mode,
        "session_idle_minutes": settings.session_idle_minutes,
    }
    if settings.demo_mode:
        from app.services.seed import DEMO_PATTERN, DEMO_PIN
        data["demo_username"] = settings.demo_admin_username
        data["demo_password"] = settings.demo_admin_password
        data["demo_pin"] = DEMO_PIN
        data["demo_pattern"] = DEMO_PATTERN
    return data
