from fastapi import APIRouter, Depends
from fastapi import Query as QueryParam
from sqlalchemy import and_, exists, func, or_
from sqlalchemy.orm import Query, Session

from app.core.database import get_db
from app.models.audit import AuditLog
from app.models.cabinet import Cabinet
from app.models.project import Project
from app.models.user import User
from app.schemas.audit import AuditRead
from app.services import ranks, tenancy
from app.services.auth import require_permission

router = APIRouter(prefix="/audit", tags=["audit"])


def _scope(query: Query, db: Session, actor: User) -> Query:
    """Recorta el historial a la ciudad del actor. La auditoría no guarda el
    proyecto, así que se deduce: entra lo hecho SOBRE sus cuadros (lo haga quien
    lo haga) y lo hecho POR su gente, salvo que sea sobre algo de otra ciudad.

    Sin proyectos creados (instalación de una sola ciudad) no hay nada que aislar."""
    ids = tenancy.scoped_project_ids(actor)
    if ids is None or db.query(Project.id).first() is None:
        return query

    def in_scope(user: User) -> bool:
        theirs = set(user.project_ids or []) | ({user.project_id} - {None})
        return bool(theirs & ids) if ids else not theirs

    mine, foreign = [], []
    for user in db.query(User).all():
        (mine if in_scope(user) else foreign).append(user.username)

    # El objetivo es el código del cuadro, o "CÓDIGO/…" para circuitos y farolas.
    on_cabinet = or_(
        AuditLog.target == Cabinet.code,
        func.substr(AuditLog.target, 1, func.length(Cabinet.code) + 1) == Cabinet.code + "/",
    )
    own = Cabinet.project_id.in_(ids) if ids else Cabinet.project_id.is_(None)
    other = or_(Cabinet.project_id.is_(None), Cabinet.project_id.notin_(ids)) if ids \
        else Cabinet.project_id.isnot(None)
    return query.filter(or_(
        exists().where(own, on_cabinet),
        and_(
            AuditLog.username.in_(mine),
            or_(AuditLog.target.is_(None), and_(
                AuditLog.target.notin_(foreign), ~exists().where(other, on_cabinet))),
        ),
    ))


def _read(rows: list[AuditLog], db: Session, actor: User) -> list[AuditRead]:
    """Una emergencia lanzada por alguien que cubre varias ciudades lista los
    cuadros de todas: se dejan solo los visibles para quien consulta."""
    codes = tenancy.cabinet_codes_in_scope(db, actor)
    out = [AuditRead.model_validate(r) for r in rows]
    if codes is None:
        return out
    for entry in out:
        cabinets = (entry.detail or {}).get("cabinets")
        if isinstance(cabinets, list):
            entry.detail = {**entry.detail, "cabinets": [
                c for c in cabinets
                if (c.get("code") if isinstance(c, dict) else c) in codes]}
    return out


@router.get("", response_model=list[AuditRead])
def list_audit(
    limit: int = QueryParam(100, ge=1, le=500),
    username: str | None = None,
    action: str | None = None,
    db: Session = Depends(get_db),
    actor: User = Depends(require_permission(ranks.P_AUDIT_READ)),
):
    query = _scope(db.query(AuditLog), db, actor).order_by(AuditLog.id.desc())
    if username:
        query = query.filter(AuditLog.username == username)
    if action:
        query = query.filter(AuditLog.action == action)
    return _read(query.limit(limit).all(), db, actor)


@router.get("/security", response_model=list[AuditRead])
def list_security(
    limit: int = QueryParam(150, ge=1, le=500),
    db: Session = Depends(get_db),
    actor: User = Depends(require_permission(ranks.P_USER_MANAGE)),
):
    """Security-focused slice of the history: logins (ok/failed), lockouts,
    unlocks and emergency actions. Admin-only — separate from the general feed,
    so admins can audit who tried to get in and when."""
    query = _scope(db.query(AuditLog), db, actor).filter(
        or_(AuditLog.action.like("auth.%"), AuditLog.action.like("emergency.%")))
    return _read(query.order_by(AuditLog.id.desc()).limit(limit).all(), db, actor)
