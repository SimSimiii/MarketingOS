import pytest
from fastapi.testclient import TestClient


def test_intent_survives_create_duplicate_and_draft_edit(client: TestClient):
    intent = {"objective": "announcement", "reader_relationship": "subscriber",
              "announcement": "Our new workshop opens on 20 October.",
              "reason_now": "Registration is open.", "desired_action": "View the programme"}
    response = client.post("/api/campaigns", json={
        "name": "Workshop", "request": "Write exactly one announcement email", "intent": intent,
        "strategy_mode": "auto",
    })
    assert response.status_code == 201, response.text
    campaign = response.json()
    assert campaign["policy"]["strategy_mode"] == "auto"
    assert campaign["intent"]["announcement"] == intent["announcement"]
    clone = client.post(f"/api/campaigns/{campaign['id']}/duplicate")
    assert clone.status_code == 201, clone.text
    assert clone.json()["intent"] == campaign["intent"]
    assert clone.json()["policy"]["strategy_mode"] == "auto"
    updated = client.put(f"/api/campaigns/{campaign['id']}/brief", json={
        "name": "Workshop", "request": "Write exactly one activation email",
        "intent": {**intent, "objective": "activation"},
    })
    assert updated.status_code == 200, updated.text
    assert updated.json()["intent"]["objective"] == "activation"


def test_legacy_campaign_keeps_intent_unknown_and_invalid_objective_is_rejected(client: TestClient):
    payload = {"name": "Legacy", "request": "Write one email to non-buyers"}
    response = client.post("/api/campaigns", json=payload)
    assert response.status_code == 201
    assert response.json()["intent"] is None
    assert client.post("/api/campaigns", json={**payload, "intent": {"objective": "invent-an-objective"}}).status_code == 422


@pytest.mark.parametrize("mode", ["affiliate_purchase", "own_offer_acquisition"])
def test_guided_acquisition_keeps_one_email_and_validates_links(client: TestClient, mode: str):
    payload = {
        "name": "Acquisition", "request": "Write an acquisition email for prospective buyers.",
        "intent": {"objective": "acquisition", mode: True},
    }
    created = client.post("/api/campaigns", json=payload)
    assert created.status_code == 201, created.text
    campaign = created.json()
    assert campaign["intent"][mode] is True
    assert campaign["cta_url"] is None
    forecast = client.get(f"/api/campaigns/{campaign['id']}/forecast")
    assert forecast.status_code == 200, forecast.text
    assert forecast.json()["emails"] == 1
    assert forecast.json()["count_is_explicit"] is True

    two_emails = {**payload, "request": "Write exactly two acquisition emails for prospects."}
    assert client.post("/api/campaigns", json=two_emails).status_code == 422
    edit_url = f"/api/campaigns/{campaign['id']}/brief"
    invalid_link = {**payload, "cta_url": "javascript:alert(1)"}
    assert client.put(edit_url, json=invalid_link).status_code == 422
    link = "https://merchant.example/offer?ref=alice%2Bpromo&src=newsletter"
    updated = client.put(edit_url, json={**payload, "cta_url": link})
    assert updated.status_code == 200, updated.text
    assert updated.json()["cta_url"] == link
