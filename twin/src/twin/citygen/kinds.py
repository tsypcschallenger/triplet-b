"""What a building is, and the colours the open data gives it, in the engine's vocabulary.

    kind_of(raw_kind) -> one of BUILDING_KINDS
    specific_kind(class_, subtype) -> the more telling of Overture's two labels
    normalise_colour(text) -> "#rrggbb" or None

Overture's `class` and `subtype` and OSM's `building=*` value are free-ish words ("apartments", "kiosk",
"mosque"); the viewers and the height guess want a short fixed list, so every word is mapped here once. A word
that is not in a table is "other": a wrong guess would paint a house as a hospital, an honest "other" costs nothing.
"""
from __future__ import annotations

import re

from twin.engine.buildings import BUILDING_KINDS

_WORDS: dict[str, tuple[str, ...]] = {
    "residential": ("residential", "house", "apartments", "detached", "semidetached_house", "semi_detached", "terrace",
                    "dormitory", "bungalow", "cabin", "farm", "static_caravan", "houseboat", "duplex", "villa", "home"),
    "commercial": ("commercial", "retail", "office", "supermarket", "kiosk", "shop", "store", "mall", "market",
                   "bank", "service", "entertainment", "cinema", "theatre", "restaurant", "cafe"),
    "industrial": ("industrial", "warehouse", "factory", "manufacture", "storage_tank", "silo", "hangar", "barn",
                   "agricultural", "greenhouse", "farm_auxiliary", "cowshed", "stable", "sty", "digester"),
    "civic": ("civic", "government", "public", "townhall", "town_hall", "library", "post_office", "courthouse",
              "community_centre", "museum", "prison", "military", "sports_hall", "stadium", "grandstand", "pavilion"),
    "education": ("education", "school", "university", "kindergarten", "college"),
    "religious": ("religious", "church", "mosque", "cathedral", "synagogue", "temple", "chapel", "shrine", "monastery",
                  "kingdom_hall", "presbytery"),
    "medical": ("medical", "hospital", "clinic", "healthcare"),
    "emergency": ("emergency", "fire_station", "police", "ambulance_station"),
    "hospitality": ("hotel", "hostel", "motel", "guest_house", "resort"),
    "transport": ("transportation", "transport", "train_station", "station", "parking", "garage", "garages",
                  "carport", "bus_station", "terminal", "hangar_airport", "railway_station", "service_garage"),
}
_KIND_OF_WORD = {word: kind for kind, words in _WORDS.items() for word in words}
assert set(_WORDS) <= set(BUILDING_KINDS)


def kind_of(raw_kind: str | None, name: str | None = None) -> str:
    """The engine kind of one Overture or OSM building word; "other" when unknown, empty or "yes".
    `name` is accepted for callers that have it but is not used: a name such as "Hotel Rue" is too often a
    street or a business next door to be worth a guess."""
    if not isinstance(raw_kind, str):
        return "other"
    return _KIND_OF_WORD.get(raw_kind.strip().lower().replace(" ", "_").replace("-", "_"), "other")


def specific_kind(class_: str | None, subtype: str | None) -> str | None:
    """The more telling of Overture's class ("apartments") and subtype ("residential"): the class when it maps to a
    kind of ours, else the subtype when it does, else whichever word there is (so the raw word is not lost)."""
    for word in (class_, subtype):
        if isinstance(word, str) and word and kind_of(word) != "other":
            return word
    for word in (class_, subtype):
        if isinstance(word, str) and word:
            return word
    return None


# ---- colours -------------------------------------------------------------------------------------

_HEX = re.compile(r"^#?([0-9a-f]{6})$")
_HEX_SHORT = re.compile(r"^#([0-9a-f])([0-9a-f])([0-9a-f])$")
# the CSS names that OSM roof:colour / building:colour values use most; anything else is dropped, not guessed
_NAMED = {
    "white": "#ffffff", "black": "#000000", "grey": "#808080", "gray": "#808080", "red": "#ff0000",
    "brown": "#8b4513", "beige": "#f5f5dc", "tan": "#d2b48c", "yellow": "#ffff00", "orange": "#ffa500",
    "green": "#008000", "blue": "#0000ff", "silver": "#c0c0c0", "maroon": "#800000", "pink": "#ffc0cb",
    "cream": "#fffdd0",
}


def normalise_colour(value: object) -> str | None:
    """"#rrggbb" (lower case) from "#RRGGBB", "rrggbb", "#rgb" or a common colour name; None for anything else."""
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    short = _HEX_SHORT.match(text)
    if short:
        return "#" + "".join(c * 2 for c in short.groups())
    full = _HEX.match(text)
    if full:
        return "#" + full.group(1)
    return _NAMED.get(text)
