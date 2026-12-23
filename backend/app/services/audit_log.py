"""Append-only audit/history recording helper."""
from sqlalchemy.orm import Session

from app.models.audit import AuditLog


def record(
    db: Session,
    *,
    username: str,
    action: str,
    target: str | None = None,
    detail: dict | None = None,
) -> None:
    # El usuario de un login fallido lo escribe cualquiera, sin autenticarse:
    # se recorta al ancho de la columna para que no pueda inflar la tabla.
    db.add(AuditLog(username=username[:64], action=action,
                    target=target[:64] if target else target, detail=detail))
    db.commit()
