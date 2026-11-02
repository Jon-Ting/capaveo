"""Tag default costs seeded onto new events (review remediation 5.2)."""


def _tag(client, name: str, **defaults) -> str:
    return client.post("/tags", json={"name": name, **defaults}).json()["id"]


def _event(client, tag_ids, costs=None) -> dict:
    payload = {
        "title": "E",
        "start_at": "2026-01-05T09:00:00+00:00",
        "end_at": "2026-01-05T10:00:00+00:00",
        "tag_ids": tag_ids,
    }
    if costs is not None:
        payload["costs"] = costs
    resp = client.post("/events", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _costs(body: dict) -> dict:
    return {c["resource_key"]: c["estimated_amount"] for c in body["costs"]}


def test_tag_default_seeds_missing_estimates(auth_client) -> None:
    tid = _tag(auth_client, "Gym", default_energy="-2", default_money="15")
    body = _event(auth_client, [tid])
    assert _costs(body) == {"energy": "-2.00", "money": "15.00"}


def test_explicit_estimate_overrides_tag_default(auth_client) -> None:
    tid = _tag(auth_client, "Gym", default_energy="-2", default_money="15")
    body = _event(auth_client, [tid], costs=[{"resource_key": "energy", "estimated_amount": "4"}])
    # The user's energy wins; money is still seeded from the tag.
    assert _costs(body) == {"energy": "4.00", "money": "15.00"}


def test_no_tag_default_leaves_costs_empty(auth_client) -> None:
    tid = _tag(auth_client, "Plain")
    body = _event(auth_client, [tid])
    assert body["costs"] == []


def test_untagged_event_unaffected(auth_client) -> None:
    body = _event(auth_client, [])
    assert body["costs"] == []


def test_multiple_tags_sum_their_defaults(auth_client) -> None:
    a = _tag(auth_client, "A", default_energy="1", default_money="10")
    b = _tag(auth_client, "B", default_energy="2", default_money="5")
    body = _event(auth_client, [a, b])
    assert _costs(body) == {"energy": "3.00", "money": "15.00"}


def test_summed_energy_clamped_to_scale(auth_client) -> None:
    a = _tag(auth_client, "A", default_energy="4")
    b = _tag(auth_client, "B", default_energy="3")
    body = _event(auth_client, [a, b])
    # 4 + 3 = 7 clamps to the +5 ceiling.
    assert _costs(body)["energy"] == "5.00"


def test_partial_tag_default_only_seeds_its_resource(auth_client) -> None:
    tid = _tag(auth_client, "MoneyOnly", default_money="20")
    body = _event(auth_client, [tid])
    assert _costs(body) == {"money": "20.00"}
