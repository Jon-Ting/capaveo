"""People-category load response schemas: which people-tags cost the most."""

from decimal import Decimal

from pydantic import BaseModel


class PeopleLoadRow(BaseModel):
    """One people-kind tag's consumed resources over the queried window."""

    tag: str
    color: str
    # Hours of scheduled time attributed to this people-category.
    time: Decimal
    # Signed energy: negative means this category is net-restorative.
    energy: Decimal
    money: Decimal
    # Number of occurrences carrying this tag in the window.
    occurrences: int


class PeopleLoadReport(BaseModel):
    """People-category rows sorted by energy magnitude (biggest drain first)."""

    rows: list[PeopleLoadRow]
