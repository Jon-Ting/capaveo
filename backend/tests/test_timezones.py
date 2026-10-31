"""IANA zone validation and safe lookup of stored zone names."""

from zoneinfo import ZoneInfo

import pytest

from app.services.timezones import is_valid_zone, validate_zone, zone_info


@pytest.mark.parametrize(
    "name",
    [
        "UTC",
        "Australia/Sydney",
        "America/Chicago",
        "Asia/Kolkata",
        # Legacy links that some browsers still report.
        "Asia/Calcutta",
        "America/Indianapolis",
    ],
)
def test_known_zone_names_are_valid(name: str) -> None:
    """Canonical IANA names and their legacy links validate."""
    assert validate_zone(name) == name


@pytest.mark.parametrize(
    "name",
    [
        "",
        "Mars/Olympus_Mons",
        "utc",
        "UTC ",
        "Australia",
        "../etc/passwd",
        "/etc/localtime",
        "zone.tab",
        "localtime",
        "posixrules",
    ],
)
def test_unknown_zone_names_are_rejected(name: str) -> None:
    """Junk, case variants, directories, paths and server-local names are not zones."""
    assert not is_valid_zone(name)
    with pytest.raises(ValueError, match="Unknown time zone"):
        validate_zone(name)


def test_zone_info_resolves_known_names() -> None:
    assert zone_info("Australia/Sydney") == ZoneInfo("Australia/Sydney")


def test_zone_info_falls_back_to_utc_for_a_bad_stored_value(caplog) -> None:
    """A bad legacy value resolves to UTC instead of failing every request."""
    with caplog.at_level("WARNING"):
        assert zone_info("Not/A_Zone_From_Legacy_Data") == ZoneInfo("UTC")
    assert "Not/A_Zone_From_Legacy_Data" in caplog.text
