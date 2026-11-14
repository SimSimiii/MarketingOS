"""The analysis report is stored findings in plain words, with their sources."""

from datetime import UTC, datetime

from app.knowledge.artifacts import Grounding
from app.market.audience_research import (
    AudienceProblem,
    AudienceResearch,
    BuyerPhrase,
    EvidenceReference,
    SourceReference,
    SourceTier,
)
from app.market.claims import Claim, ClaimAxis, ClaimSet
from app.market.demand import AudienceSegment, DemandMap, MapAssessment, MapEvidence
from app.market.positioning import build
from app.market.radar import MarketSnapshot
from app.market.report import plain_status, render_report
from app.market.rivals import RivalProfile

QUOTE = "We retype every warranty claim from the inbox into a spreadsheet before lunch."


def audience(name: str, quotes: int = 0, **assessment) -> AudienceSegment:
    return AudienceSegment(name=name, who="a small shop", need="Stop retyping claims", assessment=MapAssessment(
        evidence=[MapEvidence(claim="Need", quote=f"quote {i}", url="https://forum.example/t", kind="need")
                  for i in range(quotes)], **assessment))


def research(name: str, *, empty: bool = False) -> AudienceResearch:
    source = SourceReference(id="S1", requested_url="https://forum.example/t", final_url="https://forum.example/t",
                             tier=SourceTier.BUYER_VOICE, fetched_at=datetime.now(UTC), content_hash="x")
    reference = EvidenceReference(source_id="S1", quote=QUOTE)
    return AudienceResearch(
        audience_name=name, candidate_kind="core", sources=[source],
        problems=[] if empty else [AudienceProblem(statement="Claims are retyped by hand.", evidence=[reference],
                                                   grounding=Grounding.GROUNDED, corroboration=1)],
        buyer_phrases=[] if empty else [BuyerPhrase(text="retype every warranty claim", evidence=reference)],
    )


def test_each_standing_reads_as_a_sentence_not_a_pipeline_label():
    assert plain_status(audience("a")) == "Assumption - no buyer has been found saying this yet"
    assert plain_status(audience("a", 2)) == "Early signal - 2 buyer quotation(s), all from one site"
    assert plain_status(audience("a", priority="explore_first")).startswith("Supported - buyers describe")
    assert plain_status(audience("a", priority="incompatible")).startswith("Ruled out")


def test_the_report_names_a_first_audience_quotes_buyers_with_links_and_states_its_limits():
    def claim(text: str) -> Claim:
        return Claim(text=text, verbatim=text, axis=ClaimAxis.SPEED)

    rivals = [
        RivalProfile(name="Qwilr", url="https://qwilr.example", verified=True, promise="Proposals that close",
                     claims=ClaimSet(claims=[claim("Proposals in minutes")])),
        RivalProfile(name="PandaDoc", url="https://pandadoc.example"),
    ]
    snapshot = MarketSnapshot(rivals=rivals, positioning=build(ClaimSet(claims=[claim("Signed in 17 minutes")]), rivals))
    demand = DemandMap(segments=[audience("Untouched"), audience("Repair shops", 2)])

    report = render_report("Helpdesk", None, snapshot, demand,
                           [research("Repair shops"), research("Untouched", empty=True)],
                           now=datetime(2026, 11, 13, tzinfo=UTC))

    assert report.startswith("# Market analysis - Helpdesk\n\nGenerated 2026-11-13.")
    assert "**Start with: Repair shops**" in report
    assert "| Repair shops | Early signal - 2 buyer quotation(s), all from one site | Yes |" in report
    assert f'  - "{QUOTE}" - https://forum.example/t' in report
    assert '- "retype every warranty claim" - https://forum.example/t' in report
    # An audience that was researched and yielded nothing says so instead of vanishing.
    assert "no buyer was found describing a problem in their own words" in report
    assert "### Qwilr" in report and "- **Their promise:** Proposals that close" in report
    assert "**Not read:** PandaDoc." in report and "### PandaDoc" not in report
    assert "- 1 competitor(s) could not be read: PandaDoc." in report
    assert "no reply, click or purchase data exists yet" in report
    assert "hypothesis" not in report.lower() and "\n\n\n" not in report


def test_an_empty_brand_still_produces_a_readable_document():
    report = render_report("New brand", None, None, None)
    assert "The business has not been read yet" in report
    assert "No audience has been mapped yet." in report and "No competitor has been scanned yet." in report
