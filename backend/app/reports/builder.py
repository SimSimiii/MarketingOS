"""Select existing findings without promoting hypotheses to verified facts."""

from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

from app.knowledge.artifacts import Grounding
from app.market.report import plain_status
from app.models.brand import Brand
from app.repositories.knowledge_artifact_repository import KnowledgeArtifactRepository
from app.schemas.report import (
    ReportAvailability,
    ReportCitation,
    ReportData,
    ReportItem,
    ReportOptions,
    ReportSection,
    ReportSectionAvailability,
)
from app.services.market_service import MarketService

TITLES = {
    "business": "Product and capabilities",
    "offer": "Offer and buying options",
    "evidence": "Facts and proof on file",
    "audiences": "Audiences to consider",
    "research": "What buyers say",
    "arguments": "Arguments for your audience",
    "competitors": "Competitors and positioning",
}
MAX_REPORT_CHARS = 240_000


def public_url(value: str) -> str:
    try:
        parsed = urlsplit(value)
        if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not any(c.isspace() for c in value):
            return value
    except ValueError:
        pass
    return ""


def citation(source: str, quote: str = "", label: str = "Source") -> ReportCitation:
    return ReportCitation(label=label if public_url(source) else source or label,
                          url=public_url(source), quote=quote)


class ReportBuilder:
    def __init__(self, session, brand: Brand):
        self.session = session
        self.brand = brand
        service = self.service = MarketService(session)
        self.knowledge_row = KnowledgeArtifactRepository(session).latest_for_brand(brand.id)
        self.scan_row = service.store.latest_scan_row(brand.id)
        self.map_row = service.store.latest_map_row(brand.id)
        self.artifacts = service.artifacts_for(brand.id)
        self.market = service.snapshot(brand.id)
        self.demand = service.demand(brand.id)
        self.researches = {}
        self.research_rows = {}
        for row in service.store.latest_researches(brand.id):
            found = service.store.latest_research(brand.id, str(row.payload.get("audience_name", "")))
            if found is not None:
                self.researches[found[1].audience_name] = found[1]
                self.research_rows[found[1].audience_name] = found[0]
        self.audiences = {a.name: a for a in self.demand.ranked} if self.demand else {}
        self.names = list(dict.fromkeys([*self.audiences, *self.researches]))
        self.dossiers = {name: service.relevance_status(brand.id, name) for name in self.researches}

    def availability(self, audience: str | None = None) -> ReportAvailability:
        if audience is not None and audience not in self.names:
            raise ValueError("Choose an audience currently available for this brand.")
        names = [audience] if audience else self.names
        present = {
            "business": bool(self.artifacts),
            "offer": bool(self.artifacts and (self.artifacts.offer.plans or self.artifacts.offer.free_entry
                                             or self.artifacts.offer.calls_to_action or self.artifacts.offer.purchase_motion)),
            "evidence": bool(self.artifacts and self.artifacts.evidence.entries),
            "audiences": bool(self.audiences),
            "research": any(n in self.researches for n in names),
            "arguments": any(n in self.dossiers and self.dossiers[n].status == "current" for n in names),
            "competitors": bool(self.market),
        }
        reasons = {
            "business": "Compile product knowledge first.", "offer": "Compile product knowledge first.",
            "evidence": "No evidence has been compiled yet.", "audiences": "No audience map is available yet.",
            "research": "No current research is available for this audience selection.",
            "arguments": "A current relevance dossier is needed for this audience selection.",
            "competitors": "No market scan is available yet.",
        }
        default = self.demand.recommended.name if self.demand and self.demand.recommended else None
        return ReportAvailability(audiences=self.names, default_audience=default, sections=[
            ReportSectionAvailability(key=key, title=title, available=present[key],
                                      reason="" if present[key] else reasons[key])
            for key, title in TITLES.items()
        ])

    def build(self, options: ReportOptions) -> ReportData:
        available = self.availability(options.audience)
        chosen = options.sections or [s.key for s in available.sections if s.available]
        unavailable = [s for s in available.sections if s.key in chosen and not s.available]
        if unavailable:
            raise ValueError(unavailable[0].reason)
        if not chosen:
            raise ValueError("There are no stored analyses to export yet.")
        names = [options.audience] if options.audience else self.names
        sections = [self._section(key, names, options.detail == "summary") for key in TITLES if key in chosen]
        versions = {}
        for key, row in (("knowledge", self.knowledge_row), ("market", self.scan_row), ("audience_map", self.map_row)):
            needed = {"knowledge": {"business", "offer", "evidence", "arguments"},
                      "market": {"competitors", "arguments"}, "audience_map": {"audiences", "research", "arguments"}}
            if row is not None and needed[key].intersection(chosen):
                versions[key] = f"{row.id}:v{row.version}"
        for name in names:
            row = self.research_rows.get(name)
            if row is not None and {"research", "arguments"}.intersection(chosen):
                versions[f"research:{name}"] = f"{row.id}:v{row.version}"
            status = self.dossiers.get(name)
            if status and status.dossier_id and "arguments" in chosen:
                versions[f"dossier:{name}"] = f"{status.dossier_id}:v{status.generation_version}:{status.status}"
        data = ReportData(brand_name=self.brand.name, website=public_url(self.brand.website_url or ""),
                          generated_at=datetime.now(UTC), options=options.model_copy(update={"sections": chosen}),
                          source_versions=versions, sections=sections)
        if len(data.model_dump_json()) > MAX_REPORT_CHARS:
            raise ValueError("This report is too large. Choose a summary, one audience or fewer sections.")
        self._check_versions(chosen, names)
        return data

    def _check_versions(self, chosen, names):
        """A background refresh must not mix a new version id with old findings."""
        store = self.service.store
        current = {
            "market": store.latest_scan_row(self.brand.id),
            "audience_map": store.latest_map_row(self.brand.id),
        }
        original = {"market": self.scan_row, "audience_map": self.map_row}
        if {"business", "offer", "evidence", "arguments"}.intersection(chosen):
            current["knowledge"] = KnowledgeArtifactRepository(self.session).latest_for_brand(self.brand.id)
            original["knowledge"] = self.knowledge_row
        for name in names:
            if {"research", "arguments"}.intersection(chosen):
                current[f"research:{name}"] = store.latest_research_row(self.brand.id, name)
                original[f"research:{name}"] = self.research_rows.get(name)
        if any(getattr(row, "id", None) != getattr(original[key], "id", None) for key, row in current.items()):
            raise ValueError("Your analyses changed while preparing this report. Refresh and export again.")

    def _section(self, key, names, summary):
        a = self.artifacts
        basis = f"Knowledge v{a.version}, compiled {a.compiled_at.date().isoformat()}" if a else "Stored analysis"
        items = []
        notes = []
        limit = 2 if summary else 500
        if key == "business":
            items.append(ReportItem(title=a.business.company_name or self.brand.name, text=a.business.what_it_does))
            for fact in ([] if summary else a.business.facts):
                p = fact.provenance
                items.append(ReportItem(text=fact.statement, status={
                    Grounding.GROUNDED: "Documented in the supplied material",
                    Grounding.INFERRED: "Inference to assess", Grounding.USER_STATED: "Supplied by the user",
                    Grounding.VENDOR_CLAIM: "Company claim about the buyer",
                }[fact.grounding], sources=[citation(p.source, p.quote)] if p else []))
        elif key == "offer":
            for title, text in (("Entry offer", a.offer.free_entry), ("Buying process", a.offer.purchase_motion)):
                if text:
                    items.append(ReportItem(title=title, text=text, status="From the stored offer analysis"))
            for plan in a.offer.plans[:limit]:
                p = plan.provenance
                items.append(ReportItem(title=plan.name, text="; ".join(filter(None, [plan.price, *plan.includes])),
                                        sources=[citation(p.source, p.quote)] if p else []))
            for action in a.offer.calls_to_action[:limit]:
                items.append(ReportItem(title=action.label, text=action.intent or "Documented next step",
                    sources=[citation(urljoin(self.brand.website_url or "", action.url or ""), label="Destination")]))
        elif key == "evidence":
            for entry in a.evidence.entries[:limit]:
                terms = []
                if entry.context:
                    terms = list(dict.fromkeys(filter(None, [entry.context.conditions, entry.context.temporal_scope,
                                                            entry.context.limitations])))
                items.append(ReportItem(title=entry.kind.value.replace("_", " ").capitalize(),
                    text=entry.claim + ("\nConditions: " + "; ".join(terms) if terms else ""),
                    status="User-attested" if entry.user_attested else "Captured claim; retain its source scope",
                    sources=[citation(entry.source, entry.verbatim)]))
            notes.append(f"Showing {min(limit, len(a.evidence.entries))} of {len(a.evidence.entries)} stored evidence entries.")
        elif key == "audiences":
            basis = f"Audience map v{self.map_row.version}, captured {self.map_row.created_at.date().isoformat()}" if self.map_row else "Stored audience map"
            for name in names:
                audience = self.audiences.get(name)
                if audience is None:
                    continue
                items.append(ReportItem(title=name, text="\n".join(filter(None, [audience.who,
                    f"Need: {audience.need}" if audience.need else "",
                    f"Current workflow: {audience.workflow}" if audience.workflow else "",
                    *audience.assessment.reasons[:limit]])), status=plain_status(audience),
                    sources=[citation(e.url, e.quote, "Audience evidence") for e in audience.assessment.evidence[:limit]]))
            notes.append("Audience fit and buyer quotations do not establish demand, audience size or willingness to pay.")
        elif key == "research":
            basis = "Stored research versions and collection dates shown for each audience"
            for name in names:
                research = self.researches.get(name)
                if research is None:
                    notes.append(f"{name}: no current audience research is available.")
                    continue
                source_map = {s.id: s for s in research.sources}
                items.append(ReportItem(title=name, text=f"Research collected {research.researched_at.date().isoformat()}; "
                    f"{len(research.sources)} sources. Historical accounts describe their authors, not every recipient."))
                for problem in research.problems[:limit]:
                    refs = []
                    for e in problem.evidence:
                        source = source_map.get(e.source_id)
                        if source:
                            refs.append(citation(source.final_url, e.quote,
                                f"Source published {source.published_date}" if source.published_date else "Publication date unknown"))
                    items.append(ReportItem(text=problem.statement,
                        status=f"{problem.grounding.value.replace('_', ' ').capitalize()}; {problem.corroboration} independent site(s)", sources=refs))
                for phrase in research.buyer_phrases[:limit]:
                    source = source_map.get(phrase.evidence.source_id)
                    items.append(ReportItem(title="Buyer wording", text=phrase.text,
                        sources=[citation(source.final_url, phrase.evidence.quote)] if source else []))
                if not summary:
                    notes += research.interpretation_warnings
                else:
                    notes.append("Several problems may come from the same author. Source dates do not establish current market demand.")
        elif key == "arguments":
            basis = "Current relevance dossiers at the time of this export"
            for name in names:
                status = self.dossiers.get(name)
                if status is None or status.status != "current" or status.dossier is None:
                    notes.append(f"{name}: no current dossier. Its arguments are not included.")
                    continue
                dossier = status.dossier
                items.append(ReportItem(title=name, text=dossier.orientation,
                    status=f"Dossier v{status.generation_version}, built {dossier.built_at.date().isoformat()}"))
                evidence = {e.id: e for e in dossier.evidence}
                for rank in [r for r in dossier.ranked_relevance if r.band in {"LEAD", "SUPPORT"}][:limit]:
                    entry = evidence.get(rank.evidence_id)
                    if entry:
                        items.append(ReportItem(title=entry.claim, text=rank.why,
                            status="Suggested lead argument" if rank.band == "LEAD" else "Supporting argument",
                            sources=[citation(entry.source, entry.verbatim)]))
                for objection in dossier.segment_objections[:limit]:
                    items.append(ReportItem(title=objection.objection, text=objection.answer,
                        status=f"Objection: {objection.grounding.value.replace('_', ' ')}", sources=[citation(evidence[e].source, evidence[e].verbatim)
                        for e in objection.evidence_ids if e in evidence]))
                for silence in dossier.silences:
                    notes.append(silence.question or silence.reason)
                if dossier.first_email_scope:
                    notes += dossier.first_email_scope.excluded_promises
        elif key == "competitors":
            basis = f"Market scan v{self.scan_row.version}, captured {self.market.taken_at.date().isoformat()}" if self.scan_row else "Stored market scan"
            for rival in self.market.rivals[:limit]:
                items.append(ReportItem(title=rival.name,
                    text="\n".join(filter(None, [rival.promise or rival.one_liner,
                        f"Pricing: {rival.pricing}" if rival.pricing else "", f"Entry offer: {rival.free_entry}" if rival.free_entry else ""])),
                    status="Profile captured" if rival.verified else "Not profiled; no comparison established",
                    sources=[citation(rival.url, label="Competitor website")]))
            for reading in self.market.positioning.open_ground[:limit]:
                if reading.proposition:
                    items.append(ReportItem(title="Difference to investigate", text=reading.proposition,
                        status="Unmatched in the profiles read; exclusivity is not established"))
            notes.append(f"{len(self.market.rivals)} competitor profile(s) in this scan. This is not exhaustive market coverage.")
        if summary:
            notes = notes[:2]
            notes.append("Summary selection. The full report includes additional findings and qualifications.")
        return ReportSection(key=key, title=TITLES[key], basis=basis, items=items,
                             notes=list(dict.fromkeys(filter(None, notes))))
