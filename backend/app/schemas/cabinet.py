from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Modo de regulación y perfil de vía (ver models/cabinet.py + dimming_controller).
DimmingMode = Literal["manual", "schedule", "ai"]
StreetProfile = Literal["arterial", "residential", "crossing"]


# JSON de Python admite NaN/Infinity: guardados, rompen la respuesta de
# /cabinets y /topology para toda la ciudad. Lo mismo el sol con lat=500.
Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]


class CabinetCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = ""
    number: int = 0
    color: str = "#f97316"
    zone: str | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    project_id: int | None = None
    street_profile: StreetProfile = "residential"

    @field_validator("code")
    @classmethod
    def _safe_topic(cls, value: str) -> str:
        # El código forma parte del topic MQTT: con "/", "+" o "#" se podría
        # publicar o escuchar fuera del cuadro.
        if any(ch in "/+#" or not ch.isprintable() for ch in value):
            raise ValueError("el código no puede llevar /, + ni #")
        return value


class CabinetUpdate(BaseModel):
    name: str | None = None
    number: int | None = None
    color: str | None = None
    zone: str | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    project_id: int | None = None  # mover el cuadro a una ciudad/proyecto
    dimming_mode: DimmingMode | None = None
    street_profile: StreetProfile | None = None


class CabinetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    number: int
    color: str
    zone: str | None
    latitude: float | None
    longitude: float | None
    project_id: int | None = None
    dimming_mode: str = "schedule"
    street_profile: str = "residential"
