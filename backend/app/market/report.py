"""The market analysis as one document a person can read, forward and act on.

Everything in it already exists in the product, spread over four tabs and
written for somebody auditing the pipeline. This module is selection and
wording only: no model call, no web request and no new judgment. A sentence
here is either a stored finding with its quotation and link, or a plain
statement of what was not established.
"""

from collections.abc import Sequence
from datetime import UTC, datetime

from app.knowledge.artifacts import KnowledgeArtifacts
from app.market.audience_research import AudienceResearch
from app.market.demand import AudienceSegment, DemandMap, buyer_quotes
from app.market.radar import MarketSnapshot

_MAX_QUOTE_CHARS = 320
_MAX_OPEN_GROUND = 8


def plain_status(segment: AudienceSegment) -> str:
    """One audience's standing in the words a buyer of this report would use."""
    assessment = segment.assessment
    quotes = buyer_quotes(segment)
    if assessment.priority == "incompatible":
        return "Ruled out - the product does not cover something this audience requires"
    if assessment.priority == "explore_first":
        return "Supported - buyers describe this need on more than one site"
    if assessment.priority == "review_first":
        return "Supported, with a contrary source to read first"
    if quotes:
        return f"Early signal - {quotes} buyer quotation(s), all from one site"
    return "Assumption - no buyer has been found saying this yet"


def _quote(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _MAX_QUOTE_CHARS else text[: _MAX_QUOTE_CHARS - 1].rstrip() + "…"


def _business(artifacts: KnowledgeArtifacts | None) -> list[str]:
    if artifacts is None:
        return ["The business has not been read yet. Add its website and compile it first."]
    business, offer = artifacts.business, artifacts.offer
    lines = [business.what_it_does or "No description was established from the material."]
    for label, value in (("Category", business.category), ("How it sells", business.business_model),
                         ("Free entry", offer.free_entry), ("How people buy", offer.purchase_motion)):
        if value:
            lines.append(f"- **{label}:** {value}")
    lines.append(f"- **Facts on file:** {len(artifacts.evidence.entries)}, each with the sentence that proves it")
    return lines


def _audiences(demand: DemandMap | None, researched: set[str]) -> list[str]:
    if demand is None or not demand.segments:
        return ["No audience has been mapped yet."]
    lines: list[str] = []
    chosen = demand.recommended
    if chosen is not None:
        lines += [f"**Start with: {chosen.name}**", "", plain_status(chosen) + ".", ""]
        for label, value in (("Who", chosen.organization or chosen.who), ("What they do today", chosen.workflow),
                             ("What they need", chosen.need), ("Who decides", chosen.buyer_role)):
            if value:
                lines.append(f"- **{label}:** {value}")
        lines.append("")
    lines += ["| Audience | Standing | Researched |", "| --- | --- | --- |"]
    for segment in demand.ranked:
        name = segment.name.replace("|", "/")
        lines.append(f"| {name} | {plain_status(segment)} | {'Yes' if segment.name in researched else 'No'} |")
    return lines


def _research(research: AudienceResearch) -> list[str]:
    urls = {source.id: source.final_url for source in research.sources}

    def cited(source_id: str, quote: str) -> str:
        return f'  - "{_quote(quote)}" - {urls.get(source_id, "source no longer listed")}'

    lines = [f"### {research.audience_name}", ""]
    if not (research.problems or research.buyer_phrases):
        lines.append(
            f"{len(research.sources)} page(s) were read and no buyer was found describing a problem in "
            "their own words. Treat this audience as an assumption."
        )
        return lines
    if research.problems:
        lines.append("**Problems buyers describe**")
        lines.append("")
        for problem in research.problems:
            sites = f"{problem.corroboration} independent site(s)" if problem.corroboration else "not corroborated"
            lines.append(f"- {problem.statement} ({sites})")
            lines += [cited(item.source_id, item.quote) for item in problem.evidence[:3]]
        lines.append("")
    if research.buyer_phrases:
        lines.append("**Their words**")
        lines.append("")
        lines += [f'- "{_quote(phrase.text)}" - {urls.get(phrase.evidence.source_id, "")}'.rstrip(" -")
                  for phrase in research.buyer_phrases]
        lines.append("")
    for title, items in (("What makes them start looking", research.triggers),
                         ("What they want instead", research.desired_outcomes)):
        if items:
            lines.append(f"**{title}**")
            lines.append("")
            lines += [f"- {item.text}" for item in items]
            lines.append("")
    return lines


def _competitors(snapshot: MarketSnapshot | None) -> list[str]:
    if snapshot is None or not snapshot.rivals:
        return ["No competitor has been scanned yet."]
    lines: list[str] = []
    for rival in snapshot.rivals:
        if not rival.verified:
            continue
        lines.append(f"### {rival.name}")
        lines.append("")
        for label, value in (("Their promise", rival.promise or rival.one_liner), ("Who they say it is for", rival.icp),
                             ("Pricing", rival.pricing), ("Free entry", rival.free_entry)):
            if value:
                lines.append(f"- **{label}:** {value}")
        lines.append(f"- **Checked claims:** {len(rival.claims.claims)}; customer proof shown: {len(rival.proof_shown)}")
        lines.append("")
    unread = [rival.name for rival in snapshot.rivals if not rival.verified]
    if unread:
        lines.append("**Not read:** " + ", ".join(unread) + ". Their sites could not be fetched, so nothing "
                     "below compares against them.")
        lines.append("")
    open_ground = snapshot.positioning.open_ground
    if open_ground:
        lines.append("**Things you say that no competitor read here says**")
        lines.append("")
        lines += [f"- {reading.proposition}" for reading in open_ground[:_MAX_OPEN_GROUND] if reading.proposition]
        lines.append("")
        lines.append("These are questions to check, not proof that a competitor cannot do the same.")
    return lines


def _limits(
    demand: DemandMap | None, snapshot: MarketSnapshot | None, researched: set[str],
) -> list[str]:
    lines: list[str] = []
    if demand is not None:
        missing = [item.name for item in demand.ranked
                   if item.name not in researched and item.assessment.priority != "incompatible"]
        if missing:
            lines.append(f"- {len(missing)} audience(s) have not been researched and remain assumptions.")
    if snapshot is not None:
        unread = [rival.name for rival in snapshot.rivals if not rival.verified]
        if unread:
            lines.append(f"- {len(unread)} competitor(s) could not be read: {', '.join(unread)}.")
    lines.append("- A quotation shows that somebody said it. It does not show how many buyers agree, "
                 "or that they would pay.")
    lines.append("- Nothing here was measured on real sends: no reply, click or purchase data exists yet.")
    return lines


def render_report(
    brand_name: str,
    artifacts: KnowledgeArtifacts | None,
    snapshot: MarketSnapshot | None,
    demand: DemandMap | None,
    researches: Sequence[AudienceResearch] = (),
    *,
    now: datetime | None = None,
) -> str:
    researched = {item.audience_name for item in researches}
    stamp = (now or datetime.now(UTC)).date().isoformat()
    sections: list[tuple[str, list[str]]] = [
        ("The business", _business(artifacts)),
        ("Who to target first", _audiences(demand, researched)),
    ]
    if researches:
        body: list[str] = []
        for research in researches:
            body += _research(research)
            body.append("")
        sections.append(("What buyers say", body))
    sections += [
        ("Competitors", _competitors(snapshot)),
        ("What this analysis does not establish", _limits(demand, snapshot, researched)),
    ]
    parts = [f"# Market analysis - {brand_name}", "", f"Generated {stamp}. Every quotation was read on the page linked beside it."]
    for title, lines in sections:
        parts += ["", f"## {title}", "", *lines]
    text = "\n".join(parts)
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text.rstrip() + "\n"
