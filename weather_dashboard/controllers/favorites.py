from __future__ import annotations

from collections.abc import Iterable

from ..config import FAVORITES_MAX
from ..models import Place

Favorites = tuple[Place, ...]


def contains(favorites: Favorites, place: Place | None) -> bool:
    return place is not None and any(p.key == place.key for p in favorites)


def unique(places: Iterable[Place]) -> Favorites:

    seen: set[str] = set()
    result: list[Place] = []
    for place in places:
        if place.key not in seen:
            seen.add(place.key)
            result.append(place)
    return tuple(result)


def add(favorites: Favorites, place: Place, limit: int = FAVORITES_MAX) -> Favorites:

    if contains(favorites, place) or len(favorites) >= limit:
        return favorites
    return favorites + (place,)


def remove(favorites: Favorites, place: Place) -> Favorites:
    return tuple(p for p in favorites if p.key != place.key)


def move(favorites: Favorites, old_index: int, new_index: int) -> Favorites:

    if not 0 <= old_index < len(favorites):
        return favorites
    items = list(favorites)
    item = items.pop(old_index)
    items.insert(max(0, min(new_index, len(items))), item)
    return tuple(items)


def move_by(favorites: Favorites, place: Place, step: int) -> Favorites:

    index = next((i for i, p in enumerate(favorites) if p.key == place.key), None)
    if index is None:
        return favorites
    return move(favorites, index, index + step)
