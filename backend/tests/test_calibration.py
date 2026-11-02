"""Calibration analytics: bias math, occurrence-level counting, tags, range, isolation."""

from decimal import Decimal

from tests.conftest import register_and_login

# One-off events at 09:00 Sydney time (AEDT, so 22:00 UTC the day before).
S = "2026-01-05T09:00:00+11:00"
E = "2026-01-05T11:00:00+11:00"
OCCURRENCE = "2026-01-04T22:00:00Z"


def _event(client, title, start, end, energy_est, rrule=None, tag_ids=None) -> str:
    payload = {
        "title": title,
        "start_at": start,
        "end_at": end,
        "costs": [{"resource_key": "energy", "estimated_amount": energy_est}],
    }
    if rrule:
        payload["rrule"] = rrule
    if tag_ids:
        payload["tag_ids"] = tag_ids
    resp = client.post("/events", json=payload)
    assert resp.status_code == 201
    return resp.json()["id"]


def _log(client, event_id, occurrence_start, energy_act) -> None:
    resp = client.put(
        f"/events/{event_id}/actuals",
        json={
            "occurrence_start": occurrence_start,
            "actuals": [{"resource_key": "energy", "actual_amount": energy_act}],
        },
    )
    assert resp.status_code == 200


def _logged_event(client, title, energy_est, energy_act, tag_ids=None) -> str:
    event_id = _event(client, title, S, E, energy_est, tag_ids=tag_ids)
    _log(client, event_id, OCCURRENCE, energy_act)
    return event_id


def _energy(client, **params):
    body = client.get("/calibration", params=params).json()
    return next(s for s in body["by_resource"] if s["resource_key"] == "energy")


def test_calibration_requires_auth(client) -> None:
    assert client.get("/calibration").status_code == 401


def test_empty_when_no_actuals_logged(sydney_client) -> None:
    _event(sydney_client, "no-actual", S, E, "5")
    body = sydney_client.get("/calibration").json()
    assert body["by_resource"] == []
    assert body["by_tag"] == []


def test_signed_and_pct_error(sydney_client) -> None:
    # Estimated 2.5, actual 4 -> signed +1.5, pct +0.6 (energy is on the -5..+5 scale).
    _logged_event(sydney_client, "under", "2.5", "4")
    energy = _energy(sydney_client)
    assert energy["sample_count"] == 1
    assert Decimal(energy["mean_signed_error"]) == Decimal("1.5")
    assert Decimal(energy["mean_pct_error"]) == Decimal("0.6")


def test_absent_actual_excluded(sydney_client) -> None:
    _logged_event(sydney_client, "logged", "2.5", "4")
    _event(sydney_client, "unlogged", S, E, "5")
    energy = _energy(sydney_client)
    # Only the logged event counts; the unlogged estimate is not a data point.
    assert energy["sample_count"] == 1
    assert Decimal(energy["mean_signed_error"]) == Decimal("1.5")


def test_zero_estimate_skipped_in_pct(sydney_client) -> None:
    # One zero-estimate sample (skipped in pct) + one normal sample.
    _logged_event(sydney_client, "zero-est", "0", "4")
    _logged_event(sydney_client, "normal", "2.5", "4")
    energy = _energy(sydney_client)
    assert energy["sample_count"] == 2
    # pct averages only the non-zero-estimate sample: (4-2.5)/2.5 = 0.6
    assert Decimal(energy["mean_pct_error"]) == Decimal("0.6")


def test_all_zero_estimate_pct_is_none(sydney_client) -> None:
    _logged_event(sydney_client, "zero-only", "0", "4")
    energy = _energy(sydney_client)
    assert energy["mean_pct_error"] is None
    assert Decimal(energy["mean_signed_error"]) == Decimal("4")


def test_one_sample_per_logged_occurrence(sydney_client) -> None:
    # A weekly series logged on two occurrences gives two samples; the unlogged ones none.
    eid = _event(sydney_client, "weekly", S, E, "3", rrule="FREQ=WEEKLY;COUNT=6")
    _log(sydney_client, eid, OCCURRENCE, "4")
    _log(sydney_client, eid, "2026-01-18T22:00:00Z", "5")  # Mon 19 Jan 09:00 AEDT
    energy = _energy(sydney_client)
    assert energy["sample_count"] == 2
    assert Decimal(energy["total_estimated"]) == Decimal("6")
    assert Decimal(energy["total_actual"]) == Decimal("9")
    assert Decimal(energy["mean_signed_error"]) == Decimal("1.5")


def test_cancelled_occurrence_is_not_a_sample(sydney_client) -> None:
    eid = _event(sydney_client, "weekly", S, E, "5", rrule="FREQ=WEEKLY;COUNT=6")
    _log(sydney_client, eid, OCCURRENCE, "4")
    _log(sydney_client, eid, "2026-01-11T22:00:00Z", "2")
    sydney_client.post(
        f"/events/{eid}/cancel-occurrence", json={"occurrence_start": "2026-01-11T22:00:00Z"}
    )
    energy = _energy(sydney_client)
    assert energy["sample_count"] == 1
    assert Decimal(energy["total_actual"]) == Decimal("4")


def test_per_tag_breakdown_multi_and_untagged(sydney_client) -> None:
    fam = sydney_client.post("/tags", json={"name": "Family", "kind": "people"}).json()["id"]
    work = sydney_client.post("/tags", json={"name": "Work"}).json()["id"]
    _logged_event(sydney_client, "multi", "1", "4", tag_ids=[fam, work])
    _logged_event(sydney_client, "untagged", "2", "3")
    by_tag = {t["tag"]: t for t in sydney_client.get("/calibration").json()["by_tag"]}
    assert set(by_tag) == {"Family", "Work", "(untagged)"}
    # The multi-tag event contributes its +3 signed error to both tags.
    fam_energy = next(s for s in by_tag["Family"]["stats"] if s["resource_key"] == "energy")
    assert Decimal(fam_energy["mean_signed_error"]) == Decimal("3")
    work_energy = next(s for s in by_tag["Work"]["stats"] if s["resource_key"] == "energy")
    assert Decimal(work_energy["mean_signed_error"]) == Decimal("3")
    untagged = next(s for s in by_tag["(untagged)"]["stats"] if s["resource_key"] == "energy")
    assert Decimal(untagged["mean_signed_error"]) == Decimal("1")


def test_date_range_filters_by_occurrence_start(sydney_client) -> None:
    # One series, logged in January and in March; the range keeps January only.
    eid = _event(sydney_client, "weekly", S, E, "2", rrule="FREQ=WEEKLY;COUNT=12")
    _log(sydney_client, eid, OCCURRENCE, "5")
    _log(sydney_client, eid, "2026-03-15T22:00:00Z", "-4")  # Mon 16 Mar 09:00 AEDT
    energy = _energy(
        sydney_client, start="2026-01-01T00:00:00+11:00", end="2026-02-01T00:00:00+11:00"
    )
    assert energy["sample_count"] == 1
    assert Decimal(energy["mean_signed_error"]) == Decimal("3")  # the January one only (5 - 2)


def test_bad_range_rejected(sydney_client) -> None:
    resp = sydney_client.get(
        "/calibration",
        params={"start": "2026-02-01T00:00:00+00:00", "end": "2026-01-01T00:00:00+00:00"},
    )
    assert resp.status_code == 400


def test_user_isolation(client) -> None:
    register_and_login(client, "a@example.com", timezone="Australia/Sydney")
    _logged_event(client, "a-event", "2.5", "4")
    register_and_login(client, "b@example.com")
    # B has logged nothing.
    assert client.get("/calibration").json()["by_resource"] == []
