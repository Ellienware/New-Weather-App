from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Coordinates:

    latitude: float
    longitude: float

    def __post_init__(self) -> None:
        for value in (self.latitude, self.longitude):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError("coordinates must be finite numbers")
        if not (-90 <= self.latitude <= 90 and -180 <= self.longitude <= 180):
            raise ValueError("coordinates out of range")

    @classmethod
    def approximate(cls, latitude: float, longitude: float, decimals: int = 2) -> Coordinates:
        """Validated and rounded. Raises ValueError for anything that isn't a position."""
        exact = cls(latitude, longitude)  # validates
        return cls(round(exact.latitude, decimals), round(exact.longitude, decimals))


@dataclass(frozen=True)
class Place:
    name: str
    country: str
    latitude: float
    longitude: float
    admin1: str = "" 

    @property
    def label(self) -> str:

        return f"{self.name}, {self.country}".rstrip(", ")

    @property
    def region(self) -> str:
      
        parts = [self.admin1 if self.admin1 != self.name else "", self.country]
        return ", ".join(p for p in parts if p)

    @property
    def full_label(self) -> str:

        return ", ".join(p for p in (self.name, self.region) if p)

    @property
    def key(self) -> str:
        return f"{self.latitude:.2f},{self.longitude:.2f}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "admin1": self.admin1,
            "country": self.country,
            "latitude": self.latitude,
            "longitude": self.longitude,
        }

    @classmethod
    def from_dict(cls, data: Any) -> Place | None:
      
        if not isinstance(data, dict):
            return None
        name, lat, lon = data.get("name"), data.get("latitude"), data.get("longitude")
        if not isinstance(name, str) or not name.strip():
            return None
        if isinstance(lat, bool) or isinstance(lon, bool): 
            return None
        if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
            return None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return None
        country, admin1 = data.get("country", ""), data.get("admin1", "")
        return cls(
            name=name.strip(),
            country=country if isinstance(country, str) else "",
            latitude=float(lat),
            longitude=float(lon),
            admin1=admin1 if isinstance(admin1, str) else "",
        )
