"""IANA time zones: validate names at the trust boundary, resolve stored ones safely."""

import logging
from functools import cache, lru_cache
from zoneinfo import ZoneInfo, available_timezones

logger = logging.getLogger(__name__)

DEFAULT_ZONE = "UTC"
# "localtime" is the server's own zone on some systems; a user's zone must not depend on it.
_EXCLUDED_NAMES = frozenset({"localtime"})


@cache
def _known_zones() -> frozenset[str]:
    """Every zone name this server can resolve (system tz database plus the tzdata package)."""
    return frozenset(available_timezones()) - _EXCLUDED_NAMES


def is_valid_zone(name: str) -> bool:
    """Tell whether `name` is a known IANA zone name, such as "Australia/Sydney"."""
    return name in _known_zones()


def validate_zone(name: str) -> str:
    """Return `name` if it is a known IANA zone name; raise ValueError otherwise."""
    if not is_valid_zone(name):
        raise ValueError(f"Unknown time zone: {name}")
    return name


@lru_cache(maxsize=256)
def zone_info(name: str) -> ZoneInfo:
    """Resolve a stored zone name; an unknown one falls back to UTC with a warning."""
    if is_valid_zone(name):
        return ZoneInfo(name)
    logger.warning("Unknown time zone %r; using UTC", name)
    return ZoneInfo(DEFAULT_ZONE)
