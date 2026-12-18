from uuid import uuid4

from app.models.admin import AdminAuditLog
from app.models.enums import AdminRole
from app.models.support_request import SupportRequest
from app.models.user import User
from sqlmodel import select


def test_support_inbox_is_admin_only_and_resolution_is_audited(client, session, sign_in):
    user = User(email="support-customer@example.com", password_hash="unused")
    session.add(user)
    session.flush()
    ticket = SupportRequest(id=uuid4(), user_id=user.id, category="deletion", message="Remove my test data.")
    session.add(ticket)
    session.commit()
    url = "/api/support-requests"
    assert client.get(url).status_code == 401
    headers = sign_in(AdminRole.SUPPORT)
    response = client.get(f"{url}?status=open", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["email"] == user.email
    updated = client.patch(f"{url}/{ticket.id}", json={"status": "resolved"}, headers=headers)
    assert updated.status_code == 200, updated.text
    assert updated.json()["resolved_at"]
    assert client.get(f"{url}?status=open", headers=headers).json()["total"] == 0
    assert client.get(f"{url}?status=resolved", headers=headers).json()["total"] == 1
    session.expire_all()
    assert session.get(User, user.id) is not None
    audit = session.exec(select(AdminAuditLog).where(AdminAuditLog.action == "support.status")).one()
    assert audit.target_id == str(ticket.id)
    assert audit.detail == {"status": "resolved"}
