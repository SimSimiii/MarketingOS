import httpx
import pytest

from app.ingestion.loaders.html_extract import extract_content, extract_links
from app.ingestion.loaders.public_content import content_issues
from app.ingestion.loaders.site_crawler import SiteCrawler


def test_inert_offer_and_destination_are_not_published_material():
    html = ('<main><h1>Sale coming soon</h1><p>Join the public waiting list.</p>'
            '<a href="/current">Current offer</a></main>'
            '<template><p>Sale active: 25% off</p><a href="/inactive">Buy now</a></template>')
    body = extract_content(html)[2]
    assert "coming soon" in body
    assert "25%" not in body
    assert extract_links(html, "https://example.test/") == ["https://example.test/current"]


@pytest.mark.asyncio
async def test_crawler_reads_active_rendered_instance_and_discards_inert_recipe():
    html = ('<main><h1>Carry goods</h1><p>' + 'Published product information. ' * 9
            + '</p></main><template><p>Sale active: 25% off</p></template>')
    calls = []

    async def render(url, original):
        calls.append(url)
        return original.replace("<h1>Carry goods</h1>", "<h1>Sale coming soon</h1>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, text=html))) as client:
        docs = await SiteCrawler(client, max_pages=1, renderer=render).crawl("https://example.test/")
    assert len(calls) == 1
    assert "coming soon" in docs[0].content
    assert "25%" not in docs[0].content
    assert docs[0].metadata["web_extraction_version"] == 2


def test_unresolved_values_request_rendering_without_interpreting_documented_code():
    assert "unresolved_template_values" in content_issues("Dimensions: #[sku.dimensions.height]")
    assert not content_issues("Example:\n```html\n#[sku.dimensions.height]\n```")
