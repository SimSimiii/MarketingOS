"""The distilled knowledge every campaign is written from.

The old system put raw website markdown in front of every model call, newest
document first, truncated at four thousand characters each. That is the wrong
shape twice over: the writer re-reads a navigation menu on every call and pays
for it, and a pricing table halfway down a long page never reaches any model
at all.

These artifacts are what replaces it. Source material is read once, distilled
into six small structured documents, and those are what get inlined into
prompts - in full, because they are small by construction. Every factual entry
carries the quote that supports it, so nothing downstream has to take the
compiler's word for anything.

They belong to the business, not to one campaign: the second campaign for the
same product starts from everything the first one learned.
"""

import hashlib
import re
from collections import Counter
from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.ingestion.loaders.site_identity import same_page
from app.knowledge.corpus import fold
from app.knowledge.ledger import (
    MAX_EVIDENCE_IN_PROMPT,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    EvidenceStrength,
    value_of,
)
from app.knowledge.product_scope import is_product_subject


class Grounding(StrEnum):
    """Where a statement came from. The distinction is the whole reason to
    trust an artifact: a persona the compiler reasoned its way to is useful,
    but it must never be presented to a writer as something the company said."""

    GROUNDED = "grounded"
    INFERRED = "inferred"
    USER_STATED = "user_stated"
    #: Quoted from the company's own material, and about somebody else.
    #: A pricing page quoted for what this product costs is grounded; the same
    #: page quoted for what the buyer finds painful is the company asserting a
    #: pain, which is a claim and not an observation. See `AudienceModel`.
    VENDOR_CLAIM = "vendor_claim"


class Provenance(BaseModel):
    source: str = ""
    quote: str = ""
    document_id: str | None = None
    evidence_id: str = ""
    source_kind: Literal["unknown", "vendor_copy", "customer_voice", "case_study"] = "unknown"


class Fact(BaseModel):
    statement: str
    grounding: Grounding = Grounding.INFERRED
    provenance: Provenance | None = None

    def render(self) -> str:
        mark = {Grounding.GROUNDED: "", Grounding.INFERRED: " (inferred)",
                Grounding.USER_STATED: " (the user told us)",
                Grounding.VENDOR_CLAIM: " (company claim about the buyer)"}[
            self.grounding
        ]
        return f"{self.statement}{mark}"


def _render_facts(facts: list[Fact], empty: str) -> str:
    return "\n".join(f"- {fact.render()}" for fact in facts) or f"- {empty}"


def _render_list(items: list[str], empty: str) -> str:
    return "\n".join(f"- {item}" for item in items) or f"- {empty}"


_WORD_RE = re.compile(r"[a-z0-9]+")

#: How many meaningful words two descriptions of a person must share before
#: they are taken to be the same person. Two is enough for "solo founder with
#: early traction" to find "Founder with Early Traction Building First AI
#: Feature" and low enough that it costs nothing when a brief names its
#: segment outright, which is the normal case.
_MIN_SEGMENT_OVERLAP = 2

#: Words that appear in every description of every buyer and so carry no
#: signal about which buyer is meant.
_STOPWORDS = frozenset(
    {
        "with", "that", "this", "their", "they", "them", "from", "have", "having",
        "into", "your", "yours", "about", "using", "used", "when", "what", "who",
        "whose", "which", "been", "being", "some", "someone", "people", "person",
        "team", "teams", "company", "companies", "business", "businesses",
        "customer", "customers", "user", "users", "product", "products",
    }
)


def _significant_words(text: str) -> set[str]:
    return {
        word
        for word in _WORD_RE.findall(text.lower())
        if len(word) > 3 and word not in _STOPWORDS
    }


#: "4.83/5", "5/5", "4,5 / 5". Out of five only: that is how shops publish a
#: rating, and "9/10" in a page of prose is as often a date as a score.
_RATING_RE = re.compile(r"(?<![\d/])(\d(?:[.,]\d+)?)\s*/\s*5\b(?!/)")
#: The lowest review worth quoting at a buyer.
_MIN_REVIEW_STARS = 4


def _stars(entry: Evidence) -> float | None:
    """The score out of five this entry states, if it states one."""
    match = _RATING_RE.search(entry.verbatim)
    return float(match.group(1).replace(",", ".")) if match else None


# ------------------------------------------------------------------- business


class BusinessProfile(BaseModel):
    """What this company is, in enough detail to stop a writer being generic."""

    company_name: str = ""
    what_it_does: str = ""
    category: str = ""
    business_model: str = ""
    facts: list[Fact] = Field(default_factory=list)
    #: The words this company actually uses about itself. Copy that reuses
    #: them sounds like the company; copy that invents synonyms sounds like
    #: an agency that skimmed the site.
    vocabulary: list[str] = Field(default_factory=list)

    def render(self) -> str:
        return (
            f"Company: {self.company_name or 'not named in the material'}\n"
            f"What it does: {self.what_it_does or 'unclear from the material'}\n"
            f"Category: {self.category or 'unclear'}\n"
            f"Business model: {self.business_model or 'unclear'}\n"
            f"Established facts:\n{_render_facts(self.facts, 'nothing established')}\n"
            f"Words they use about themselves: "
            f"{', '.join(self.vocabulary) or 'none captured'}"
        )


# ---------------------------------------------------------------------- offer


class Plan(BaseModel):
    name: str
    price: str = ""
    includes: list[str] = Field(default_factory=list)
    id: str = ""
    provenance: Provenance | None = None

    @property
    def reference_id(self) -> str:
        return self.id or "offer_" + hashlib.sha256(self.name.encode()).hexdigest()[:12]


class CallToAction(BaseModel):
    """Something a reader can actually be asked to do.

    An email that asks for a demo when the product is self-serve is worse than
    a weak email: it sends the reader somewhere that does not exist. Writers
    may only ask for things on this list.
    """

    label: str
    intent: str = ""
    url: str | None = None
    id: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    provenance: Provenance | None = None

    @property
    def reference_id(self) -> str:
        return self.id or "action_" + hashlib.sha256(
            f"{self.label}\n{self.url or ''}".encode()
        ).hexdigest()[:12]


class OfferSheet(BaseModel):
    plans: list[Plan] = Field(default_factory=list)
    free_entry: str = ""
    guarantees: list[str] = Field(default_factory=list)
    calls_to_action: list[CallToAction] = Field(default_factory=list)
    purchase_motion: str = ""

    def ground_guarantees(self, ledger: EvidenceLedger) -> tuple["OfferSheet", list[str]]:
        """Keep source wording, including its conditions, instead of a free paraphrase.

        A ledger claim is itself a summary. Only its actual quotation licenses
        a guarantee; lexical similarity would accept inverted upgrade terms.
        """
        result = self.model_copy(deep=True)
        result.guarantees = []
        rejected: list[str] = []

        def source_terms(entry):
            context = entry.context
            return "; ".join(dict.fromkeys(filter(None, (
                entry.verbatim, context.conditions if context else "",
                context.temporal_scope if context else "", context.limitations if context else "",
            ))))

        def quotation_matches(proposed, entry):
            wanted = fold(proposed).rstrip(".! ")
            quoted = fold(entry.verbatim)
            if len(wanted) < 12:
                return False
            if wanted in quoted or wanted == fold(source_terms(entry)).rstrip(".! "):
                return True
            # Retrieval may recognise an ordinary paraphrase, but the output
            # is ALWAYS the complete source wording, never the proposed text.
            # The summary and the ledger's claim cannot license one another.
            stop = {"the", "a", "an", "on", "for", "of", "and", "or", "our", "your", "its",
                    "in", "to", "at", "is", "are", "be", "with"}

            def words(text):
                return {word[:-1] if len(word) > 4 and word.endswith("s") else word
                        for word in re.findall(r"[a-z0-9]+", text) if word not in stop}

            first, second = words(wanted), words(quoted)
            negatives = {"no", "not", "never", "without", "unless", "except", "only"}
            numbers = set(re.findall(r"\d+(?:[.,]\d+)?", wanted))
            return (len(first) >= 3 and len(first & second) / len(first) >= 0.8
                    and first & negatives <= second
                    and numbers <= set(re.findall(r"\d+(?:[.,]\d+)?", quoted)))

        for proposed in self.guarantees:
            matches = [entry for entry in ledger.entries
                       if quotation_matches(proposed, entry)
                       and entry.kind in {EvidenceKind.GUARANTEE, EvidenceKind.PRICE,
                                          EvidenceKind.FEATURE}
                       and entry.context is not None
                       and entry.context.claim_scope in {"offer", "capability"}
                       and entry.context.source_kind not in {
                           "third_party", "vendor_comparison", "customer_statement"}]
            if not matches:
                rejected.append(proposed)
                continue
            # Preserve the full source condition, even if the proposed summary
            # quoted only the appealing clause before "if" or "unless".
            entry = min(matches, key=lambda item: len(item.verbatim))
            terms = source_terms(entry)
            if terms not in result.guarantees:
                result.guarantees.append(terms)
        return result, rejected

    def recover_prices(self, ledger: EvidenceLedger) -> "OfferSheet":
        """Fill unambiguous blanks from cited prices, including older artifacts.

        Never replace a published value, combine plans or invent a period.
        """
        result = self.model_copy(deep=True)
        money = re.compile(r"(?:[$€£]\s?\d[\d,.]*(?:\s*(?:/\s*(?:month|mo|year|yr)|per\s+(?:month|year)))?)", re.IGNORECASE)
        for plan in result.plans:
            if plan.price or not plan.name.strip():
                continue
            candidates = []
            for entry in ledger.entries:
                if entry.kind is not EvidenceKind.PRICE:
                    continue
                if entry.context is None or entry.context.claim_scope != "offer":
                    continue
                matches = list(money.finditer(entry.verbatim))
                if not matches:
                    continue
                prefix = entry.verbatim[:matches[0].start()]
                named_plans = {other.name for other in result.plans if re.search(
                    r"(?<!\w)" + re.escape(other.name) + r"(?!\w)", prefix, re.IGNORECASE)}
                if named_plans != {plan.name}:
                    continue
                if entry.context and entry.context.source_kind in {"third_party", "vendor_comparison"}:
                    continue
                amounts = list(dict.fromkeys(match.group().rstrip(".,") for match in matches))
                if len(amounts) == 1:
                    candidates.append((amounts[0], entry))
            if len({value for value, _ in candidates}) != 1:
                continue
            value, evidence = candidates[0]
            conditions = "; ".join(dict.fromkeys(filter(None, (
                evidence.context.conditions, evidence.context.temporal_scope,
                evidence.context.limitations,
            )))) if evidence.context else ""
            plan.price = value + (f" ({conditions})" if conditions else "")
            plan.provenance = Provenance(source=evidence.source, quote=evidence.verbatim,
                                         document_id=evidence.document_id, evidence_id=evidence.id,
                                         source_kind="vendor_copy")
        return result

    def render(self) -> str:
        plans = "\n".join(
            f"- [{plan.reference_id}] {plan.name}: {plan.price or 'price not published'}"
            + (f" - includes {', '.join(plan.includes)}" if plan.includes else "")
            for plan in self.plans
        ) or "- no plans or prices found in the material"
        ctas = "\n".join(
            f"- [{cta.reference_id}] {cta.label}" + (f" ({cta.intent})" if cta.intent else "")
            + (f" -> {cta.url}" if cta.url else "")
            for cta in self.calls_to_action
        ) or "- none found - ask only for a reply"
        return (
            f"Plans:\n{plans}\n"
            f"Free entry: {self.free_entry or 'none found'}\n"
            f"Guarantees: {', '.join(self.guarantees) or 'none found'}\n"
            f"How people buy: {self.purchase_motion or 'unclear'}\n"
            f"Actions a reader can be asked to take:\n{ctas}"
        )


# ---------------------------------------------------------------------- voice


class VoiceProfile(BaseModel):
    """How this company sounds, learned from its own copy where any exists.

    `exemplars` matter more than every adjective in this model put together.
    Telling a writer "warm but direct" produces the average of every email
    ever written; showing it three paragraphs the company actually sent
    produces that company's voice.
    """

    learned: bool = False
    tone: str = ""
    rhythm: str = ""
    person: str = ""
    greetings: list[str] = Field(default_factory=list)
    sign_offs: list[str] = Field(default_factory=list)
    exemplars: list[str] = Field(default_factory=list)
    prefer_words: list[str] = Field(default_factory=list)
    avoid_words: list[str] = Field(default_factory=list)

    @classmethod
    def house_default(cls) -> "VoiceProfile":
        """What the system sounds like when the user gave it nothing to learn
        from. Recorded as an explicit artifact rather than left implicit in a
        prompt, so the user can see the choice that was made for them."""
        return cls(
            learned=False,
            tone="plain and direct - one person writing to one person, no marketing register",
            rhythm="short opening line, paragraphs of one to three lines, varied sentence length",
            person="first person singular, signed by a name or the product team",
            greetings=["Hi there,"],
            sign_offs=["- the team"],
        )

    def render(self) -> str:
        exemplars = "\n\n".join(f"    {passage}" for passage in self.exemplars)
        learned = (
            "Learned from copy this company actually sent."
            if self.learned
            else "No existing copy was provided - this is the system default, not their voice."
        )
        block = (
            f"{learned}\n"
            f"Register: {self.tone}\n"
            f"Rhythm: {self.rhythm}\n"
            f"Person: {self.person}\n"
            f"Greetings they use: {', '.join(self.greetings) or 'none captured'}\n"
            f"Sign-offs they use: {', '.join(self.sign_offs) or 'none captured'}\n"
        )
        if self.prefer_words:
            block += f"Words they reach for: {', '.join(self.prefer_words)}\n"
        if self.avoid_words:
            block += f"Words they never use: {', '.join(self.avoid_words)}\n"
        if exemplars:
            block += f"\nPassages they actually sent - match this, do not describe it:\n\n{exemplars}"
        return block


# ------------------------------------------------------------------- audience


class Sophistication(StrEnum):
    """How much the reader already knows. It decides where an email can start:
    a product-aware reader does not need the problem explained, and explaining
    it anyway is how an email loses them in the first two lines."""

    UNAWARE = "unaware"
    PROBLEM_AWARE = "problem_aware"
    SOLUTION_AWARE = "solution_aware"
    PRODUCT_AWARE = "product_aware"
    MOST_AWARE = "most_aware"


#: What a reader at each awareness stage does not need explained, and what
#: they do. The stage is decided by the compiler and used by the strategist,
#: but the sentence that makes it actionable belongs next to the enum: telling
#: a writer "sophistication: solution_aware" communicates nothing a writer can
#: act on, and it is the one line that decides where an email may open.
_WHERE_TO_START: dict["Sophistication", str] = {
    "unaware": (
        "They do not know they have this problem. Name what is happening to them before "
        "you name anything else - and never assume they are looking for a fix."
    ),
    "problem_aware": (
        "They know the problem and have not gone looking for a fix. Do not explain the "
        "problem back to them; show that it is solvable at all."
    ),
    "solution_aware": (
        "They know fixes like this exist. Show how the supported benefit serves their job. "
        "This stage alone does not establish an existing tool, a manual workflow, or an "
        "operating workload; use the documented situation to decide where to start."
    ),
    "product_aware": (
        "They already know roughly what this product is. Explaining it again loses them in "
        "two lines - answer the thing that has stopped them signing up."
    ),
    "most_aware": (
        "They know the product and are close. They need a reason that this is the moment, "
        "not another description of what it does."
    ),
}


class Segment(BaseModel):
    """One buyer, specific enough to write to. "Small business owners" is not
    a segment; "a solo consultant losing an evening a week to invoicing" is."""

    name: str
    situation: str = ""
    situation_grounding: Grounding = Grounding.INFERRED
    situation_provenance: list[Provenance] = Field(default_factory=list)
    job_to_be_done: str = ""
    trigger: str = ""
    sophistication: Sophistication = Sophistication.PROBLEM_AWARE
    pains: list[Fact] = Field(default_factory=list)

    def render(self) -> str:
        return (
            f"- {self.name}\n"
            f"    situation ({self.situation_grounding}): {self.situation or 'unspecified'}\n"
            f"    what they are trying to get done: {self.job_to_be_done or 'unspecified'}\n"
            f"    what makes them start looking: {self.trigger or 'unspecified'}\n"
            f"    how much they already know: {self.sophistication}\n"
            f"    what hurts: "
            + ("; ".join(pain.render() for pain in self.pains) or "not established")
        )

    def render_for_writing(self) -> str:
        """The person, addressed to whoever has to write the first sentence.

        Same facts as `render`, arranged as instructions rather than as a
        record. The writer is told to "open on the reader's situation, in the
        words they would use for it themselves" - and used to hold exactly one
        sentence about that situation beside twenty thousand characters about
        the product, which is how an email becomes a product description.
        """
        pains = "\n".join(f"    - {pain.render()}" for pain in self.pains)
        return (
            f"{self.name}\n\n"
            f"Situation context ({self.situation_grounding}; not necessarily lived today): {self.situation or 'not established'}\n"
            + ''.join(f'Source: {p.source}; quote: {p.quote}\n' for p in self.situation_provenance)
            + f"What they are actually trying to get done: "
            f"{self.job_to_be_done or 'not established'}\n"
            f"What makes someone like this start looking: "
            f"{self.trigger or 'not established'}\n"
            + (f"Documented or inferred problems (check applicability):\n{pains}\n" if pains else "")
            + f"\nWhere you can start: {_WHERE_TO_START.get(str(self.sophistication), '')}"
        )


class Objection(BaseModel):
    """A reason this person does not buy. The writer answers these by name;
    `answer` is what in the evidence lets them."""

    objection: str
    severity: str = "strong"
    answer: str = ""
    grounding: Grounding = Grounding.INFERRED
    evidence_ids: list[str] = Field(default_factory=list)
    provenance: list[Provenance] = Field(default_factory=list)

    def render(self) -> str:
        answer = self.answer or "nothing in the material answers this yet"
        ids = f" [{', '.join(self.evidence_ids)}]" if self.evidence_ids else ""
        return f"- ({self.severity}; {self.grounding}) {self.objection}\n    answered by: {answer}{ids}"


class AudienceModel(BaseModel):
    """Audience context. KnowledgeArtifacts checks provenance against its ledger.

    A company-hosted document may contain both sales copy and customer voices.
    Hosting alone cannot establish who made a statement or whether it is true.
    """

    segments: list[Segment] = Field(default_factory=list)
    objections: list[Objection] = Field(default_factory=list)

    def render(self) -> str:
        segments = "\n".join(segment.render() for segment in self.segments) or "- not established"
        objections = (
            "\n".join(objection.render() for objection in self.objections) or "- not established"
        )
        return f"Segments:\n{segments}\n\nWhy they say no:\n{objections}"

    def primary(self) -> Segment | None:
        return self.segments[0] if self.segments else None

    def match(self, name: str, description: str = "") -> Segment | None:
        """The segment a campaign brief means, or None if it named nobody here.

        A campaign is written to one of these people and must be judged by
        that same person. Falling back to `primary()` when the brief named
        someone else is not a small inaccuracy - it grades an email against a
        reader who does not have the problem the email opens on, and every
        rewrite driven by that reading makes the copy worse for the person it
        was written for.

        Matching is forgiving on purpose. The name comes back from a model
        that was shown this list, so it is usually exact, but a strategist
        that writes "the solo founder" for "Founder with early traction" has
        still picked correctly, and being strict here lands on the fallback
        this method exists to avoid.
        """
        if not self.segments:
            return None
        wanted = " ".join(name.lower().split())
        if wanted:
            for segment in self.segments:
                if " ".join(segment.name.lower().split()) == wanted:
                    return segment
            for segment in self.segments:
                known = " ".join(segment.name.lower().split())
                if known and (wanted in known or known in wanted):
                    return segment
        # Nothing matched by name. The brief still described a person in
        # `reader`, and that sentence was written from one of these segments.
        probe = _significant_words(f"{name} {description}")
        if not probe:
            return None
        scored = [
            (len(probe & _significant_words(f"{item.name} {item.situation}")), item)
            for item in self.segments
        ]
        overlap, segment = max(scored, key=lambda pair: pair[0])
        return segment if overlap >= _MIN_SEGMENT_OVERLAP else None


# ----------------------------------------------------------------------- gaps


class Gap(BaseModel):
    """Something the compiler could not establish, and what it costs.

    A gap is only worth reporting if it changes the copy. "No employee count"
    is not a gap; "no price anywhere in the material" is, because it decides
    whether an email can name one.
    """

    id: str
    missing: str
    impact: str = ""
    question: str = ""
    severity: str = "significant"
    answer: str = ""

    def render(self) -> str:
        answered = f"\n    the user answered: {self.answer}" if self.answer else ""
        return f"- [{self.id}] ({self.severity}) {self.missing} - {self.impact}{answered}"


class GapReport(BaseModel):
    gaps: list[Gap] = Field(default_factory=list)

    @property
    def unanswered(self) -> list[Gap]:
        return [gap for gap in self.gaps if not gap.answer]

    @property
    def blocking(self) -> list[Gap]:
        return [gap for gap in self.unanswered if gap.severity == "blocking"]

    def render(self) -> str:
        return "\n".join(gap.render() for gap in self.gaps) or "- nothing material is missing"


# ------------------------------------------------------------------ the bundle


class KnowledgeArtifacts(BaseModel):
    """Everything the system knows about one business, at one point in time."""

    business: BusinessProfile = Field(default_factory=BusinessProfile)
    offer: OfferSheet = Field(default_factory=OfferSheet)
    evidence: EvidenceLedger = Field(default_factory=EvidenceLedger)
    voice: VoiceProfile = Field(default_factory=VoiceProfile.house_default)
    audience: AudienceModel = Field(default_factory=AudienceModel)
    gaps: GapReport = Field(default_factory=GapReport)

    version: int = 1
    compiled_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    source_document_ids: list[str] = Field(default_factory=list)
    source_context_fingerprint: str = ""
    #: Documents that existed but were not readable, so a thin profile is
    #: explainable rather than mysterious.
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _verify_audience_provenance(self) -> "KnowledgeArtifacts":
        self.offer = self.offer.recover_prices(self.evidence)
        self.offer, rejected = self.offer.ground_guarantees(self.evidence)
        if rejected:
            note = (f"{len(rejected)} unverified offer guarantee summary item(s) omitted; "
                    "consult the source-scoped Evidence Ledger for offer conditions.")
            if note not in self.notes:
                self.notes = [*self.notes, note]
        # Work on a copy: constructing artifacts must not mutate a caller's
        # audience or erase grounded research attached elsewhere afterwards.
        audience = self.audience.model_copy(deep=True)

        def grounding(current: Grounding, references: list[Provenance]) -> Grounding:
            if current in {Grounding.USER_STATED, Grounding.INFERRED}:
                return current
            supported = False
            buyer_voice = False
            for ref in references:
                quote = fold(ref.quote)
                if len(quote) < 12:
                    continue
                for entry in self.evidence.entries:
                    same_source = (
                        ref.evidence_id == entry.id if ref.evidence_id else
                        bool((ref.document_id and ref.document_id == entry.document_id)
                             or (ref.source and ref.source == entry.source))
                    )
                    if ref.source and entry.source and ref.source != entry.source:
                        same_source = False
                    if ref.document_id and entry.document_id and ref.document_id != entry.document_id:
                        same_source = False
                    if not same_source or quote not in fold(entry.verbatim):
                        continue
                    supported = True
                    if entry.kind is EvidenceKind.TESTIMONIAL:
                        buyer_voice = True
                        ref.source_kind = "customer_voice"
                    elif entry.kind is EvidenceKind.CUSTOMER and ref.source_kind == "case_study":
                        buyer_voice = True
                    else:
                        ref.source_kind = "vendor_copy"
                    ref.evidence_id = entry.id
                    break
            if buyer_voice:
                return Grounding.GROUNDED
            return Grounding.VENDOR_CLAIM if supported else Grounding.INFERRED

        for segment in audience.segments:
            segment.situation_grounding = grounding(
                segment.situation_grounding, segment.situation_provenance,
            )
            for pain in segment.pains:
                pain.grounding = grounding(pain.grounding, [pain.provenance] if pain.provenance else [])
        for objection in audience.objections:
            # evidence_ids license the answer, never the existence of the objection.
            objection.grounding = grounding(objection.grounding, objection.provenance)
        self.audience = audience
        return self

    def for_claim_boundary(self, allowed_ids: set[str]) -> "KnowledgeArtifacts":
        """A prompt view, never a stored rewrite of the compiled knowledge.

        Summary fields have no claim-level links. Keeping them beside a closed
        ledger silently restores prices, guarantees or features that its contract
        excluded. Identity and action references survive; their terms must come
        from the scoped ledger instead.
        """
        return self.model_copy(update={
            "evidence": EvidenceLedger(entries=[
                entry for entry in self.evidence.entries if entry.id in allowed_ids
            ]),
            "business": BusinessProfile(
                company_name=self.business.company_name,
                what_it_does="Use the licensed evidence below for product capabilities.",
                category=self.business.category,
                vocabulary=list(self.business.vocabulary),
            ),
            "offer": OfferSheet(
                plans=[
                    Plan(name=plan.name, id=plan.id, price="Terms only in the licensed evidence.")
                    for plan in self.offer.plans
                ],
                free_entry="Entry conditions only in the licensed evidence.",
                calls_to_action=[
                    action.model_copy(update={"intent": ""})
                    for action in self.offer.calls_to_action
                ],
            ),
            "audience": self.audience.model_copy(update={
                "objections": [
                    objection.model_copy(update={
                        "answer": "Use only the licensed evidence for the product answer.",
                        "evidence_ids": [id_ for id_ in objection.evidence_ids if id_ in allowed_ids],
                    })
                    for objection in self.audience.objections
                ],
            }),
        })

    def for_acquisition_prompts(self) -> "KnowledgeArtifacts":
        """Keep business identity and derive claims from the ledger and captured excerpts."""
        business = self.business.model_copy(update={"facts": [], "what_it_does": ""})
        return self.model_copy(update={"business": business})

    def render_for_strategy(self) -> str:
        """Everything, for the one role that decides what the campaign says."""
        return (
            f"## The business\n{self.business.render()}\n\n"
            f"## What they sell\n{self.offer.render()}\n\n"
            f"## Who buys\n{self.audience.render()}\n\n"
            f"## Evidence available (cite these ids)\n{self.evidence.render()}\n\n"
            f"## How they sound\n{self.voice.render()}\n\n"
            f"## What we could not establish\n{self.gaps.render()}"
        )

    def conditions_for_action(
        self, action: str, *, excluded_ids: set[str] | frozenset[str] = frozenset(),
    ) -> EvidenceLedger:
        """Canonical terms for an unambiguous plan named by the actual CTA.

        Plan summaries identify the name only; they cannot license inclusions.
        Do not infer a plan from a generic signup URL or borrow a rival's terms.
        """
        plans = [plan for plan in self.offer.plans if plan.name.strip() and re.search(
            rf"(?<!\w){re.escape(fold(plan.name))}(?!\w)", fold(action),
        )]
        if len(plans) != 1:
            return EvidenceLedger()
        name = fold(plans[0].name)
        entries = []
        for entry in self.evidence.entries:
            context = entry.context
            if (
                entry.id not in excluded_ids and context is not None
                and entry.kind in {EvidenceKind.PRICE, EvidenceKind.FEATURE, EvidenceKind.GUARANTEE}
                and context.claim_scope in {"offer", "capability"}
                and is_product_subject(context.subject, self.business.company_name)
                and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", fold(context.subject))
                and re.search(r"\b(?:plan|tier|forfait|formule|offre)\b", fold(context.subject))
                and (entry.user_attested or (
                    entry.strength is not EvidenceStrength.WEAK
                    and context.source_kind == "official_documentation"
                ))
            ):
                entries.append(entry)
        entries.sort(key=lambda entry: entry.kind is not EvidenceKind.PRICE)
        return EvidenceLedger(entries=entries[:6])

    def evidence_for_action(
        self, destination: str, *, excluded_ids: set[str] | frozenset[str] = frozenset(),
    ) -> EvidenceLedger:
        """Source-backed access details for the exact selected destination."""
        if not destination or destination not in {item.url for item in self.offer.calls_to_action}:
            return EvidenceLedger()
        entries = []
        for entry in self.evidence.entries:
            context = entry.context
            urls = [url.rstrip(".,;") for url in re.findall(r'https?://[^\s<>"\)\]]+', entry.verbatim)]
            if (entry.id not in excluded_ids and destination in urls and context is not None
                    and context.claim_scope in {"offer", "capability"}
                    and context.source_kind in {"official_documentation", "vendor_statement"}
                    and context.verification == "quote_verified_in_material"
                    and entry.strength is not EvidenceStrength.WEAK
                    and is_product_subject(context.subject, self.business.company_name)):
                entries.append(entry)
        return EvidenceLedger(entries=entries[:3])

    def selling_facts(
        self, destination: str, *, excluded_ids: set[str] | frozenset[str] = frozenset(),
    ) -> EvidenceLedger:
        """The reasons to buy that the page this email leads to already states.

        The strategist assigns at most three facts and the rest of the slice is
        the most valuable of the whole ledger, so the page being sold never got
        a look in. Cabaia's Duffle email of 31 October was written from one
        fact, a pocket size, while its price, 4.83/5 on 82 reviews, "best
        seller" and free returns sat on the page it linked to - and the writer
        was told to use nothing outside a list they were not on.

        Chosen in code because the answer is a lookup: what the page says about
        its own product, by kind, a few of each. A shop's page also lists other
        products with their prices, so anything about a product has to be about
        the one the page mostly talks about. Delivery, returns and certificates
        are about the company, and reviews about the product by construction.
        """
        page = [
            entry for entry in self.evidence.entries
            if entry.id not in excluded_ids and entry.context is not None
            and same_page(entry.source or "", destination)
            and entry.context.source_kind not in {"third_party", "vendor_comparison"}
        ]
        subjects = Counter(
            entry.context.subject for entry in page
            if entry.kind is not EvidenceKind.TESTIMONIAL and entry.context.subject
        )
        product = _significant_words(subjects.most_common(1)[0][0]) if subjects else set()

        def about_the_product(entry: Evidence) -> bool:
            shared = product & _significant_words(entry.context.subject)
            return len(shared) >= min(2, len(product))

        def best(kind: EvidenceKind, count: int, *, company_wide: bool = False) -> list[Evidence]:
            found = [
                entry for entry in page
                if entry.kind is kind and (company_wide or about_the_product(entry))
            ]
            return sorted(found, key=lambda entry: -value_of(entry).score)[:count]

        def stars(entry: Evidence) -> float:
            rating = _stars(entry)
            return 5.0 if rating is None else rating

        metrics = sorted(best(EvidenceKind.METRIC, len(page)), key=lambda entry: _stars(entry) is None)
        # A rating under four stars is a review the page publishes, not one
        # that sells. Among the good ones the longest says the most.
        reviews = sorted(
            (entry for entry in page if entry.kind is EvidenceKind.TESTIMONIAL
             and stars(entry) >= _MIN_REVIEW_STARS),
            key=lambda entry: (-stars(entry), -len(entry.verbatim.split())),
        )
        # Many features, because their score rewards a number: "100% polyester"
        # outranks "40 litres" and the wide opening, which sell the bag better.
        return EvidenceLedger(entries=[
            *best(EvidenceKind.PRICE, 2),
            *best(EvidenceKind.AWARD, 2),
            *metrics[:4],
            *reviews[:4],
            *best(EvidenceKind.GUARANTEE, 4, company_wide=True),
            *best(EvidenceKind.CERTIFICATION, 2, company_wide=True),
            *best(EvidenceKind.CUSTOMER, 2, company_wide=True),
            *best(EvidenceKind.FEATURE, 16),
        ])

    def evidence_for_writing(
        self,
        assigned_ids: list[str],
        objection: str = "",
        *,
        offering: str = "",
        excluded_ids: set[str] | frozenset[str] = frozenset(),
    ) -> EvidenceLedger:
        """Keep licensed decision context and related warranty limits available.

        Prices are shared decision context, not another email's core argument.
        The offer sheet identifies the product; only a matching ledger quotation
        can supply the price. A broad catalogue or an unmatched offer adds nothing.
        """
        assigned = list(dict.fromkeys(
            id_ for id_ in assigned_ids
            if id_ not in excluded_ids and self.evidence.get(id_) is not None
        ))
        sources = {
            entry.source for id_ in assigned
            if (entry := self.evidence.get(id_)) is not None and entry.source
        }
        entries = sorted(self.evidence.entries, key=lambda entry: entry.source not in sources)
        context: list[str] = []
        # A selected warranty example is not the complete list of exclusions.
        # Keep limits from that same source ahead of loosely matched objections;
        # otherwise a general policy plus one example can imply blanket coverage.
        if any(self.evidence.get(id_).kind is EvidenceKind.GUARANTEE for id_ in assigned):
            for entry in entries:
                text = fold(f"{entry.claim} {entry.verbatim}")
                if (
                    entry.source in sources
                    and entry.kind is EvidenceKind.GUARANTEE
                    and entry.id not in assigned
                    and entry.id not in excluded_ids
                    and re.search(r"\b(?:consumable\w*|exclu\w*|not covered|won.t|does not|do not)\b", text)
                ):
                    context.append(entry.id)
        price_context: list[str] = []
        for plan in sorted(self.offer.plans, key=lambda item: -len(item.name)):
            name = fold(plan.name)
            price = fold(plan.price)
            if not name or not price or not re.search(
                rf"(?<!\w){re.escape(name)}(?!\w)", fold(offering)
            ):
                continue
            for entry in entries:
                if (
                    entry.kind is EvidenceKind.PRICE
                    and entry.id not in excluded_ids
                    and entry.id not in assigned
                    and entry.id not in price_context
                    and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", fold(entry.claim))
                    and re.search(rf"(?<!\w){re.escape(price)}(?!\w)", fold(entry.verbatim))
                ):
                    price_context.append(entry.id)
                    break
            if len(price_context) >= min(2, max(0, MAX_EVIDENCE_IN_PROMPT - len(assigned))):
                break
        room = max(0, MAX_EVIDENCE_IN_PROMPT - len(assigned))
        return self.evidence.slice_for(
            [*assigned, *context[:room], *price_context[:max(0, room - len(context))]],
            objection, excluded_ids=excluded_ids
        )

    def render_for_writing(self, evidence: EvidenceLedger | None = None) -> str:
        """What a writer needs at the moment of writing. The gap report and
        the business model are strategy's problem, not the writer's - by the
        time a brief exists those decisions are already made.

        `evidence` is the slice this email is written from (see
        EvidenceLedger.slice_for). Passing the whole ledger still works and is
        what a caller with no brief in hand should do; passing the slice is
        what stops a 121-entry inventory being the loudest thing in a prompt
        whose brief assigned three facts.
        """
        ledger = self.evidence if evidence is None else evidence
        return (
            f"## The business\n{self.business.render()}\n\n"
            f"## What they sell\n{self.offer.render()}\n\n"
            f"## Evidence you may use (nothing outside this list)\n{ledger.render()}"
        )

    def objection_detail(self, objection: str) -> str:
        """The selected concern, with a related answer kept separate from it.

        The brief carries the objection as one line of text. That line says
        what the reader's doubt is and nothing about what in the material
        resolves it. Matching may recover an answer from a broader objection,
        but must not substitute that objection's recipient history for the brief.
        """
        if not objection:
            return "This email was assigned no particular objection to answer."
        wanted = _significant_words(objection)
        best: Objection | None = None
        overlap = 0
        for candidate in self.audience.objections:
            score = len(wanted & _significant_words(candidate.objection))
            if score > overlap:
                best, overlap = candidate, score
        if best is None or overlap < _MIN_SEGMENT_OVERLAP:
            return (
                f"{objection}\n"
                "    Nothing in the audience model matches this objection, so nothing here "
                "tells you what answers it - answer it from the evidence or leave it alone."
            )
        ids = f" [{', '.join(best.evidence_ids)}]" if best.evidence_ids else ""
        return (
            f"Selected concern (check against the selected audience): {objection}\n"
            f"    Possible answer from the broader audience model ({best.grounding}): "
            f"{best.answer or 'nothing in the material answers this yet'}{ids}\n"
            "    This related answer is not evidence of this recipient's situation. "
            "Use it only where the selected audience and licensed product evidence support it."
        )

    @property
    def is_empty(self) -> bool:
        return not (
            self.business.what_it_does or self.evidence.entries or self.audience.segments
        )
