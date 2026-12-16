"""The Knowledge Compiler: raw material in, cited artifacts out.

Compilation happens once per business and is read by every campaign after it,
which is what makes it worth spending real model time on. It is also the only
role in the system allowed to reach outside the prompt for information.

Two rules make its output trustworthy downstream. First, every factual entry
must quote the text that supports it. Second - and this is the part a prompt
alone cannot deliver - code checks those quotes actually appear in the source
before the entry is kept. A compiler that hallucinates a testimonial would
otherwise poison every campaign written afterwards, and it would do it
invisibly, because nothing further down ever sees the original page.
"""

import asyncio
import hashlib
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from app.ai.model_router import ModelTier
from app.ingestion.loaders.html_extract import (
    is_entry_product_page,
    is_service_conditions_page,
    product_page_slug,
)
from app.ingestion.loaders.public_content import content_issues
from app.knowledge.artifacts import (
    AudienceModel,
    BusinessProfile,
    Gap,
    GapReport,
    KnowledgeArtifacts,
    OfferSheet,
    VoiceProfile,
)
from app.knowledge.corpus import Document, SourceCorpus, collapse, contains_quote, fold
from app.knowledge.ledger import (
    Evidence,
    EvidenceContext,
    EvidenceKind,
    EvidenceLedger,
    EvidenceStrength,
    preserve_billing_uncertainty,
)
from app.knowledge.quoted_terms import retain_billing_links, with_question
from app.knowledge.taxonomy import FactCategory, classify
from app.runtime.exceptions import ModelRuntimeError
from app.runtime.model_session import ModelSession

logger = logging.getLogger("marketingos.knowledge")

ROLE_ID = "knowledge_compiler"

#: How much material one evidence-extraction call reads. Small enough that the
#: model can hold every page in attention while quoting from it - accuracy of
#: the quote is the entire product of this pass.
_EVIDENCE_BATCH_CHARS = 14_000
_PROFILE_DIGEST_CHARS = 40_000
_PROFILE_OFFER_CHARS = 9_000
_AUDIENCE_DIGEST_CHARS = 24_000
_VOICE_DIGEST_CHARS = 20_000

#: Ceiling on everything the evidence pass reads, across every call.
#:
#: There has to be one, because the number of calls this pass makes is now
#: driven by how much material there is rather than by how many documents
#: there are - which is the point, and is also how a single 20 MB upload
#: could otherwise turn one compile into an open cheque. Generous against the
#: real case: a full crawl at the default twelve pages plus a couple of
#: uploaded documents is well inside it. Whatever it cuts off is reported.
_EVIDENCE_TOTAL_CHARS = 240_000

#: Ceiling on what the evidence pass reads from any *one* source when the
#: corpus has several. Four readings.
#:
#: Measured on a first-use run from a homepage: a changelog was 74% of the
#: nine crawled pages, the pass made 17 deep readings, produced 1,511 facts
#: and the run hit its deadline with no email. One long page should not be
#: able to buy most of a compile. A changelog or blog index is newest-first,
#: so the part kept is the part still true. A corpus that *is* one document -
#: an uploaded handbook - keeps the whole total, and what the bound cuts off
#: is reported like any other unread material.
_EVIDENCE_DOCUMENT_CHARS = 56_000

#: Above this many facts the audience pass reads a ranked, one-line-per-fact
#: view of the ledger instead of the full provenance of every entry. The same
#: run sent that pass an 886,632-character prompt.
_AUDIENCE_EVIDENCE_CAP = 120

#: Evidence readings in flight at once. The same order of concurrency the loop
#: already runs elsewhere - a bake-off reads four candidates by three personas
#: at the same time - so this is not new pressure on the CLI, and it turns the
#: longest serial stretch in a run into a handful of rounds.
_EVIDENCE_CONCURRENCY = 4

_BLOCK_SPLIT_RE = re.compile(r"\n\s*\n")

#: Shortest quote that can support a claim. Below this the "verbatim" is a
#: fragment that would match almost any page.
_MIN_QUOTE_CHARS = 12


class _OfferConflict(BaseModel):
    summary: str
    evidence_ids: list[str] = Field(default_factory=list)


class _ProfilePass(BaseModel):
    business: BusinessProfile
    offer: OfferSheet
    offer_conflicts: list[_OfferConflict] = Field(default_factory=list)


class _FirstCampaignProfile(_ProfilePass):
    audience: AudienceModel = Field(default_factory=AudienceModel)


class _EvidenceDraft(BaseModel):
    """One candidate fact, before code has checked its quote is real."""

    kind: EvidenceKind = EvidenceKind.FEATURE
    claim: str
    verbatim: str
    document_id: str = ""
    strength: EvidenceStrength = EvidenceStrength.MODERATE
    #: Which shelf of the knowledge base this belongs on. A plain string
    #: rather than the enum on purpose: an unrecognised value here must cost
    #: one entry's classification, not the whole batch. Anything the model
    #: does not answer, or answers wrongly, is classified in code instead -
    #: see `_shelf`.
    category: str = ""
    context: EvidenceContext | None = None


class _EvidencePass(BaseModel):
    entries: list[_EvidenceDraft] = Field(default_factory=list)


class _VoicePass(BaseModel):
    voice: VoiceProfile


class _AudiencePass(BaseModel):
    audience: AudienceModel


ProgressHook = Callable[[str, str], None]


class KnowledgeCompiler:
    """Turns a SourceCorpus into the artifacts every campaign is written from."""

    def __init__(self, session: ModelSession, *, compact: bool = False) -> None:
        self._session = session
        self._compact = compact

    async def compile(
        self,
        corpus: SourceCorpus,
        on_progress: ProgressHook | None = None,
    ) -> KnowledgeArtifacts:
        def progress(stage: str, message: str) -> None:
            if on_progress is not None:
                on_progress(stage, message)

        if corpus.is_empty:
            # Nothing to read is a legitimate state - the user may have given
            # only a product description. Say so in the artifacts rather than
            # inventing a business.
            return KnowledgeArtifacts(
                gaps=GapReport(gaps=[_NO_MATERIAL_GAP]),
                notes=["The user provided no website, document or image to read."],
            )

        # Voice and evidence are independent. The profile uses the verified
        # commercial excerpts so its compact digest cannot silently replace
        # a published term with a guess. The number of calls stays the same.
        progress(
            "reading",
            f"Reading {len(corpus.documents)} document(s): what the business is, every fact "
            "the copy may claim, and how the company sounds",
        )
        evidence_task = asyncio.create_task(self._evidence(corpus))

        async def profile_from_evidence() -> _ProfilePass:
            ledger, _ = await evidence_task
            return await self._profile(corpus, ledger)

        readings = [
            asyncio.create_task(profile_from_evidence()),
            evidence_task,
            asyncio.create_task(self._voice(corpus)),
        ]
        try:
            profile, evidence, voice = await asyncio.gather(*readings)
        except BaseException:
            # gather alone leaves siblings spending quota after a fatal pass fails.
            # Drain them before reporting failure or allowing another compilation.
            for reading in readings:
                reading.cancel()
            await asyncio.gather(*readings, return_exceptions=True)
            raise
        ledger, intake = evidence
        progress(
            "evidence",
            f"{len(ledger.entries)} fact(s) the copy may claim, from "
            f"{intake.readings} reading(s)"
            + (
                f" - {intake.unverifiable} candidate(s) were dropped because their quote is "
                "not really in the source"
                if intake.unverifiable
                else ""
            ),
        )

        progress("audience", "Working out who buys this and why they hesitate")
        profile.offer, rejected_guarantees = profile.offer.ground_guarantees(ledger)
        if isinstance(profile, _FirstCampaignProfile):
            audience = profile.audience
            for objection in audience.objections:
                objection.evidence_ids = []
        else:
            audience = await self._audience(corpus, profile, ledger)

        artifacts = KnowledgeArtifacts(
            business=profile.business,
            offer=profile.offer,
            evidence=ledger,
            voice=voice,
            audience=audience,
            source_document_ids=[document.id for document in corpus.documents],
            notes=intake.notes() + [
                f"Offer terms need confirmation ({', '.join(ids)}): {conflict.summary.strip()[:400]}"
                for conflict in profile.offer_conflicts[:4]
                if conflict.summary.strip()
                and len(ids := sorted(set(conflict.evidence_ids) & ledger.ids)) >= 2
            ] + ([
                (f"{len(rejected_guarantees)} unverified offer guarantee summary item(s) omitted; "
                 "consult the source-scoped Evidence Ledger for offer conditions.")
            ] if rejected_guarantees else []),
        )
        artifacts.gaps = find_gaps(artifacts, sources=corpus.documents)
        progress(
            "compiled",
            f"Knowledge compiled: {len(ledger.entries)} facts, "
            f"{len(audience.segments)} segment(s), {len(artifacts.gaps.unanswered)} gap(s)",
        )
        return artifacts

    # -------------------------------------------------------------- passes

    async def _profile(self, corpus: SourceCorpus, ledger: EvidenceLedger) -> _ProfilePass:
        commercial = sorted(
            (entry for entry in ledger.entries
             if entry.kind in {EvidenceKind.PRICE, EvidenceKind.GUARANTEE}
             or entry.category == FactCategory.COMMERCIAL
             or (entry.context is not None and entry.context.claim_scope == "offer")),
            key=lambda entry: entry.kind is not EvidenceKind.PRICE,
        )
        excerpts: list[str] = []
        remaining = _PROFILE_OFFER_CHARS
        for entry in commercial:
            excerpt = EvidenceLedger(entries=[entry]).render()
            if len(excerpt) + 2 <= remaining:
                excerpts.append(excerpt)
                remaining -= len(excerpt) + 2
        return await self._session.structured(
            role=ROLE_ID,
            tier=ModelTier.BALANCED,
            template="knowledge_profile",
            variables={"material": corpus.digest(18_000 if self._compact else _PROFILE_DIGEST_CHARS),
                       "compact": self._compact, "commercial_evidence": "\n\n".join(excerpts),
                       "product_focus": corpus.product_focus},
            task="Read the material and write down what this business is and what it sells.",
            schema=_FirstCampaignProfile if self._compact else _ProfilePass,
        )

    async def _evidence(self, corpus: SourceCorpus) -> tuple[EvidenceLedger, "_Intake"]:
        """Every reading of the material, extracted and then verified.

        The readings are independent - each one sees its own pages and quotes
        from them - so they are made concurrently. They used to run one after
        another, which on a normal twelve-page site is seven serial deep-tier
        calls, several minutes of a run in which nothing else can start,
        for exactly the same answer and exactly the same money.

        Ids are assigned afterwards, in reading order, so a compile of the
        same material twice produces the same E1..En however the calls
        happened to return.
        """
        plan = _readings(corpus, _EVIDENCE_BATCH_CHARS, 28_000 if self._compact else _EVIDENCE_TOTAL_CHARS,
                         balanced=self._compact)
        gate = asyncio.Semaphore(_EVIDENCE_CONCURRENCY)

        async def extract(batch: list["_Reading"]) -> list[_EvidenceDraft] | BaseException:
            material = "\n\n".join(reading.render() for reading in batch)
            async with gate:
                try:
                    result = await self._session.structured(
                        role=ROLE_ID,
                        tier=ModelTier.BALANCED,
                        template="knowledge_evidence",
                        variables={"material": material, "compact": self._compact,
                                   "product_focus": corpus.product_focus},
                        task=(
                            "List every checkable fact in these documents. Quote the exact "
                            "supporting text for each one and give the document id it came from."
                        ),
                        schema=_EvidencePass,
                    )
                except ModelRuntimeError as exc:
                    # One reading that never came back costs the facts on those
                    # pages, not the compile - and a compile is the artifact
                    # every future campaign for this business is written from,
                    # so finishing with a smaller ledger and saying so beats
                    # failing and starting over.
                    logger.warning("knowledge compiler: one reading did not come back - %s", exc)
                    return exc
            return result.entries

        results = await asyncio.gather(*(extract(batch) for batch in plan.batches))

        entries: list[Evidence] = []
        normalized: dict[str, str] = {}
        intake = _Intake(readings=len(plan.batches), unread=plan.unread)
        for batch, drafts in zip(plan.batches, results, strict=True):
            if isinstance(drafts, BaseException):
                intake.failed_readings += 1
                continue
            by_id = {reading.document.id: reading.document for reading in batch}
            for draft in drafts:
                document = by_id.get(draft.document_id)
                if not draft.document_id:
                    # Missing metadata can be recovered only from a unique
                    # matching document in this reading, never another batch.
                    matches = []
                    for candidate in by_id.values():
                        if candidate.id not in normalized:
                            normalized[candidate.id] = fold(candidate.content)
                        if _quote_in_normalized(draft.verbatim, normalized[candidate.id]):
                            matches.append(candidate)
                    document = matches[0] if len(matches) == 1 else None
                if document is not None and document.id not in normalized:
                    normalized[document.id] = fold(document.content)
                haystack = normalized[document.id] if document is not None else ""
                intake.proposed += 1
                if not _quote_in_normalized(draft.verbatim, haystack):
                    intake.unverifiable += 1
                    logger.info(
                        "knowledge compiler: dropped unverifiable evidence %r", draft.claim[:80]
                    )
                    continue
                claim = collapse(draft.claim)
                verbatim = collapse(with_question(draft.verbatim, document)) if document else collapse(draft.verbatim)
                context = draft.context.model_copy(deep=True) if draft.context else None
                if context is not None:
                    # Model assertions about verification never certify themselves.
                    context.verification = "quote_verified_in_material"
                entries.append(
                    Evidence(
                        id=f"E{len(entries) + 1}",
                        kind=draft.kind,
                        claim=claim,
                        verbatim=verbatim,
                        source=document.source if document else "",
                        document_id=document.id if document else None,
                        strength=draft.strength,
                        category=_shelf(draft, claim, verbatim),
                        context=context,
                    )
                )
                if document is not None:
                    entries[-1] = preserve_billing_uncertainty(entries[-1], document.content)
        for batch in plan.batches:
            for reading in batch:
                # Only inspect the material within this compilation's read budget.
                retain_billing_links(Document(id=reading.document.id, title=reading.document.title,
                    source=reading.document.source, content=reading.text), entries)
        return EvidenceLedger(entries=entries), intake

    async def _voice(self, corpus: SourceCorpus) -> VoiceProfile:
        """Learn the company's voice from copy it actually published.

        Exemplars are the payload here, so an exemplar that is not verbatim is
        worse than none - it would teach a writer to sound like a model's idea
        of this company. Unverified ones are dropped, and a profile left with
        no exemplars is honestly reported as the house default.
        """
        result = await self._session.structured(
            role=ROLE_ID,
            tier=ModelTier.BALANCED,
            template="knowledge_voice",
            variables={"material": corpus.digest(_VOICE_DIGEST_CHARS)},
            task="Describe how this company writes, and quote passages that show it.",
            schema=_VoicePass,
        )
        voice = result.voice
        normalized_corpus = fold(corpus.text)
        voice.exemplars = [
            collapse(passage, 600)
            for passage in voice.exemplars
            if _quote_in_normalized(passage, normalized_corpus)
        ][:5]
        if not voice.exemplars:
            default = VoiceProfile.house_default()
            # Keep whatever the model could observe about register even when
            # no quotable passage survived - it is still better than nothing.
            default.tone = voice.tone or default.tone
            return default
        voice.learned = True
        return voice

    async def _audience(
        self, corpus: SourceCorpus, profile: _ProfilePass, ledger: EvidenceLedger
    ) -> AudienceModel:
        result = await self._session.structured(
            role=ROLE_ID,
            tier=ModelTier.DEEP,
            template="knowledge_audience",
            variables={
                "business": profile.business.render(),
                "offer": profile.offer.render(),
                "evidence": (
                    ledger.render() if len(ledger.entries) <= _AUDIENCE_EVIDENCE_CAP
                    else ledger.slice_for([], cap=_AUDIENCE_EVIDENCE_CAP).render_compact()
                ),
                "material": corpus.digest(_AUDIENCE_DIGEST_CHARS),
            },
            task=(
                "Work out who actually buys this, what they are trying to get done, and the "
                "real reasons they would not buy."
            ),
            schema=_AudiencePass,
        )
        audience = result.audience
        # An objection pointing at evidence that does not exist would send a
        # writer looking for an answer it cannot find.
        known = ledger.ids
        for objection in audience.objections:
            objection.evidence_ids = [id_ for id_ in objection.evidence_ids if id_ in known]
        return audience


def _shelf(draft: _EvidenceDraft, claim: str, verbatim: str) -> FactCategory:
    """Which shelf a fact lands on: the model's answer if it gave a real one.

    The model read the whole page and knows that "we never train on your data"
    is a trust fact rather than a technical one, which a lexicon over that one
    sentence cannot. It also costs nothing to ask - it is another field in a
    call that was already being made. But it is a model, so the answer is a
    suggestion: anything unrecognised falls through to the classifier, which
    is deterministic and never wrong in an interesting way.
    """
    try:
        return FactCategory(draft.category.strip().lower())
    except ValueError:
        return classify(f"{claim} {verbatim}", str(draft.kind))


# ---------------------------------------------------------------------- gaps

_NO_MATERIAL_GAP = Gap(
    id="G-material",
    missing="No website, document or image was provided",
    impact="every specific in the copy would have to be invented - it will read as generic",
    question="What is your website, or what can you upload about the product?",
    severity="blocking",
)


def find_gaps(artifacts: KnowledgeArtifacts, *, sources: list[Document] | None = None) -> GapReport:
    """What is missing, computed rather than asked of a model.

    A gap only belongs here if it changes the copy. "No employee count" is
    trivia; "no price anywhere in the material" decides whether an email can
    name one, so it is a gap.
    """
    gaps: list[Gap] = [gap for gap in artifacts.gaps.gaps if gap.id.startswith("G-source-")] if sources is None else []
    messages = {
        "dynamic_values_missing": "Dynamic values are missing; prices and plan conditions remain unreadable",
        "navigation_only": "Only navigation was captured, not the page's substantive content",
        "partial_crawl": "Some linked source pages could not be read; the corpus is partial",
    }
    seen_issues: set[tuple[str, str]] = set()
    for document in sources or []:
        for issue in {*document.source_issues, *content_issues(document.content)} & messages.keys():
            key = (document.source, issue)
            if key in seen_issues:
                continue
            seen_issues.add(key)
            gaps.append(Gap(
                id="G-source-" + hashlib.sha256((document.source + issue).encode()).hexdigest()[:12],
                missing=messages[issue] + ": " + document.source,
                impact="Use only the readable captured facts; do not infer missing prices, features or proof.",
                question="Can this source be supplied in a readable form or its missing details verified?",
                severity="significant",
            ))

    priced = (
        any(plan.price for plan in artifacts.offer.plans)
        or bool(artifacts.offer.free_entry)
        or bool(artifacts.evidence.of_kind(EvidenceKind.PRICE))
    )
    if not priced:
        gaps.append(
            Gap(
                id="G-price",
                missing="No price or free-entry terms found",
                impact="emails cannot name a price, a trial length or a risk reversal",
                question="What does it cost, and is there a free trial or free tier?",
                severity="significant",
            )
        )
    if not artifacts.offer.calls_to_action:
        gaps.append(
            Gap(
                id="G-cta",
                missing="No action a reader can actually be asked to take",
                impact="every email would have to end on a vague ask",
                question="What should a reader do next - start a trial, book a demo, reply?",
                severity="blocking",
            )
        )
    if not artifacts.evidence.of_kind(EvidenceKind.TESTIMONIAL, EvidenceKind.CUSTOMER):
        gaps.append(
            Gap(
                id="G-proof",
                missing="No customer names, quotes or case studies found",
                impact="the copy can describe the product but cannot prove anyone uses it",
                question="Which customers or quotes may we name?",
                severity="significant",
            )
        )
    if not artifacts.evidence.of_kind(EvidenceKind.METRIC):
        gaps.append(
            Gap(
                id="G-numbers",
                missing=("No customer result classified as a usable metric"
                         if any(entry.context and entry.context.claim_scope == "customer_outcome"
                                for entry in artifacts.evidence.entries)
                         else "No measurable results found"),
                impact="emails may describe documented capabilities but cannot invent measured outcomes",
                question="What measurable result do customers get, and how do you know?",
                severity="significant",
            )
        )
    if not artifacts.voice.learned:
        gaps.append(
            Gap(
                id="G-voice",
                missing="No existing copy to learn the brand voice from",
                impact="the emails will sound competent but not like this company",
                question="Can you share two or three emails or posts you have sent?",
                severity="minor",
            )
        )
    if not artifacts.audience.segments:
        gaps.append(
            Gap(
                id="G-audience",
                missing="Who buys this could not be established from the material",
                impact="the copy is written to a guess",
                question="Who is your best customer, in one sentence?",
                severity="blocking",
            )
        )
    return GapReport(gaps=gaps)


# ------------------------------------------------------------------ internals


@dataclass(frozen=True)
class _Reading:
    """One slice of one document, as one extraction call will see it."""

    document: Document
    text: str
    #: Which slice of the document this is, and how many there are. Told to
    #: the model so it does not report a sentence as the start of a page when
    #: it is the middle of one.
    part: int = 1
    parts: int = 1

    def render(self) -> str:
        where = (
            f' part="{self.part} of {self.parts}"' if self.parts > 1 else ""
        )
        return (
            f'<document id="{self.document.id}" title="{self.document.title}"{where}>\n'
            f"{self.text}\n</document>"
        )


@dataclass
class _Intake:
    """What the evidence pass read, proposed and kept.

    Recorded because every one of these numbers used to be invisible. A
    compile that read half a page, or threw away a third of what it found
    because the quotes did not match, produced a thin ledger and a thin
    campaign, and looked exactly like a business with little to say.
    """

    readings: int = 0
    failed_readings: int = 0
    proposed: int = 0
    unverifiable: int = 0
    #: Characters of material the reading budget could not reach.
    unread: int = 0

    @property
    def kept(self) -> int:
        return self.proposed - self.unverifiable

    def notes(self) -> list[str]:
        notes: list[str] = []
        if self.unverifiable:
            notes.append(
                f"{self.unverifiable} of {self.proposed} candidate fact(s) were discarded "
                "because the quote supporting them could not be found in the source."
            )
        if self.failed_readings:
            notes.append(
                f"{self.failed_readings} of {self.readings} reading(s) of the material did not "
                "come back - facts on those pages are missing from this compile."
            )
        if self.unread:
            notes.append(
                f"{self.unread:,} characters of material were past the reading budget and were "
                "not read."
            )
        return notes


def _split(text: str, budget: int) -> list[str]:
    """One document's text in pieces no larger than `budget`, cut on blank
    lines so a piece never starts mid-sentence."""
    if len(text) <= budget:
        return [text]
    pieces: list[str] = []
    current: list[str] = []
    size = 0
    for block in _BLOCK_SPLIT_RE.split(text):
        if not block.strip():
            continue
        if size and size + len(block) > budget:
            pieces.append("\n\n".join(current))
            current, size = [], 0
        # A single block over budget is cut where it has to be: the
        # alternative is one call carrying a whole book.
        while len(block) > budget:
            pieces.append(block[:budget])
            block = block[budget:]
        current.append(block)
        size += len(block) + 2
    if current:
        pieces.append("\n\n".join(current))
    return pieces


@dataclass(frozen=True)
class _ReadingPlan:
    """Every call the evidence pass will make, and what it could not reach."""

    batches: list[list[_Reading]]
    unread: int = 0


def _compact_priority(document: Document) -> int:
    path = urlparse(document.source).path.strip("/")
    if not path or path in {"en", "fr", "de", "es"}:
        return 0
    if re.search(r"(?:pricing|prices|plans|tarifs)", path, re.IGNORECASE):
        return 1
    if is_entry_product_page(document.source):
        return 2
    if is_service_conditions_page(document.source):
        return 3
    return 4 if product_page_slug(document.source) else 5


def _compact_page_readings(documents: list[Document], budget: int, total: int) -> _ReadingPlan:
    """Give the offer and its conditions room in the compact call budget."""
    # A full-size first slice can contain only navigation and still crowd out
    # all other offers. Start product slices at the main heading when present.
    # Keep contiguous text so ordinary quote validation still applies.
    excerpt_size = max(1, min(4_000, budget // 3))
    readings: list[_Reading] = []
    for document in documents:
        start = 0
        if product_page_slug(document.source) or is_service_conditions_page(document.source):
            heading = re.search(r"^# [^\n]+", document.content, re.MULTILINE)
            if heading:
                start = heading.start()
        text = document.content[start:start + _EVIDENCE_DOCUMENT_CHARS]
        pieces: list[str] = []
        while text:
            end = min(len(text), excerpt_size)
            if end < len(text):
                paragraph_end = text.rfind("\n\n", end * 3 // 4, end)
                if paragraph_end > 0:
                    end = paragraph_end + 2
            pieces.append(text[:end])
            text = text[end:]
        readings.extend(_Reading(document, piece, part, len(pieces))
                        for part, piece in enumerate(pieces, start=1) if piece.strip())
    batches: list[list[_Reading]] = [[] for _ in range((total + budget - 1) // budget)]
    remaining = [min(budget, total - index * budget) for index in range(len(batches))]
    for reading in sorted(readings, key=lambda item: item.part):
        index = next((index for index, size in enumerate(remaining) if size >= len(reading.text)), None)
        if index is not None:
            batches[index].append(reading)
            remaining[index] -= len(reading.text)
    unread = sum(len(document.content) for document in documents) - (total - sum(remaining))
    return _ReadingPlan([batch for batch in batches if batch], unread=unread)


def _readings(corpus: SourceCorpus, budget: int, total: int, *, balanced: bool = False) -> _ReadingPlan:
    """Every call the evidence pass will make, and what each one reads.

    A document longer than one call's budget used to be *truncated* to it -
    `document.content[:budget]` - so everything past 14,000 characters was
    never read by this pass on any code path, ever. That is the same "all or
    nothing" failure the corpus module was written to remove, still living in
    the one pass whose entire product is the facts the copy may claim, and it
    bit hardest on exactly the pages worth reading: a long pricing table, a
    customers page with eight case studies, an uploaded PDF.

    Long documents are now read in several passes instead. The whole thing is
    bounded by `total`, because a 20 MB upload should cost a compile rather
    than an open cheque, and whatever the bound cuts off is reported rather
    than dropped silently.
    """
    readings: list[_Reading] = []
    spent = 0
    unread = 0
    documents = list(corpus.documents)
    if balanced:
        documents.sort(key=_compact_priority)
        if (any(is_service_conditions_page(document.source) for document in documents)
                or sum(bool(product_page_slug(document.source)) for document in documents) >= 2):
            return _compact_page_readings(documents, budget, total)
    candidates = []
    share = _EVIDENCE_DOCUMENT_CHARS if len(documents) > 1 else total
    for document in documents:
        pieces = _split(document.content, budget)
        taken = 0
        for index, piece in enumerate(pieces, start=1):
            if taken and taken + len(piece) > share:
                unread += sum(len(rest) for rest in pieces[index - 1:])
                break
            taken += len(piece)
            candidates.append(_Reading(document=document, text=piece, part=index, parts=len(pieces)))
    if balanced:
        # Read the first section of each source before another long section
        # from one page. Retain exact text and the ordinary verification path.
        candidates.sort(key=lambda reading: reading.part > 1)
    for reading in candidates:
        if spent + len(reading.text) > total:
            unread += len(reading.text)
            continue
        spent += len(reading.text)
        readings.append(reading)
    if unread:
        logger.warning(
            "knowledge compiler: %d characters past the %d-character reading budget", unread, total
        )

    # One call per reading where a document needed splitting; several small
    # documents share a call, which is what keeps a twelve-page site to a
    # handful of calls rather than twelve.
    batches: list[list[_Reading]] = []
    current: list[_Reading] = []
    size = 0
    for reading in readings:
        if current and size + len(reading.text) > budget:
            batches.append(current)
            current, size = [], 0
        current.append(reading)
        size += len(reading.text)
    if current:
        batches.append(current)
    # Fill the holes left by source-order packing, without cutting any reading
    # or widening either budget. Keep the existing order when packing buys no
    # call reduction, and never pay more calls for the heuristic.
    packed: list[list[_Reading]] = []
    sizes: list[int] = []
    for reading in sorted(readings, key=lambda item: -len(item.text)):
        fitting = [index for index, size in enumerate(sizes) if size + len(reading.text) <= budget]
        if fitting:
            index = max(fitting, key=lambda item: sizes[item])
            packed[index].append(reading)
            sizes[index] += len(reading.text)
        else:
            packed.append([reading])
            sizes.append(len(reading.text))
    if len(packed) < len(batches):
        order = {id(reading): index for index, reading in enumerate(readings)}
        batches = [sorted(batch, key=lambda item: order[id(item)]) for batch in packed]
    if balanced:
        # Compact compilation retains its two extraction calls at most, even
        # if whole source sections leave packing gaps.
        cap = max(1, (total + budget - 1) // budget)
        unread += sum(len(reading.text) for batch in batches[cap:] for reading in batch)
        batches = batches[:cap]
    return _ReadingPlan(batches=batches, unread=unread)


def _quote_is_real(quote: str, haystack: str) -> bool:
    """Is this quote actually in the source, ignoring how it was typeset?

    Loaders reflow text (markdown conversion, PDF extraction), so an exact
    match is too strict; a normalized substring is the honest test.

    Typography is normalized for the same reason whitespace is, and it was
    the more expensive of the two. Published pages come out of a CMS with
    curly quotes, curly apostrophes and en dashes; a model asked to quote one
    back answers in plain ASCII about half the time. Every one of those was a
    real fact, correctly quoted, thrown away here for a character - and the
    entries it hit hardest were testimonials, which is the one kind of
    evidence the preflight will stop a whole run for the lack of.
    """
    return _quote_in_normalized(quote, fold(haystack))


def _quote_in_normalized(quote: str, haystack: str) -> bool:
    """Reuse a normalized source across all its candidate facts."""
    needle = fold(quote)
    if len(needle) < _MIN_QUOTE_CHARS:
        return False
    return contains_quote(quote, haystack, normalized=True)
