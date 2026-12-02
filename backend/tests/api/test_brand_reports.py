"""Exports preserve sources, selection and tenancy without spending model quota."""

import io
from uuid import UUID, uuid4

import pytest
from botocore.exceptions import ClientError
from pypdf import PdfReader
from sqlmodel import Session, select

from app.knowledge.artifacts import BusinessProfile, KnowledgeArtifacts, OfferSheet
from app.models.brand_report import BrandReport
from app.models.knowledge_artifacts import KnowledgeArtifactSet
from app.models.user import User
from app.reports import storage
from tests.api.test_audience import make_brand, segment, store_map
from tests.api.test_auth import as_account, locked_client, open_signup  # noqa: F401


def knowledge(engine, brand_id, description="Organise project notes.", version=1):
    artifacts = KnowledgeArtifacts(business=BusinessProfile(company_name="Notes", what_it_does=description),
                                  offer=OfferSheet(free_entry="14-day trial"), version=version)
    with Session(engine) as db:
        db.add(KnowledgeArtifactSet(brand_id=UUID(brand_id), version=version, payload=artifacts.model_dump(mode="json")))
        db.commit()


def test_report_works_without_a_campaign_preserves_selected_sections_and_spends_nothing(client, engine, provider):
    brand = make_brand(client, "Notes")
    knowledge(engine, brand["id"])
    options = client.get(f"/api/brands/{brand['id']}/reports/options").json()
    assert next(s for s in options["sections"] if s["key"] == "business")["available"]
    assert not next(s for s in options["sections"] if s["key"] == "arguments")["available"]
    endpoint = f"/api/brands/{brand['id']}/reports"
    created = client.post(endpoint, json={"sections": ["business"]})
    assert created.status_code == 201, created.text
    report = created.json()
    assert report["section_titles"] == ["Product and capabilities"]
    md = client.get(f"{endpoint}/{report['id']}/download?format=md")
    assert "Organise project notes." in md.text
    assert "14-day trial" not in md.text
    assert "Offer and buying options" not in md.text
    assert md.headers["cache-control"] == "private, no-store"
    pdf = client.get(f"{endpoint}/{report['id']}/download")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    assert "Organise project notes." in PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()
    assert provider.requests == []


def test_identical_export_reuses_history_and_old_content_survives_new_knowledge(client, engine):
    brand = make_brand(client, "Notes")
    knowledge(engine, brand["id"])
    endpoint = f"/api/brands/{brand['id']}/reports"
    original = client.post(endpoint, json={"sections": ["business"]}).json()
    old_pdf = client.get(f"{endpoint}/{original['id']}/download").content
    assert client.post(endpoint, json={"sections": ["business"]}).json()["id"] == original["id"]
    assert len(client.get(endpoint).json()) == 1
    knowledge(engine, brand["id"], "New product description.", 2)
    newer = client.post(endpoint, json={"sections": ["business"]}).json()
    assert newer["id"] != original["id"]
    assert len(client.get(endpoint).json()) == 2
    assert client.get(f"{endpoint}/{original['id']}/download").content == old_pdf
    assert "New product description." not in client.get(f"{endpoint}/{original['id']}/download?format=md").text


def test_audience_selection_cannot_leak_an_unselected_audience(client, engine):
    brand = make_brand(client, "Notes")
    store_map(engine, brand["id"], segment(name="Repair shops"), segment(name="Private audience"))
    endpoint = f"/api/brands/{brand['id']}/reports"
    result = client.post(endpoint, json={"audience": "Repair shops", "sections": ["audiences"]})
    assert result.status_code == 201, result.text
    body = client.get(f"{endpoint}/{result.json()['id']}/download?format=md").text
    assert "Repair shops" in body and "Private audience" not in body
    assert client.post(endpoint, json={"audience": "Not mapped", "sections": ["audiences"]}).status_code == 422


@pytest.mark.parametrize("options", [{"sections": []}, {"sections": ["business", "business"]},
    {"sections": ["research"]}, {"detail": "made-up"}, {"sections": ["billing"]}, {"refresh": True}])
def test_invalid_or_unavailable_selection_never_launches_work(client, provider, options):
    brand = make_brand(client, "Notes")
    response = client.post(f"/api/brands/{brand['id']}/reports", json=options)
    assert response.status_code == 422
    assert provider.requests == []


def test_empty_brand_has_no_downloadable_empty_report(client):
    brand = make_brand(client, "Notes")
    endpoint = f"/api/brands/{brand['id']}/reports"
    assert client.post(endpoint, json={}).status_code == 422
    assert client.get(endpoint).json() == []


def test_saved_report_is_hidden_from_other_accounts_and_other_brands(request, engine, provider):
    client = request.getfixturevalue("locked_client")
    first = as_account(client, "first-report@example.com")
    second = as_account(client, "second-report@example.com")
    brand = client.post("/api/brands", json={"name": "Private brand"}, headers=first).json()
    knowledge(engine, brand["id"])
    endpoint = f"/api/brands/{brand['id']}/reports"
    report = client.post(endpoint, json={"sections": ["business"]}, headers=first).json()
    for path in (endpoint, endpoint + "/options", f"{endpoint}/{report['id']}/download"):
        assert client.get(path, headers=second).status_code == 404
    assert client.post(endpoint, json={}, headers=second).status_code == 404
    other = client.post("/api/brands", json={"name": "Other brand"}, headers=first).json()
    assert client.get(f"/api/brands/{other['id']}/reports/{report['id']}/download", headers=first).status_code == 404
    with Session(engine) as db:
        assert all(u.runs_used == 0 for u in db.exec(select(User)))
    assert provider.requests == []


def test_missing_reports_and_unsupported_formats(client, engine):
    brand = make_brand(client, "Notes")
    assert client.get(f"/api/brands/{uuid4()}/reports").status_code == 404
    assert client.get(f"/api/brands/{brand['id']}/reports/{uuid4()}/download").status_code == 404
    assert client.get(f"/api/brands/{brand['id']}/reports/{uuid4()}/download?format=html").status_code == 422


def test_html_in_stored_text_is_not_interpreted_as_markup(client, engine):
    brand = make_brand(client, "A <brand> & partners")
    knowledge(engine, brand["id"], '<script>alert("hello")</script> and <b>literal</b>')
    endpoint = f"/api/brands/{brand['id']}/reports"
    response = client.post(endpoint, json={"sections": ["business"]})
    assert response.status_code == 201, response.text
    raw = client.get(f"{endpoint}/{response.json()['id']}/download").content
    assert '<script>alert("hello")</script>' in PdfReader(io.BytesIO(raw)).pages[0].extract_text()


def test_review_symbols_are_preserved_with_embedded_font_coverage(client, engine):
    from reportlab.pdfbase import pdfmetrics

    brand = make_brand(client, "Reviews")
    knowledge(engine, brand["id"], "Rated ★★★★★ by a reviewer.")
    endpoint = f"/api/brands/{brand['id']}/reports"
    report = client.post(endpoint, json={"sections": ["business"]}).json()
    raw = client.get(f"{endpoint}/{report['id']}/download").content
    assert "★★★★★" in PdfReader(io.BytesIO(raw)).pages[0].extract_text()
    assert pdfmetrics.getFont("ReportSans").face.charToGlyph[ord("★")] != 0


def test_private_s3_cache_contract(monkeypatch, engine, client):
    import boto3
    from botocore.stub import Stubber

    from app.core.config import get_settings

    s3 = boto3.client("s3", region_name="eu-west-3", aws_access_key_id="test", aws_secret_access_key="test")
    monkeypatch.setattr(get_settings(), "report_bucket", "private-report-tests")
    monkeypatch.setattr(storage, "client", lambda: s3)
    row = BrandReport(brand_id=uuid4(), fingerprint="f" * 64, payload={})
    with Stubber(s3) as stub:
        stub.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404,
                              expected_params={"Bucket": "private-report-tests", "Key": storage.key(row, "pdf")})
        assert storage.read(row, "pdf") is None
        stub.add_response("put_object", {}, {"Bucket": "private-report-tests", "Key": storage.key(row, "pdf"),
            "Body": b"report", "ContentType": "application/pdf", "ServerSideEncryption": "AES256"})
        storage.write(row, "pdf", b"report", "application/pdf")
        stub.assert_no_pending_responses()


def test_refresh_during_report_preparation_cannot_mix_version_and_content(client, engine):
    from app.models.brand import Brand
    from app.reports.builder import ReportBuilder
    from app.schemas.report import ReportOptions

    brand = make_brand(client, "Notes")
    knowledge(engine, brand["id"])
    with Session(engine) as db:
        builder = ReportBuilder(db, db.get(Brand, UUID(brand["id"])))
        knowledge(engine, brand["id"], "New findings during export.", 2)
        with pytest.raises(ValueError, match="analyses changed"):
            builder.build(ReportOptions(sections=["business"]))


def test_oversized_snapshot_is_refused_without_creating_history(client, engine, monkeypatch):
    brand = make_brand(client, "Notes")
    knowledge(engine, brand["id"])
    monkeypatch.setattr("app.reports.builder.MAX_REPORT_CHARS", 50)
    endpoint = f"/api/brands/{brand['id']}/reports"
    response = client.post(endpoint, json={"sections": ["business"]})
    assert response.status_code == 422 and "too large" in response.json()["detail"]
    assert client.get(endpoint).json() == []


def test_s3_cache_miss_and_failure_regenerate_from_snapshot(client, engine, monkeypatch):
    brand = make_brand(client, "Notes")
    knowledge(engine, brand["id"])
    endpoint = f"/api/brands/{brand['id']}/reports"
    report = client.post(endpoint, json={"sections": ["business"]}).json()
    original = client.get(f"{endpoint}/{report['id']}/download").content

    def unavailable(*args, **kwargs):
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "Unavailable"}}, "GetObject")

    monkeypatch.setattr(storage, "read", unavailable)
    monkeypatch.setattr(storage, "write", unavailable)
    assert client.get(f"{endpoint}/{report['id']}/download").content == original
    with Session(engine) as db:
        row = db.get(BrandReport, UUID(report["id"]))
        assert str(row.id) in storage.key(row, "pdf")
        assert str(row.brand_id) in storage.key(row, "pdf")
