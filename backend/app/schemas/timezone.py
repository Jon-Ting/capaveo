"""Shared schema type for IANA time zone names."""

from typing import Annotated

from pydantic import AfterValidator, Field

from app.services.timezones import validate_zone

# An IANA zone name such as "Australia/Sydney", checked against the server's tz database.
TimeZoneName = Annotated[
    str, Field(max_length=64, examples=["Australia/Sydney"]), AfterValidator(validate_zone)
]
