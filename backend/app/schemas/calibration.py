"""Calibration analytics response schemas."""

from decimal import Decimal

from pydantic import BaseModel


class CalibrationStatOut(BaseModel):
    """Estimation-accuracy summary for one resource over occurrences with logged actuals.

    Positive mean_signed_error means actuals exceeded estimates (under-estimating).
    """

    resource_key: str
    sample_count: int
    total_estimated: Decimal
    total_actual: Decimal
    mean_signed_error: Decimal
    mean_pct_error: Decimal | None = None


class TagCalibrationOut(BaseModel):
    tag: str
    stats: list[CalibrationStatOut]


class CalibrationReportOut(BaseModel):
    by_resource: list[CalibrationStatOut]
    by_tag: list[TagCalibrationOut]
