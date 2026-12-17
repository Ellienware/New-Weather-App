from __future__ import annotations

import random
from dataclasses import dataclass
from enum import Enum


class SceneKind(str, Enum):
    CLEAR = "clear"
    PARTLY_CLOUDY = "partly_cloudy"
    OVERCAST = "overcast"
    FOG = "fog"
    DRIZZLE = "drizzle"
    RAIN = "rain"
    STORM = "storm"
    SNOW = "snow"
    NONE = "none"


class Intensity(str, Enum):
    LIGHT = "light"
    MODERATE = "moderate"
    HEAVY = "heavy"


@dataclass(frozen=True)
class Scene:
    kind: SceneKind
    night: bool = False
    intensity: Intensity = Intensity.MODERATE
    sun: bool = False
    moon: bool = False
    stars: bool = False
    clouds: int = 0
    dark_clouds: bool = False
    rain: int = 0 
    snow: int = 0 
    fog: bool = False
    lightning: bool = False
    rain_seconds: float = 1.0

    @property
    def is_empty(self) -> bool:
        return self.kind is SceneKind.NONE



_CODES: dict[int, tuple[SceneKind, Intensity]] = {
    0: (SceneKind.CLEAR, Intensity.LIGHT),
    1: (SceneKind.CLEAR, Intensity.MODERATE),
    2: (SceneKind.PARTLY_CLOUDY, Intensity.MODERATE),
    3: (SceneKind.OVERCAST, Intensity.HEAVY),
    45: (SceneKind.FOG, Intensity.MODERATE),
    48: (SceneKind.FOG, Intensity.HEAVY),
    51: (SceneKind.DRIZZLE, Intensity.LIGHT),
    53: (SceneKind.DRIZZLE, Intensity.MODERATE),
    55: (SceneKind.DRIZZLE, Intensity.HEAVY),
    56: (SceneKind.DRIZZLE, Intensity.LIGHT),
    57: (SceneKind.DRIZZLE, Intensity.HEAVY),
    61: (SceneKind.RAIN, Intensity.LIGHT),
    63: (SceneKind.RAIN, Intensity.MODERATE),
    65: (SceneKind.RAIN, Intensity.HEAVY),
    66: (SceneKind.RAIN, Intensity.LIGHT), 
    67: (SceneKind.RAIN, Intensity.HEAVY),
    71: (SceneKind.SNOW, Intensity.LIGHT),
    73: (SceneKind.SNOW, Intensity.MODERATE),
    75: (SceneKind.SNOW, Intensity.HEAVY),
    77: (SceneKind.SNOW, Intensity.LIGHT), 
    80: (SceneKind.RAIN, Intensity.LIGHT),  
    81: (SceneKind.RAIN, Intensity.MODERATE),
    82: (SceneKind.RAIN, Intensity.HEAVY), 
    85: (SceneKind.SNOW, Intensity.LIGHT),
    86: (SceneKind.SNOW, Intensity.HEAVY),
    95: (SceneKind.STORM, Intensity.MODERATE),
    96: (SceneKind.STORM, Intensity.HEAVY), 
    99: (SceneKind.STORM, Intensity.HEAVY),
}

RAIN_DROPS = {Intensity.LIGHT: 10, Intensity.MODERATE: 16, Intensity.HEAVY: 24}
RAIN_SECONDS = {Intensity.LIGHT: 1.3, Intensity.MODERATE: 1.0, Intensity.HEAVY: 0.8}
SNOW_FLAKES = {Intensity.LIGHT: 8, Intensity.MODERATE: 13, Intensity.HEAVY: 20}


def scene_for(code: int | None, is_day: bool = True) -> Scene:

    kind, intensity = _CODES.get(code, (SceneKind.NONE, Intensity.MODERATE)) if code is not None \
        else (SceneKind.NONE, Intensity.MODERATE)
    night = not is_day
    if kind is SceneKind.CLEAR:
        return Scene(kind, night, intensity, sun=is_day, moon=night, stars=night,
                     clouds=1 if intensity is Intensity.MODERATE else 0)
    if kind is SceneKind.PARTLY_CLOUDY:
        return Scene(kind, night, intensity, sun=is_day, moon=night, clouds=2)
    if kind is SceneKind.OVERCAST:
        return Scene(kind, night, intensity, clouds=4)
    if kind is SceneKind.FOG:
        return Scene(kind, night, intensity, fog=True)
    if kind is SceneKind.DRIZZLE:
        return Scene(kind, night, intensity, clouds=2, rain=RAIN_DROPS[intensity] - 4,
                     rain_seconds=RAIN_SECONDS[intensity] + 0.4)
    if kind is SceneKind.RAIN:
        return Scene(kind, night, intensity, clouds=3, rain=RAIN_DROPS[intensity],
                     rain_seconds=RAIN_SECONDS[intensity])
    if kind is SceneKind.STORM:
        return Scene(kind, night, intensity, clouds=3, dark_clouds=True, rain=RAIN_DROPS[Intensity.HEAVY],
                     rain_seconds=RAIN_SECONDS[Intensity.HEAVY], lightning=True)
    if kind is SceneKind.SNOW:
        return Scene(kind, night, intensity, clouds=2, snow=SNOW_FLAKES[intensity])
    return Scene(SceneKind.NONE, night)


# ---- Particle layouts ----------------------------------------------------------------------------
@dataclass(frozen=True)
class Particle:
    x: float  # px from the tile's left
    y: float  # px from the tile's top
    size: float  # px (diameter, or a drop's length)
    weight: float  # 0.5..1: multiplies the effect's opacity, for depth


def particles(count: int, width: float, height: float, size: tuple[float, float],
              seed: int, margin: float = 0) -> tuple[Particle, ...]:

    rng = random.Random(seed)
    out = []
    for i in range(count):
 
        band = width / max(count, 1)
        x = band * i + rng.uniform(0, band)
        y = rng.uniform(margin, max(margin, height - margin - size[1]))
        out.append(Particle(round(x, 1), round(y, 1), round(rng.uniform(*size), 1),
                            round(rng.uniform(0.55, 1.0), 2)))
    return tuple(out)
