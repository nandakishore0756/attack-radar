import os
from datetime import datetime, timezone
from typing import Literal

import geoip2.database
from geoip2.errors import AddressNotFoundError
from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress, field_validator


class Sensor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timestamp: datetime
    src_ip: IPvAnyAddress
    src_country: str | None = Field(None, pattern=r"^[A-Z]{2}$")
    dst_port: int = Field(ge=0, le=65535)
    protocol: str = Field(pattern=r"^[a-zA-Z0-9-]{1,16}$")
    attack_type: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9 _-]{0,47}$")
    severity: Literal["low", "medium", "high", "critical"]

    @field_validator("timestamp")
    @classmethod
    def recent(cls, value):
        if (
            value.tzinfo is None
            or not -60
            <= (datetime.now(timezone.utc) - value).total_seconds()
            <= 7 * 86400
        ):
            raise ValueError(
                "timestamp must include timezone and fall in retention window"
            )
        return value


def normalize(item):
    country = item.src_country
    if not country and (path := os.getenv("GEOLITE2_PATH")):
        with geoip2.database.Reader(path) as db:
            try:
                country = db.country(str(item.src_ip)).country.iso_code
            except AddressNotFoundError:
                pass
    return dict(
        source="sensor",
        ts=int(item.timestamp.timestamp()),
        origin=country,
        target=os.getenv("SENSOR_COUNTRY") or None,
        kind="sensor",
        vector=item.attack_type,
        severity=item.severity,
        volume=1,
        port=item.dst_port,
        protocol=item.protocol.upper(),
    )
