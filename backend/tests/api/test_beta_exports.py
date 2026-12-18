from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlmodel import Session, select

from app.models.beta_export import BetaExport
from app.models.beta_invitation import BetaInvitation
from tests.api.test_auth import locked_client, open_signup, register  # noqa: F401
from tests.api.test_beta_feedback import _email


def test_beta_exports_count_browser_actions_once_and_check_asset_ownership(locked_client, engine):  # noqa: F811
    invited = register(locked_client, "exports@example.com")
    owner = UUID(invited["user"]["id"])
    headers = {"Authorization": f"Bearer {invited['access_token']}"}
    now = datetime.now(UTC)
    with Session(engine) as db:
        db.add(BetaInvitation(user_id=owner, accepted_at=now - timedelta(days=1), expires_at=now + timedelta(days=7)))
        run_id, asset_id = _email(db, owner, now)
        db.commit()
    endpoint = f"/api/executions/{run_id}/beta-exports"
    event = {"event_id": str(uuid4()), "asset_id": str(asset_id), "method": "download_text"}
    assert locked_client.post(endpoint, headers=headers, json=event).status_code == 204
    assert locked_client.post(endpoint, headers=headers, json=event).status_code == 204
    assert locked_client.post(endpoint, headers=headers, json={**event, "event_id": str(uuid4()), "method": "copy_body"}).status_code == 204
    assert locked_client.post(endpoint, headers=headers, json={**event, "event_id": str(uuid4()), "asset_id": str(uuid4())}).status_code == 404
    assert locked_client.post(endpoint, headers=headers, json={**event, "event_id": str(uuid4()), "method": "download_html"}).status_code == 404

    other = register(locked_client, "other-exports@example.com")
    other_id = UUID(other["user"]["id"])
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    with Session(engine) as db:
        other_run, other_asset = _email(db, other_id, now)
        db.commit()
    # Ordinary accounts can export without adding pilot telemetry.
    assert locked_client.post(f"/api/executions/{other_run}/beta-exports", headers=other_headers,
                              json={"event_id": str(uuid4()), "asset_id": str(other_asset), "method": "copy_text"}).status_code == 204
    assert locked_client.post(f"/api/executions/{other_run}/beta-exports", headers=headers,
                              json={"event_id": str(uuid4()), "asset_id": str(other_asset), "method": "copy_text"}).status_code == 404
    with Session(engine) as db:
        recorded = db.exec(select(BetaExport)).all()
        assert len(recorded) == 2
        assert {row.method for row in recorded} == {"copy_body", "download_text"}
        assert {row.user_id for row in recorded} == {owner}
