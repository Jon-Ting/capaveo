"""Calibration analytics: bias math, event-level counting, tags, range, isolation."""

from decimal import Decimal

from tests.conftest import register_and_login


def _event(client, title, start, end, costs, rrule=None, tag_ids=None):
    payload = {"title": title, "start_at": start, "end_at": end, "costs": costs}
    if rrule:
        payload["rrule"] = rrule
    if tag_ids:
        payload["tag_ids"] = tag_ids
    return client.post("/events", json=payload)


def _logged(energy_est, energy_act):
    return [{"resource_key": "energy", "estimated_amount": energy_est, "actual_amount": energy_act}]


S = "2026-01-05T09:00:00+00:00"
E = "2026-01-05T11:00:00+00:00"


def test_calibration_requires_auth(client) -> None:
    assert client.get("/calibration").status_code == 401


def test_empty_when_no_actuals_logged(auth_client) -> None:
    _event(auth_client, "no-actual", S, E, [{"resource_key": "energy", "estimated_amount": "5"}])
    body = auth_client.get("/calibration").json()
    assert body["by_resource"] == []
    assert body["by_tag"] == []


def test_signed_and_pct_error(auth_client) -> None:
    # Estimated 5, actual 8 -> signed +3, pct +0.6.
    _event(auth_client, "under", S, E, _logged("5", "8"))
    stats = {s["resource_key"]: s for s in auth_client.get("/calibration").json()["by_resource"]}
    energy = stats["energy"]
    assert energy["sample_count"] == 1
    assert Decimal(energy["mean_signed_error"]) == Decimal("3")
    assert Decimal(energy["mean_pct_error"]) == Decimal("0.6")


def test_absent_actual_excluded(auth_client) -> None:
    _event(auth_client, "logged", S, E, _logged("5", "8"))
    _event(auth_client, "unlogged", S, E, [{"resource_key": "energy", "estimated_amount": "100"}])
    energy = auth_client.get("/calibration").json()["by_resource"][0]
    # Only the logged event counts; the unlogged 100-estimate is not a data point.
    assert energy["sample_count"] == 1
    assert Decimal(energy["mean_signed_error"]) == Decimal("3")


def test_zero_estimate_skipped_in_pct(auth_client) -> None:
    # One zero-estimate sample (skipped in pct) + one normal sample.
    _event(auth_client, "zero-est", S, E, _logged("0", "4"))
    _event(auth_client, "normal", S, E, _logged("5", "8"))
    energy = auth_client.get("/calibration").json()["by_resource"][0]
    assert energy["sample_count"] == 2
    # pct averages only the non-zero-estimate sample: (8-5)/5 = 0.6
    assert Decimal(energy["mean_pct_error"]) == Decimal("0.6")


def test_all_zero_estimate_pct_is_none(auth_client) -> None:
    _event(auth_client, "zero-only", S, E, _logged("0", "4"))
    energy = auth_client.get("/calibration").json()["by_resource"][0]
    assert energy["mean_pct_error"] is None
    assert Decimal(energy["mean_signed_error"]) == Decimal("4")


def test_recurring_event_counted_once(auth_client) -> None:
    # A weekly event has one estimated/actual pair; it must count as ONE sample,
    # not once per occurrence.
    _event(auth_client, "weekly", S, E, _logged("5", "9"), rrule="FREQ=WEEKLY;BYDAY=MO")
    energy = auth_client.get("/calibration").json()["by_resource"][0]
    assert energy["sample_count"] == 1
    assert Decimal(energy["mean_signed_error"]) == Decimal("4")


def test_per_tag_breakdown_multi_and_untagged(auth_client) -> None:
    fam = auth_client.post("/tags", json={"name": "Family", "kind": "people"}).json()["id"]
    work = auth_client.post("/tags", json={"name": "Work"}).json()["id"]
    _event(auth_client, "multi", S, E, _logged("4", "10"), tag_ids=[fam, work])
    _event(auth_client, "untagged", S, E, _logged("2", "3"))
    by_tag = {t["tag"]: t for t in auth_client.get("/calibration").json()["by_tag"]}
    assert set(by_tag) == {"Family", "Work", "(untagged)"}
    # The multi-tag event contributes its +6 signed error to both tags.
    fam_energy = next(s for s in by_tag["Family"]["stats"] if s["resource_key"] == "energy")
    assert Decimal(fam_energy["mean_signed_error"]) == Decimal("6")
    work_energy = next(s for s in by_tag["Work"]["stats"] if s["resource_key"] == "energy")
    assert Decimal(work_energy["mean_signed_error"]) == Decimal("6")
    untagged = next(s for s in by_tag["(untagged)"]["stats"] if s["resource_key"] == "energy")
    assert Decimal(untagged["mean_signed_error"]) == Decimal("1")


def test_date_range_filters_by_event_start(auth_client) -> None:
    _event(
        auth_client,
        "jan",
        "2026-01-05T09:00:00+00:00",
        "2026-01-05T10:00:00+00:00",
        _logged("5", "8"),
    )
    _event(
        auth_client,
        "mar",
        "2026-03-05T09:00:00+00:00",
        "2026-03-05T10:00:00+00:00",
        _logged("5", "20"),
    )
    # Restrict to January only.
    body = auth_client.get(
        "/calibration",
        params={"start": "2026-01-01T00:00:00+00:00", "end": "2026-02-01T00:00:00+00:00"},
    ).json()
    energy = body["by_resource"][0]
    assert energy["sample_count"] == 1
    assert Decimal(energy["mean_signed_error"]) == Decimal("3")  # the Jan event only


def test_bad_range_rejected(auth_client) -> None:
    resp = auth_client.get(
        "/calibration",
        params={"start": "2026-02-01T00:00:00+00:00", "end": "2026-01-01T00:00:00+00:00"},
    )
    assert resp.status_code == 400


def test_user_isolation(client) -> None:
    register_and_login(client, "a@example.com")
    _event(client, "a-event", S, E, _logged("5", "8"))
    register_and_login(client, "b@example.com")
    # B has logged nothing.
    assert client.get("/calibration").json()["by_resource"] == []
