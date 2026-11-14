"""The analysis leaves the product as a file, scoped like every other market route."""

from uuid import uuid4

from fastapi.testclient import TestClient

from tests.api.test_audience import make_brand, segment, store_map


def test_the_report_downloads_as_markdown_and_names_the_mapped_audience(client: TestClient, engine):
    brand = make_brand(client, "Helpdesk")
    store_map(engine, brand["id"], segment())

    response = client.get(f"/api/market/{brand['id']}/report.md")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert "attachment" in response.headers["content-disposition"]
    body = response.content.decode("utf-8")
    assert body.startswith("# Market analysis - Helpdesk")
    assert "**Start with: Independent repair shops**" in body


def test_the_report_of_an_unknown_brand_is_a_404(client: TestClient):
    assert client.get(f"/api/market/{uuid4()}/report.md").status_code == 404
