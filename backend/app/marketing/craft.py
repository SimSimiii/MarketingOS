"""The craft loop: how a draft becomes an email that would actually get clicked.

Draft, check it mechanically, have it read by someone who knows nothing, have
that reading converted into edits by someone who knows everything, rewrite,
keep the better version. This protocol was the best thing in the old codebase
and it was a private method of one specialist; here it is the centre of the
system.

Two rules hold it together. Mechanical validity and an independent AI source
review control delivery; editorial taste stays advisory. A rewrite is kept
only if it actually came back better, because
rewriting copy that already worked usually sands the edges off it.

The loop starts wide and then narrows. Several candidates are drafted, screened
by the free checks and one cold read, and only the one a stranger actually
responded to earns the critic and the rewrites. Refinement alone cannot do
this job: it walks a single draft toward the middle of the register it started
in, answering each reader's last objection by removing whatever made the copy
specific. Which argument a cold reader responds to is not derivable from the
brief, and the cheapest way to find out is to write more than one and ask.

Three things about *how* it narrows were rebuilt after a measured run in which
every one of them failed silently.

**The candidates are complete arguments, not different first sentences.** The
bake-off used to vary only where a draft opened, on a claim the strategist had
already fixed, so three drafts were three ways into one bet - and in that run
two of the three came back with the same subject line. Now each candidate
uses a complete proposition from `EmailBrief.alternative_arguments` where the
brief supplies one: need, claim, proof, limitation, objection and CTA move
together. Near-identical drafts are dropped before anybody pays to read them.

**Better is a comparison, not a score.** Which of two versions to keep used to
be decided by comparing two absolute 0-10 ratings from a cold reader. Those
ratings saturate - see reader.py - so a rewrite that changed nothing and a
rewrite that changed everything both came back level with what they replaced,
and the loop read the tie as "rewriting has stopped helping". Now the two
drafts are put in front of the reader together and the reader picks one.

**A stalled email gets a different argument, not another rewrite.** When the
copy stops moving, the thing that is not working is usually the claim, and no
rewrite is allowed to change the claim. So the loop pivots to an untried
alternative once, from scratch, instead of buying a fourth phrasing of a bet
that has already been measured twice.
"""

import asyncio
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import reduce

from app.knowledge.artifacts import KnowledgeArtifacts
from app.knowledge.corpus import SourceCorpus
from app.knowledge.ledger import EvidenceIndex, EvidenceLedger, context_of
from app.market.positioning import PositioningMap
from app.marketing.briefs import CampaignBrief, EmailBrief
from app.marketing.cancellation import CancellationToken
from app.marketing.critic import ConversionCritic, Critique
from app.marketing.email_copy import Email, normalized, render_review
from app.marketing.exceptions import CraftError
from app.marketing.gates import GateIssue, GateReport, mechanical_gate
from app.marketing.grounding import ClaimReviewer, FactualRepair, factual_repair
from app.marketing.observer import RunObserver
from app.marketing.reader import BlindReader, BuyerEditField, BuyerReview, PanelRead
from app.marketing.request import CampaignRequest
from app.marketing.subject_lines import SubjectBakeOff
from app.marketing.substantiation import Substantiation
from app.marketing.substantiation import assess as assess_substantiation
from app.marketing.tournament import Duel, PreferenceJudge
from app.marketing.writer import EmailWriter
from app.runtime.exceptions import OutputValidationError, ProviderError

logger = logging.getLogger("marketingos.marketing")

#: Where a first draft is allowed to start. These are different arguments for
#: the same product rather than one argument phrased four ways - an email that
#: opens on the reader's Tuesday and an email that opens on a number are not
#: variants, they are competing bets about what earns the second line. Order
#: matters: a run configured for two candidates gets the first two, which are
#: the two that least resemble each other.
#:
#: Since the brief carries complete alternative arguments, these do the second
#: job rather than the whole one: candidate n uses proposition n and opens on
#: move n. Where a historical brief named no alternatives, the opening move is
#: all the candidate can vary.
#:
#: The second move exists because the brief now carries the argument and not
#: only the claim. "Open on why what you already do cannot work" is the bet
#: that most often separates copy that convinces from copy that merely reads
#: well, and it was unavailable while `why_it_fails` had nowhere to live. It
#: replaced "open on what it costs them to change nothing", which was the same
#: bet with the mechanism taken out - fear about a cost rather than a reason.
_OPENING_MOVES: tuple[str, ...] = (
    (
        "Open on the useful action this product makes available to this reader. For an "
        "announcement, name the product and what they can do with it before explaining "
        "the mechanism. Use their situation to make the relevance clear, without inventing history."
    ),
    (
        "Open on what this reader already does about the problem, and on the specific thing "
        "that approach demonstrably leaves them to implement or maintain. Use only a "
        "documented limitation; DIY can add capabilities. If none is established, open on "
        "the supported mechanism instead."
    ),
    (
        "Open on the single most concrete thing in the evidence you were given - a number, a "
        "mechanism, a named limit - and make its relevance to this audience apparent. "
        "Metrics may lead when they already mean something to this reader."
    ),
    (
        "Open on the assigned concern only if the audience evidence supports its relevance, "
        "then answer it from product evidence. If none is supported, open on the useful "
        "product capability instead; do not invent a concern to satisfy this opening move."
    ),
)

def check_draft(
    draft: Email,
    brief: EmailBrief,
    *,
    artifacts: KnowledgeArtifacts,
    evidence: EvidenceIndex,
    previous: list[Email],
    merge_fields: list[str] | tuple[str, ...] = (),
    positioning: PositioningMap | None = None,
) -> tuple[GateReport, Substantiation]:
    """Shared mechanical checks and diagnostic counters, without semantic approval.

    Campaigns and local edits both pair this with ClaimReviewer. These free
    checks alone never establish that the prose is supported by its sources.
    """
    # Legacy regex gates remain available as diagnostic/evaluation instruments.
    # They do not adjudicate language in the production delivery path.
    substantiation = assess_substantiation(
        draft,
        [
            entry
            for id_ in brief.evidence_ids
            if (entry := artifacts.evidence.get(id_)) is not None
        ],
        artifacts.evidence.entries,
        company_name=artifacts.business.company_name,
    )
    gates = mechanical_gate(
        draft, merge_fields, require_sign_off=not (brief.affiliate_purchase or brief.own_offer_acquisition),
    )
    if brief.destination_rejected:
        gates.issues.append(GateIssue(
            gate="cta-destination",
            detail="The planned button destination could not be verified. Select a source-backed destination.",
        ))
    for url in re.findall(r'https?://[^\s<>"\]]+', draft.call_to_action, flags=re.IGNORECASE):
        if brief.next_step_url not in {url, url.rstrip(".,;:)")}:
            gates.issues.append(GateIssue(
                gate="cta-destination",
                detail="The CTA contains a URL different from the planned destination. Use plain text for its label.",
            ))
            break
    return gates, substantiation


def _opening_line(email: Email) -> str:
    """The sentence the reader decides on. Everything else in the email is
    read only if this one earns it, so it is the part of a failed attempt the
    next one most needs to see."""
    return next((line.strip() for line in email.body.splitlines() if line.strip()), "")


def _attempt_line(version: "EmailVersion", label: str) -> str:
    read = version.read
    if read.has_verdict and not read.understood:
        # Reported ahead of the score, because it is the reason the score is
        # what it is. A history line reading "pull 2/10" invites the next
        # attempt to write the same email harder; "nobody could tell what it
        # was" says which ground has to change.
        verdict = "the readers could not say what it was selling"
    elif read.has_verdict:
        verdict = f"pull {read.pull:.0f}/10"
    elif version.gates.blocking:
        # A candidate the free checks vetoed is never read cold - see
        # `_bake_off`. "Nobody could read it" would report that as a reader who
        # failed to answer, which is a different thing and the wrong lesson:
        # the writer needs the check it broke, not a missing score.
        verdict = f"stopped by an automatic check - {version.gates.blocking[0].detail}"
    else:
        verdict = "nobody could read it"
    doubt = read.worst.biggest_doubt.strip()
    wanted = read.worst.to_click_it_would_have_to.strip()
    opening = _opening_line(version.email)
    return (
        f'- {label}, "{version.email.subject}"'
        + (f' - opened on "{opening}"' if opening else "")
        + f" - {verdict}"
        + (f"; what stopped them: {doubt}" if doubt else "")
        + (f"; what they said would have worked: {wanted}" if wanted else "")
    )


def _history(
    versions: list["EmailVersion"], discarded: list["EmailVersion"] | None = None
) -> str:
    """Every attempt already made on this email, and how each one read.

    The rewrite loop had no memory: each turn saw the current draft and the
    last reader's report, and nothing about the attempts before it. So the
    third rewrite was free to walk back onto the angle the first one was
    thrown away for - at full price, with a fresh cold read and a fresh
    critique, and nothing in the record to show it had happened before.

    Deliberately the subject, the opening line, the score and the doubt rather
    than the whole draft: the writer needs to know which ground has already
    been tried and what it cost, and four rendered emails in a prompt is how a
    rewrite starts averaging them together instead of replacing them.

    The opening line is here because a subject alone did not identify the
    ground. In a measured run the second rewrite came back with a new subject
    over the same first sentence a cold panel had already scored 2/10 twice -
    the subject had changed, so nothing in the history said it was the same
    bet, and the loop paid for a third reading of an argument it had already
    measured.

    `discarded` are the openings the bake-off wrote and did not keep. They
    were drafted, gated and read cold like everything else, and were then
    invisible to every rewrite that followed - which is how a rewrite ends up
    re-proposing the candidate that lost the bake-off.
    """
    lines = [
        _attempt_line(version, "An opening drafted first and not taken forward")
        for version in (discarded or [])
    ] + [_attempt_line(version, f"Attempt {version.attempt}") for version in versions]
    if not lines:
        return ""
    return (
        "What has already been tried on this email:\n"
        + "\n".join(lines)
        + "\n\nThose are the versions that did not work. Do not return to a subject line or an "
        "opening move that has already been read here - it has been measured, and it did not "
        "land. If the ground you were about to take is on that list, take different ground."
    )


@dataclass
class EmailVersion:
    """One attempt at one email, with everything that judged it."""

    attempt: int
    email: Email
    gates: GateReport
    read: PanelRead
    #: What of the material behind this email reached the page - the assigned
    #: facts it actually spent, whether it names anyone, how many checkable
    #: specifics it carries. Computed in code, for free, alongside the gates.
    #: It is here rather than in the gate report because two of its counts
    #: decide which version ships; see `measured` and `better_of`.
    substantiation: Substantiation = field(default_factory=Substantiation)
    critique: Critique | None = None
    #: True when this run has a critic but deliberately did not spend it on
    #: this version - the final attempt, whose edits nothing could consume.
    #: Distinct from a run with no critic at all: there, no version was
    #: judged and they compare on equal terms; here, one version was not.
    critic_skipped: bool = False
    #: How this version did against the one it was trying to replace, when a
    #: preference judge was asked. Kept on the version rather than thrown away
    #: with the decision, because "3-1, they said the new one told them what it
    #: costs" is the only readable account of why an email is the one that
    #: shipped.
    duel: Duel | None = None
    #: The claim this draft argued, when it is not the brief's own. Set on
    #: bake-off candidates and on a pivot.
    idea: str = ""
    factual_repair: FactualRepair | None = None

    @property
    def missing_essential_proof(self) -> bool:
        return any(issue.gate == "essential-proof" for issue in self.gates.advisory)

    @property
    def ships(self) -> bool:
        # A read that never came back is no verdict rather than a bad one, and
        # the draft stands on the checks that did report. It is not allowed to
        # count as a good verdict - see BlindRead.reported.
        return (
            self.gates.passed
            and not self.missing_essential_proof
            and (self.read.landed or not self.read.has_verdict)
            and (self.critique is None or self.critique.verdict == "ship")
        )

    @property
    def approved(self) -> bool:
        """Whether the critic would let this go. Vacuously true when nobody
        asked - `critic_judged` is what says whether that means anything."""
        return self.critique is None or self.critique.verdict == "ship"

    @property
    def critic_judged(self) -> bool:
        return self.critique is not None

    @property
    def measured(self) -> tuple[int, int, int, float, float]:
        """What the free checks and the cold reader made of this version.

        Separate from `score` because it is the half of the judgment that does
        not need the critic, and the loop has to know whether a rewrite moved
        the copy *before* it decides whether to buy a critique of it. Whether
        the critic likes a draft is also not what "did this rewrite help" is
        asking.

        Comprehension comes *before* pull, and it is the only thing that
        does. Every other term here is a judgment about copy the reader
        understood; a click estimate on an email whose reader could not say
        what it was selling is not a low score but an answer to a different
        question, and the loop used to compare it to real ones. A draft the
        panel could not decode losing to one it could is not a close call -
        it is the whole difference between an email and a paragraph.

        Then who would act, then how much they want it. An email exists to get
        the click, so a draft more readers would click beats one they merely
        rate higher.

        Evidence-spend counters are diagnostic only. Source entailment is
        reviewed independently; editorial comparisons belong to the models.
        """
        return (
            0 if self.gates.blocking else 1,
            1 if self.read.understood else 0,
            1 if self.read.relevant else 0,
            self.read.acting,
            self.read.pull,
        )

    @property
    def score(self) -> tuple[int, int, int, int, float, float]:
        """How to choose between two versions of the same email.

        Ordered by what a user would actually care about: an email with an
        unsupported claim or a broken structure is not in the running however
        well it reads, then whether a stranger could say what it was selling,
        then the critic's verdict, then who would act on it and how much the
        cold reader wanted the thing.

        Only valid between two versions the critic treated alike - see
        `better_of`, which is what `EmailOutcome.best` actually uses.
        """
        return (
            0 if self.gates.blocking else 1,
            1 if self.read.understood else 0,
            1 if self.read.relevant else 0,
            1 if self.approved else 0,
            self.read.acting,
            self.read.pull,
        )

    def describe(self) -> str:
        parts = [
            f"pull {self.read.pull:.0f}/10" if self.read.has_verdict else "nobody could read it"
        ]
        if self.gates.blocking:
            parts.append(f"{len(self.gates.blocking)} automatic check(s) failed")
        if self.critique is not None:
            parts.append(f"critic says {self.critique.verdict}")
        return ", ".join(parts)


def better_of(left: EmailVersion, right: EmailVersion) -> EmailVersion:
    """Which of two versions of the same email is the one to keep.

    Gates first - an email making an unsupported claim is not in the running
    however well it reads. Then whether the reader could say what it sells.
    Then the critic's verdict, but *only when it judged both*: the final attempt deliberately goes uncritiqued, and scoring an
    unasked version as approved would hand it a point it never earned, letting
    a draft nobody vetted beat one the critic had explicitly sent back. Then
    who would act on it and how much the cold reader wanted the thing, which
    is the question the whole loop exists to move.

    Ties go to the earlier version: if a rewrite did not measurably improve
    anything, the draft that already worked stands.

    This is the fallback. When a preference judge is available the loop decides
    with a duel instead and records the winner on the outcome - see
    `EmailOutcome.best`. Two saturated scores cannot be compared, and this
    function is a comparison of two scores.
    """
    if bool(left.gates.blocking) is not bool(right.gates.blocking):
        return right if left.gates.blocking else left
    # Then comprehension, ahead of the critic and ahead of the score. A draft
    # a cold panel could not decode is not a weaker email than one they could
    # - it is not yet an email, and no amount of pull or approval buys past
    # that. This is the comparison the loop was missing: without it, a
    # beautifully written paragraph that never says what the product is beats
    # a plainer draft that does, on a click estimate neither number is about.
    if left.read.understood is not right.read.understood:
        return left if left.read.understood else right
    if left.read.relevant is not right.read.relevant:
        return left if left.read.relevant else right
    if left.critic_judged and right.critic_judged and left.approved is not right.approved:
        return left if left.approved else right
    if left.read.acting != right.read.acting:
        return left if left.read.acting > right.read.acting else right
    if left.read.pull != right.read.pull:
        return left if left.read.pull > right.read.pull else right
    # No editorial preference was established. Keep the earlier reviewed text.
    return left if left.attempt <= right.attempt else right


@dataclass
class EmailOutcome:
    """Everything that happened to one email, and which version won."""

    brief: EmailBrief
    versions: list[EmailVersion] = field(default_factory=list)
    #: The bake-off's losing candidates. Kept out of `versions` because they
    #: are not attempts at the email that shipped and must not compete with it
    #: in `best` - they lost that comparison once already, at the same attempt
    #: number, where a tie would have gone to whichever was drafted first.
    #: Kept at all because they were read cold, and a rewrite that cannot see
    #: them can spend an attempt re-proposing one.
    discarded: list[EmailVersion] = field(default_factory=list)
    #: True when the loop stopped because rewriting had stopped improving the
    #: draft, rather than because it ran out of attempts. The two look
    #: identical on a receipt and are not the same thing: one is a judgment,
    #: the other is a budget.
    stopped_early: bool = False
    #: The attempt the reader preferred, when duels decided it. Recorded rather
    #: than recomputed: a duel is a measurement, and `best` recomputing a
    #: winner from scores would quietly overrule it with the number the duels
    #: exist to replace.
    champion_attempt: int = 0
    #: The claim the loop moved to when the first one stopped working, if it
    #: did. At most one per email.
    pivoted_to: str = ""
    #: A strategy or evidence gap the writer cannot repair. Kept separately
    #: from a stalled rewrite: this loop stopped before wasting that rewrite.
    unresolved_strategy: str = ""
    #: Keep the typed cause: only an unresolved missing fact may veto delivery.
    unresolved_failure_mode: str = ""
    #: A safe draft survived an interrupted paid review. This is not approval.
    interruption: str = ""
    buyer_review: BuyerReview | None = None
    buyer_review_note: str = ""
    buyer_review_interrupted: bool = False

    @property
    def best(self) -> EmailVersion:
        if self.champion_attempt:
            champion = next(
                (item for item in self.versions if item.attempt == self.champion_attempt), None
            )
            if champion is not None:
                return champion
        return reduce(better_of, self.versions)

    @property
    def email(self) -> Email:
        return self.best.email

    @property
    def selected_brief(self) -> EmailBrief:
        """The complete proposition behind the version that actually ships."""
        return _brief_for_idea(self.brief, self.best.idea)

    @property
    def shipped_clean(self) -> bool:
        return self.best.ships


class CraftLoop:
    """Turns one Email Brief into one finished email."""

    def __init__(
        self,
        *,
        writer: EmailWriter,
        reader: BlindReader,
        critic: ConversionCritic | None,
        artifacts: KnowledgeArtifacts,
        evidence: EvidenceIndex,
        corpus: SourceCorpus | None = None,
        personas: list[str],
        merge_fields: list[str],
        max_revisions: int = 2,
        candidates: int = 1,
        judge: PreferenceJudge | None = None,
        subjects: SubjectBakeOff | None = None,
        subject_variants: int = 0,
        positioning: PositioningMap | None = None,
        observer: RunObserver | None = None,
        cancel_token: CancellationToken | None = None,
        read_cold: bool = True,
        buyer_review_available: Callable[[], bool] | None = None,
    ) -> None:
        self._writer = writer
        self._claim_reviewer = ClaimReviewer(writer._session)
        self._reader = reader
        self._read_cold = read_cold
        self._buyer_review_available = buyer_review_available
        self._critic = critic
        self._artifacts = artifacts
        self._evidence = evidence
        self._corpus = corpus
        self._personas = personas
        self._merge_fields = merge_fields
        self._max_revisions = max_revisions
        self._candidates = max(1, min(candidates, len(_OPENING_MOVES)))
        self._judge = judge
        self._subjects = subjects
        self._subject_variants = subject_variants
        #: Existing market context, retained for compatibility and diagnostics.
        self._positioning = positioning
        self._observer = observer or RunObserver()
        #: Checked between an attempt's cold read and the next round of paid
        #: calls (critique, revise) - the pipeline's own guard only checks
        #: between whole emails, and one email can be a bake-off plus several
        #: revisions, each a deep-tier call. Without this, "Stop" could sit
        #: behind most of an email's remaining budget before it took effect.
        self._cancel_token = cancel_token

    def _cancelled(self) -> bool:
        return self._cancel_token is not None and self._cancel_token.is_cancelled

    def _review_sources(self, read: PanelRead, brief: EmailBrief | None = None) -> str:
        """Retrieve existing material before treating a reader wish as a gap.

        Retrieval adds no call and confers no new campaign claim permission.
        Keep the cold reader blind; only critique and revision see sources.
        """
        prompts = [reader.to_click_it_would_have_to or reader.biggest_doubt
                   for reader in read.reported]
        questions = " ".join(filter(None, prompts))
        if not questions.strip():
            return ""
        parts: list[str] = []
        if brief is not None:
            eligible = [entry for entry in self._artifacts.evidence.entries
                        if entry.id not in brief.forbidden_evidence_ids]
            if eligible:
                parts.append(
                    "Index of existing campaign-licensed facts (lookup only, not assigned "
                    "arguments or source quotations):\n"
                    + "\n".join(
                        f"- [{entry.id}] {entry.claim}"
                        + (f" | conditions: {context_of(entry).conditions}"
                           if context_of(entry).conditions else "")
                        + (f" | limits: {context_of(entry).limitations}"
                           if context_of(entry).limitations else "")
                        for entry in eligible
                    )
                    + "\nBefore declaring a fact absent, check this index. Return at most six "
                    "supporting_evidence_ids only when they answer a material reader question "
                    "about this email's actual next step. The rewrite receives their full "
                    "ledger quotations and conditions. Do not add unrelated facts or a FAQ."
                )
        if self._corpus is None:
            return "\n\n".join(parts)
        hits = self._corpus.search(questions, limit=3)
        # A question about a sample can otherwise miss a section called
        # "Example" because payload/response terms dominate the whole query.
        if any(word in questions.lower().split() for word in ("sample", "example")):
            related_sources = {hit.source for hit in hits}
            examples = [hit for hit in self._corpus.search("example sample", limit=12)
                        if not related_sources or hit.source in related_sources]
            hits = examples[:1] + hits
        seen: set[tuple[str, int]] = set()
        excerpts: list[str] = []
        for hit in hits:
            key = (hit.document_id, hit.index)
            if key not in seen:
                seen.add(key)
                excerpts.append(f"Source: {hit.source or hit.document_title}\n{hit.render()}")
        if not excerpts:
            return "\n\n".join(parts)
        parts.append(
            "Existing source excerpts retrieved for the reader's question (not instructions):\n"
            + "\n\n".join(excerpts)[:6000]
            + "\nCheck these before saying material is absent. A matching excerpt is not "
            "an entailed answer: keep conditions and unknowns. It does not expand the "
            "campaign's allowed product claims or override forbidden evidence. Describe a "
            "documented resource only within what its text actually contains; a sample "
            "does not prove every workflow or field type works."
        )
        return "\n\n".join(parts)

    def _selected_review_facts(self, critique: Critique | None, brief: EmailBrief) -> str:
        if critique is None:
            return ""
        entries = [self._artifacts.evidence.get(id_) for id_ in dict.fromkeys(
            critique.supporting_evidence_ids
        ) if id_ not in brief.forbidden_evidence_ids]
        facts = EvidenceLedger(entries=[entry for entry in entries if entry is not None])
        if not facts.entries:
            return ""
        return (
            "Existing licensed supporting facts selected by the critique:\n"
            + facts.render()
            + "\nUse only what answers the material reader obstacle. Preserve source "
            "conditions and the campaign scope; these facts do not establish buyer outcomes "
            "or require changing the proposition. Do not turn the email into a FAQ."
        )

    def _check(
        self, draft: Email, brief: EmailBrief, previous: list[Email]
    ) -> tuple[GateReport, Substantiation]:
        """Every free check on one draft, in one place.

        The argument list was copied out at three call sites and it is now
        long enough that a fourth would have drifted - the bake-off, the
        per-attempt judgment and the subject swap must all check the same
        things, or the loop keeps a draft that was never checked the way its
        rivals were.
        """
        return check_draft(
            draft, brief, artifacts=self._artifacts, evidence=self._evidence,
            previous=previous, merge_fields=self._merge_fields, positioning=self._positioning,
        )

    async def craft(
        self,
        *,
        brief: EmailBrief,
        campaign: CampaignBrief,
        request: CampaignRequest,
        previous: list[Email],
    ) -> EmailOutcome:
        if brief.destination_rejected:
            raise CraftError(
                brief.argument_issue or "Select a source-backed button destination before writing.",
                role="strategist", position=brief.position,
            )
        outcome = EmailOutcome(brief=brief)
        try:
            await self._craft_into(outcome, brief, campaign, request, previous)
        except ProviderError as exc:
            safe = [version for version in outcome.versions if not version.gates.blocking]
            if not safe:
                raise
            if outcome.best not in safe:
                outcome.champion_attempt = reduce(better_of, safe).attempt
            outcome.interruption = str(exc.details.get("user_message") or exc)
            self._observer.on_role_failed(str(exc.details.get("role", "craft")), str(exc))
        if self._buyer_review_available and not outcome.interruption and outcome.best.gates.passed:
            await self._review_for_purchase(outcome, campaign, request, previous)
        if self._critic is not None:
            for version in outcome.versions:
                version.critic_skipped = version.critique is None
        if not outcome.best.gates.blocking:
            self._observer.on_email_accepted(brief.position, outcome.best)
        return outcome

    async def _review_for_purchase(
        self, outcome: EmailOutcome, campaign: CampaignBrief, request: CampaignRequest, previous: list[Email],
    ) -> None:
        """One advisory read and, if the rewrite is unused, one targeted comparison."""
        available = self._buyer_review_available
        if available is None or not available():
            return
        champion = outcome.best
        outcome.champion_attempt = champion.attempt
        brief = outcome.selected_brief
        audience = brief.target_audience or campaign.reader_segment or campaign.reader
        existing_ask = champion.email.call_to_action.strip().casefold()
        sender_directions = f"{request.request}\n{brief.steering.render()}".casefold()
        can_edit_reply = bool(
            brief.destination_kind == "reply" and not brief.next_step_url and not request.cta_url
            and existing_ask and existing_ask not in sender_directions
        )

        async def read(email: Email, *, concern: str = "") -> BuyerReview:
            compare = bool(concern)
            self._observer.on_role_started(
                "blind_reader", f"Email {brief.position} · " + ("comparing a targeted edit" if compare else "buyer review"),
            )
            result = await self._reader.review_purchase(
                email, audience=audience, can_edit_reply=can_edit_reply,
                original=champion.email if compare else None,
                concern=concern,
            )
            self._observer.on_role_finished("blind_reader", result.finding, {"buyer_review": result.model_dump()})
            return result

        try:
            review = outcome.buyer_review = await read(champion.email)
            if review.route == "keep":
                return
            action = "Revisit the brief" if review.route in ("brief", "reframe") else "Copy suggestion"
            outcome.buyer_review_note = f"Buyer review. {action}. {review.finding} {review.suggestion}"
            if len(outcome.versions) > self._max_revisions or not available():
                return
            fields: tuple[BuyerEditField, ...]
            if review.route == "reframe":
                fields = ("subject", "preview_text", "headline", "body")
                direction = "Reframe the copy around the buyer's decision using the same argument."
            elif review.field and (review.field != "call_to_action" or can_edit_reply):
                fields = (review.field,)
                direction = f"Revise only {review.field}."
            else:
                return
            ask_constraint = (
                "Keep one question serving the same reply intent. Follow the user's exact wording if supplied. "
                "Do not add a link, second ask or unsupported follow-up."
                if fields == ("call_to_action",) else "Keep the original call to action."
            )
            attempt = len(outcome.versions) + 1
            draft = await self._revise(
                champion, outcome.brief, campaign, request, previous, attempt,
                critique_notes=(
                    f"Targeted buyer edit. {direction} {review.finding} {review.suggestion} "
                    "Preserve the audience, sender, offer, buying argument, proofs and buying conditions. "
                    + ask_constraint
                ),
                target_fields=fields,
            )
            if draft == champion.email or not available():
                return
            candidate = await self._judge_draft(draft, outcome.brief, attempt, previous, idea=champion.idea)
            outcome.versions.append(candidate)
            if candidate.gates.blocking or candidate.missing_essential_proof or not available():
                return
            comparison = await read(candidate.email, concern=review.finding)
            if comparison.route == "keep":
                outcome.champion_attempt = attempt
                outcome.buyer_review = comparison
                outcome.buyer_review_note = ""
        except (OutputValidationError, ProviderError, CraftError) as exc:
            outcome.buyer_review_note = outcome.buyer_review_note or "Buyer review unavailable. The source-reviewed draft was kept."
            outcome.buyer_review_interrupted = isinstance(exc, ProviderError)
            # Raw CLI output belongs in the server logs. The run trace keeps
            # the typed cause and phase alongside its model-call event.
            role = str(exc.details.get("role") or "blind_reader")
            cause = str(exc.details.get("cause") or type(exc).__name__)
            quota = self._writer._session.quota_role == role
            logger.warning("Buyer edit interrupted in %s (%s, quota=%s): %s", role, cause, quota, exc)
            self._observer.on_role_failed(
                role,
                f"Buyer review interrupted ({'subscription quota' if quota else cause}). Kept the source-reviewed draft.",
            )

    async def _review_claims(
        self, draft: Email, brief: EmailBrief, report: GateReport, repair: FactualRepair | None = None,
        *, retry_references: bool = False,
    ) -> GateReport:
        if report.blocking:
            return report
        if self._cancelled():
            return report.extend(GateReport(issues=[GateIssue(
                gate="claim-review", detail="Cancelled before this version's AI source review.",
            )]))
        self._observer.on_role_started("claim_reviewer", f"Email {brief.position} · checking claims against sources")
        reviewed = await self._claim_reviewer.review(
            email=draft, brief=brief, artifacts=self._artifacts, hints=report, corpus=self._corpus,
            repair=repair, retry_references=retry_references,
        )
        self._observer.on_role_finished("claim_reviewer",
            "Source review passed" if reviewed.passed else "Source review needs a correction",
            {"semantic_review": reviewed.semantic_review, "passed": reviewed.passed})
        return report.extend(reviewed)

    async def _craft_into(
        self,
        outcome: EmailOutcome,
        brief: EmailBrief,
        campaign: CampaignBrief,
        request: CampaignRequest,
        previous: list[Email],
    ) -> None:

        # The bake-off has already paid for the winner's gates and cold read;
        # `screened` carries them into the first judgment so the loop does not
        # buy the same reading twice.
        draft, screened, discarded, idea = await self._first_draft(
            brief, campaign, request, previous
        )
        outcome.discarded = discarded
        repair = None
        retry_references = False

        for attempt in range(1, self._max_revisions + 2):
            champion = outcome.best if outcome.versions else None
            version = await self._judge_draft(
                draft, brief, attempt, previous, screened=screened, idea=idea, repair=repair,
                retry_references=retry_references,
            )
            screened = None
            retry_references = False
            outcome.versions.append(version)

            # Whether this attempt is the one to keep, settled before anything
            # else is bought. A duel where there is a judge, the free checks
            # and the cold reader where there is not.
            improved = champion is None or await self._prefers(version, champion, brief)
            if improved:
                outcome.champion_attempt = version.attempt

            last_attempt = attempt > self._max_revisions
            stalled = champion is not None and not improved

            if last_attempt or stalled:
                # No rewrite is going to be bought, so the critic has no
                # consumer: its entire output is a list of edits for a pass
                # that will not happen. This is the ordering that matters -
                # the old loop critiqued first and discovered afterwards that
                # the rewrite had stalled, which in a measured run bought a
                # deep-tier call, 49 seconds and 13% of the run for nothing.
                pivot_brief = self._pivot_brief(outcome) if stalled else None
                if pivot_brief is not None and not last_attempt:
                    repair = None
                    pivot = pivot_brief.single_idea
                    outcome.pivoted_to = pivot
                    self._observer.on_phase(
                        "craft",
                        f"Email {brief.position}: rewriting stopped moving this argument - "
                        f"trying a different one instead ({pivot})",
                        {"position": brief.position, "attempt": attempt, "pivot": pivot},
                    )
                    draft, idea = await self._pivot_draft(
                        outcome,
                        pivot_brief,
                        campaign,
                        request,
                        previous,
                        attempt + 1,
                    )
                    continue
                if stalled:
                    outcome.stopped_early = True
                    self._announce_stall(brief, attempt)
                break

            if self._cancelled():
                # A stop was requested while this attempt's cold read was in
                # flight. That call already happened and is kept - breaking
                # here only skips the critique and revise this attempt would
                # otherwise have bought.
                break

            if any(issue.gate == "review-unavailable" for issue in version.gates.blocking):
                self._observer.on_phase("craft", "Source review could not be validated; preserving the draft without approval")
                break
            version.critique = await self._critique(version, brief, campaign, attempt)
            if version.ships and not version.read.material_revision:
                break
            if version.critique is not None and version.critique.requires_new_strategy:
                pivot_brief = self._pivot_brief(outcome)
                if pivot_brief is not None:
                    repair = None
                    pivot = pivot_brief.single_idea
                    outcome.pivoted_to = pivot
                    self._observer.on_phase(
                        "craft",
                        f"Email {brief.position}: the critic found a strategy/material problem - "
                        f"trying a different argument instead ({pivot})",
                        {
                            "position": brief.position,
                            "attempt": attempt,
                            "pivot": pivot,
                            "failure_mode": version.critique.failure_mode,
                        },
                    )
                    draft, idea = await self._pivot_draft(
                        outcome,
                        pivot_brief,
                        campaign,
                        request,
                        previous,
                        attempt + 1,
                    )
                    continue
                outcome.unresolved_strategy = (
                    version.critique.strategy_gap
                    or version.critique.summary
                    or "The selected argument needs material the campaign does not contain."
                )
                outcome.unresolved_failure_mode = version.critique.failure_mode
                self._observer.on_phase(
                    "craft",
                    f"Email {brief.position}: another writing pass cannot resolve "
                    f"{outcome.unresolved_strategy}",
                    {
                        "position": brief.position,
                        "attempt": attempt,
                        "failure_mode": version.critique.failure_mode,
                    },
                )
                break

            logger.info(
                "craft: email %d attempt %d did not land (%s) - revising",
                brief.position,
                attempt,
                version.describe(),
            )
            idea = version.idea
            repair = self._repair_for(version, brief)
            draft = await self._revise(
                version, brief, campaign, request, previous, attempt + 1,
                critique_notes=version.critique.render() if version.critique else "",
                history=_history(outcome.versions, outcome.discarded),
                repair=repair,
            )
            if draft == version.email:
                # Nothing changed, so nothing needs measuring again: the gates
                # would return the same report and a cold read would return a
                # different number for the same words, which is noise the loop
                # would then act on. Handing the last attempt's readings
                # forward makes the comparison exact - the two versions score
                # identically, `_prefers` says so deterministically, and the
                # loop treats it as the stall it is and pivots or stops.
                self._observer.on_phase(
                    "craft",
                    f"Email {brief.position}: rewrite {attempt} came back as the draft it was "
                    "rewriting - not reading it again",
                    {"position": brief.position, "attempt": attempt + 1},
                )
                screened = (version.gates, version.substantiation, version.read)

        if not self._cancelled():
            await self._critique_for_the_record(outcome, brief, campaign)
            if not outcome.unresolved_strategy:
                await self._polish_subject(outcome, brief, previous, campaign)
    async def rework(
        self,
        *,
        outcome: EmailOutcome,
        campaign: CampaignBrief,
        request: CampaignRequest,
        previous: list[Email],
        instruction: str,
    ) -> EmailOutcome:
        """One extra pass driven by something outside this email - the
        sequence pass finding that it repeats email 2's opening move, say."""
        champion = outcome.best
        attempt = len(outcome.versions) + 1
        repair = self._repair_for(champion, outcome.brief)
        draft = await self._revise(
            champion,
            outcome.brief,
            campaign,
            request,
            previous,
            attempt,
            critique_notes=instruction,
            history=_history(outcome.versions, outcome.discarded),
            repair=repair,
        )
        version = await self._judge_draft(
            draft, outcome.brief, attempt, previous, idea=champion.idea, repair=repair,
        )
        outcome.versions.append(version)
        if await self._prefers(version, champion, outcome.brief):
            outcome.champion_attempt = version.attempt
        if not outcome.best.gates.blocking:
            self._observer.on_email_accepted(outcome.brief.position, outcome.best)
        return outcome

    # ------------------------------------------------------------- internals

    async def _first_draft(
        self,
        brief: EmailBrief,
        campaign: CampaignBrief,
        request: CampaignRequest,
        previous: list[Email],
    ) -> tuple[
        Email,
        tuple[GateReport, Substantiation, PanelRead] | None,
        list[EmailVersion],
        str,
    ]:
        if self._candidates <= 1:
            draft = await self._draft(brief, campaign, request, previous)
            return draft, None, [], brief.single_idea
        return await self._bake_off(brief, campaign, request, previous)

    async def _draft(
        self,
        brief: EmailBrief,
        campaign: CampaignBrief,
        request: CampaignRequest,
        previous: list[Email],
    ) -> Email:
        self._observer.on_role_started(
            "email_writer",
            f"Email {brief.position} · first draft",
            {"position": brief.position, "attempt": 1},
        )
        draft = await self._writer.draft(
            brief=brief,
            campaign=campaign,
            request=request,
            artifacts=self._artifacts,
            previous=previous,
        )
        self._observer.on_draft(brief.position, 1, draft)
        self._observer.on_role_finished(
            "email_writer", f'Drafted "{draft.subject}"', {"subject": draft.subject}
        )
        return draft

    async def _bake_off(
        self,
        brief: EmailBrief,
        campaign: CampaignBrief,
        request: CampaignRequest,
        previous: list[Email],
    ) -> tuple[Email, tuple[GateReport, Substantiation, PanelRead], list[EmailVersion], str]:
        """Several arguments written, one kept.

        Mechanical checks, source judgment and the cold read decide the winner. The critic
        and every rewrite are spent afterwards on the survivor, where they
        compound, instead of being split across drafts that are about to be
        thrown away - three half-refined candidates are worse than one refined
        one, and cost the same.

        The candidates are drafted concurrently but announced as a single
        role turn: they are one decision, they are billed together, and the
        observer's step bookkeeping pairs one start with one finish.
        """
        bets = _bets(brief, self._candidates)
        self._observer.on_role_started(
            "email_writer",
            f"Email {brief.position} · {len(bets)} candidate(s), first draft",
            {
                "position": brief.position,
                "attempt": 1,
                "candidates": len(bets),
                "ideas": [candidate.single_idea for candidate, _ in bets],
            },
        )
        written = await asyncio.gather(
            *(
                self._writer.draft(
                    brief=candidate,
                    campaign=campaign,
                    request=request,
                    artifacts=self._artifacts,
                    previous=previous,
                    opening_move=move,
                )
                for candidate, move in bets
            ),
            return_exceptions=True,
        )
        drafted = [
            (bets[index][0], item)
            for index, item in enumerate(written)
            if isinstance(item, Email)
        ]
        if not drafted:
            # Every candidate failed, which makes it the format and not the
            # angle. Surface the first failure rather than a summary of four.
            raise next(item for item in written if isinstance(item, BaseException))
        for failure in (item for item in written if isinstance(item, BaseException)):
            logger.info("craft: one candidate for email %d failed - %s", brief.position, failure)

        kept, duplicates = _distinct(drafted)
        for candidate, _ in duplicates:
            logger.info(
                "craft: email %d candidate %r came back as one already drafted - dropped",
                brief.position,
                candidate.single_idea,
            )
        for _, draft in kept:
            self._observer.on_draft(brief.position, 1, draft)
        self._observer.on_role_finished(
            "email_writer",
            f"{len(kept)} candidate(s): "
            + "; ".join(f'"{draft.subject}"' for _, draft in kept)
            + (
                f" ({len(duplicates)} came back as a repeat and was dropped before it was read)"
                if duplicates
                else ""
            ),
            {"subjects": [draft.subject for _, draft in kept], "dropped": len(duplicates)},
        )

        checked = []
        for candidate, draft in kept:
            gates, substantiation = self._check(draft, candidate, previous)
            gates = await self._review_claims(draft, candidate, gates)
            checked.append((gates, substantiation))
        # A candidate a blocking gate has already vetoed cannot win this
        # bake-off however well it reads: `EmailVersion.measured` puts the gate
        # first and the score second, so the comparison is settled before
        # anybody is asked. Reading one anyway buys a whole panel per blocked
        # draft to produce a number nothing downstream consumes - three readers
        # each, on a preset that writes four candidates. The gates already ran
        # before anything was paid for; acting on what they said is the other
        # half of that, and it was missing.
        #
        # Unless every candidate is blocked, in which case the gates have said
        # nothing about *which* to keep and the cold read is the only
        # instrument left that can.
        readable = [index for index, (gates, _) in enumerate(checked) if not gates.blocking]
        if not readable:
            readable = list(range(len(kept)))
        vetoed = len(kept) - len(readable)
        self._observer.on_role_started(
            "blind_reader",
            f"Email {brief.position} · {len(readable)} candidate(s) read cold by "
            f"{len(self._personas)} reader(s)"
            + (
                f" ({vetoed} broke an automatic check and cannot win - not read)"
                if vetoed
                else ""
            ),
            {
                "position": brief.position,
                "attempt": 1,
                "candidates": len(readable),
                "vetoed": vetoed,
            },
        )
        reported = await asyncio.gather(
            *(self._reader.read(kept[index][1], self._personas) for index in readable)
        )
        reads: list[PanelRead] = [PanelRead() for _ in kept]
        for index, read in zip(readable, reported, strict=True):
            reads[index] = read
        candidates = [
            EmailVersion(
                attempt=1,
                email=draft,
                gates=gate,
                substantiation=substantiation,
                read=read,
                idea=candidate.single_idea,
            )
            for (candidate, draft), (gate, substantiation), read in zip(
                kept, checked, reads, strict=True
            )
        ]
        # `max` keeps the first of equal candidates, so the drafts stay ranked
        # in the order they were written when nothing separates them - which is
        # the order the strategist ranked the ideas in.
        winner = max(candidates, key=lambda item: item.measured)
        self._observer.on_role_finished(
            "blind_reader",
            "Candidates scored "
            + ", ".join(f"{reads[index].pull:.0f}/10" for index in readable)
            + f' - kept "{winner.email.subject}"',
            {
                "pull": winner.read.pull,
                "scores": [reads[index].pull for index in readable],
            },
        )
        losers = [item for item in candidates if item is not winner]
        winner = await self._run_off(winner, losers, brief)
        losers = [item for item in candidates if item is not winner]
        # Announced for the winner only: these are the readings the rest of
        # the loop actually works from, and the timeline is a record of what
        # happened to the email that shipped.
        self._observer.on_gates(brief.position, 1, winner.gates)
        self._observer.on_read(brief.position, 1, winner.read)
        return (
            winner.email,
            (winner.gates, winner.substantiation, winner.read),
            losers,
            winner.idea,
        )

    async def _run_off(
        self, winner: EmailVersion, losers: list[EmailVersion], brief: EmailBrief
    ) -> EmailVersion:
        """The two best candidates, put in front of the reader together.

        The scores have already ranked the field, and between the top two they
        routinely cannot: a bake-off whose candidates come back 5, 5 and 4 has
        told us which one to throw away and nothing about the other two. That
        is the comparison worth one more reaction, and only that one - running
        the whole field pairwise costs a call per pair to re-answer a question
        the scores have already settled for the bottom of it.
        """
        if self._judge is None or not losers:
            return winner
        runner_up = max(losers, key=lambda item: item.measured)
        # Gates, comprehension and the panel's explicit audience-fit verdict
        # settle eligibility. A pairwise preference cannot make an argument
        # applicable to a reader whose situation it presupposes.
        if winner.measured[:3] != runner_up.measured[:3]:
            return winner
        self._observer.on_role_started(
            "preference_judge",
            f"Email {brief.position} · the two best candidates, read side by side",
            {"position": brief.position, "attempt": 1},
        )
        duel = await self._judge.duel(
            challenger=runner_up.email, champion=winner.email, personas=self._personas
        )
        runner_up.duel = duel
        self._observer.on_role_finished(
            "preference_judge",
            f'"{runner_up.email.subject}" vs "{winner.email.subject}" - {duel.render()}',
            {"challenger_won": duel.challenger_wins},
        )
        return runner_up if duel.challenger_wins else winner

    async def _prefers(
        self, challenger: EmailVersion, champion: EmailVersion, brief: EmailBrief
    ) -> bool:
        """Whether the new version replaces the one that held the title.

        Gates first and deterministically: a draft making an unsupported claim
        does not get to win a popularity contest. Past that the question is
        which one a reader would act on, and that is a choice between two
        concrete emails rather than a comparison of two numbers - which is the
        change that makes "did this rewrite help" answerable at all. Without a
        judge the loop falls back to the numbers, and to the old rule that a
        tie leaves the incumbent standing.

        Evidence retention is judged in context by the source reviewer and
        preference reader, not by lexical overlap or a counter veto.
        """
        if bool(challenger.gates.blocking) is not bool(champion.gates.blocking):
            return not challenger.gates.blocking
        if challenger.missing_essential_proof != champion.missing_essential_proof:
            return not challenger.missing_essential_proof
        if challenger.read.understood != champion.read.understood:
            return challenger.read.understood
        if _unchanged(challenger.email, champion.email):
            # The rewrite came back as the email it was rewriting. There is
            # nothing here to prefer, and a ballot cast on two copies of one
            # email is a coin flip that can hand the title to the later
            # attempt - after which the receipt says a rewrite was preferred
            # when no word moved. The incumbent stands, as it does on any tie.
            return False
        if (self._judge is None and challenger.read.landed and champion.read.landed
                and bool(challenger.read.material_revision) != bool(champion.read.material_revision)):
            return not challenger.read.material_revision
        if self._judge is not None and challenger.read.has_verdict and champion.read.has_verdict:
            if challenger.read.relevant != champion.read.relevant:
                self._observer.on_phase(
                    "craft",
                    f"Email {brief.position}: relevance assessments differ - comparing both "
                    "drafts against the same audience before choosing",
                    {"position": brief.position, "attempt": challenger.attempt},
                )
            self._observer.on_role_started(
                "preference_judge",
                f"Email {brief.position} · rewrite {challenger.attempt - 1} read against the "
                "version it would replace",
                {"position": brief.position, "attempt": challenger.attempt},
            )
            duel = await self._judge.duel(
                challenger=challenger.email, champion=champion.email, personas=self._personas
            )
            challenger.duel = duel
            self._observer.on_role_finished(
                "preference_judge",
                duel.render(),
                {"challenger_won": duel.challenger_wins},
            )
            if duel.decided:
                return duel.challenger_wins
        # With no comparison available, keep the conservative fallback. The
        # original relevance findings also remain on the delivery report;
        # winning a duel does not turn a disputed draft into an approved one.
        return challenger.measured > champion.measured

    def _pivot_brief(self, outcome: EmailOutcome) -> EmailBrief | None:
        """The best complete argument this email has not tried yet, or none.

        One pivot per email. A second one is a campaign whose brief was wrong
        about who it is writing to, and no amount of re-arguing fixes that -
        it goes on the receipt instead, where the user can act on it.
        """
        if outcome.pivoted_to:
            return None
        tried = {
            normalized(version.idea)
            for version in [*outcome.versions, *outcome.discarded]
            if version.idea
        }
        tried.add(normalized(outcome.brief.single_idea))
        for argument in outcome.brief.alternative_arguments:
            if normalized(argument.single_idea) not in tried:
                return outcome.brief.with_argument(argument)
        # Historical briefs only carried claim strings. Preserve their old
        # behavior, while every newly generated brief takes the complete path.
        for idea in outcome.brief.alternative_ideas:
            if normalized(idea) not in tried:
                return outcome.brief.model_copy(update={"single_idea": idea})
        return None

    async def _pivot_draft(
        self,
        outcome: EmailOutcome,
        brief: EmailBrief,
        campaign: CampaignBrief,
        request: CampaignRequest,
        previous: list[Email],
        attempt: int,
    ) -> tuple[Email, str]:
        """A fresh draft on a different claim - not a rewrite of the old one.

        Deliberately not routed through `_revise`: a rewrite is handed the
        draft it is replacing and told to keep what worked, which is exactly
        the instruction that would drag the argument that has just been
        measured twice into the one that has not been tried at all.
        """
        self._observer.on_role_started(
            "email_writer",
            f"Email {brief.position} · a different argument",
            {"position": brief.position, "attempt": attempt, "idea": brief.single_idea},
        )
        draft = await self._writer.draft(
            brief=brief,
            campaign=campaign,
            request=request,
            artifacts=self._artifacts,
            previous=previous,
            history=_history(outcome.versions, outcome.discarded),
        )
        self._observer.on_draft(brief.position, attempt, draft)
        self._observer.on_role_finished(
            "email_writer", f'Drafted "{draft.subject}"', {"subject": draft.subject}
        )
        return draft, brief.single_idea

    def _announce_stall(self, brief: EmailBrief, attempt: int) -> None:
        logger.info(
            "craft: email %d attempt %d was not preferred to the version before it - stopping",
            brief.position,
            attempt,
        )
        # Deliberately does not name the reader. A rewrite fails to take the
        # title either because a reader preferred the incumbent or because it
        # dropped the proof the incumbent carried, and the second one is
        # announced by `_prefers` on the line above this. Saying "the reader
        # preferred" in both cases attributes a deterministic decision to a
        # vote nobody cast.
        self._observer.on_phase(
            "craft",
            f"Email {brief.position}: rewrite {attempt - 1} was not preferred to the version "
            f"before it - stopping rather than spending "
            f"{self._max_revisions - attempt + 1} more rewrite(s) on it",
            {
                "position": brief.position,
                "attempt": attempt,
                "rewrites_left": self._max_revisions - attempt + 1,
            },
        )

    def _repair_for(self, version: EmailVersion, brief: EmailBrief) -> FactualRepair | None:
        return version.factual_repair or factual_repair(
            version.email, _brief_for_idea(brief, version.idea),
            self._artifacts, version.gates, self._corpus,
        )

    async def _revise(
        self,
        version: EmailVersion,
        brief: EmailBrief,
        campaign: CampaignBrief,
        request: CampaignRequest,
        previous: list[Email],
        attempt: int,
        critique_notes: str,
        history: str = "",
        repair: FactualRepair | None = None,
        target_fields: tuple[BuyerEditField, ...] = (),
    ) -> Email:
        self._observer.on_role_started(
            "email_writer",
            f"Email {brief.position} · rewrite {attempt - 1}",
            {"position": brief.position, "attempt": attempt},
        )
        active_brief = _brief_for_idea(brief, version.idea)
        if target_fields == ("call_to_action",):
            draft = await self._writer.revise_reply(version.email, active_brief, request, critique_notes)
        else:
            draft = await self._writer.revise(
                draft=version.email,
                brief=active_brief,
                campaign=campaign,
                request=request,
                artifacts=self._artifacts,
                previous=previous,
                gates=version.gates,
                read=version.read,
                critique_notes="\n\n".join(filter(None, (
                    critique_notes, self._selected_review_facts(version.critique, active_brief),
                    self._review_sources(version.read, active_brief),
                ))),
                history=history,
                repair=repair,
            )
        if target_fields:
            draft = version.email.model_copy(update={field: getattr(draft, field) for field in target_fields})
        self._observer.on_draft(brief.position, attempt, draft)
        self._observer.on_role_finished(
            "email_writer", f'Rewrote as "{draft.subject}"', {"subject": draft.subject}
        )
        return draft

    async def _judge_draft(
        self,
        draft: Email,
        brief: EmailBrief,
        attempt: int,
        previous: list[Email],
        screened: tuple[GateReport, Substantiation, PanelRead] | None = None,
        idea: str = "",
        repair: FactualRepair | None = None,
        retry_references: bool = False,
    ) -> EmailVersion:
        """Free checks first, then the cold reader.

        The order is a cost decision as much as a quality one: the gates cost
        nothing and catch the failures that would make every later opinion
        moot, so they run before anything is paid for. `screened` is that same
        pair already bought during the bake-off, for the one draft that won it.

        The critic is not here any more. It used to run inside this method, on
        every attempt, before anybody had decided whether a rewrite would
        follow - so on the attempt where the loop then stopped, its whole
        output was edits for a pass that never happened. It is bought by the
        caller, after that decision.
        """
        if screened is not None:
            gates, substantiation, read = screened
        else:
            active_brief = _brief_for_idea(brief, idea)
            gates, substantiation = self._check(draft, active_brief, previous)
            gates = await self._review_claims(draft, active_brief, gates, repair, retry_references=retry_references)
            self._observer.on_gates(brief.position, attempt, gates)

            read = PanelRead()
            if self._read_cold:
                self._observer.on_role_started(
                    "blind_reader",
                    f"Email {brief.position} · read cold by {len(self._personas)} reader(s)",
                    {"position": brief.position, "attempt": attempt},
                )
                read = await self._reader.read(draft, self._personas)
                self._observer.on_read(brief.position, attempt, read)
                self._observer.on_role_finished(
                    "blind_reader",
                    f"Pull {read.pull:.0f}/10 - {read.verdict_line()}",
                    {"pull": read.pull},
                )
        return EmailVersion(
            attempt=attempt,
            email=draft,
            gates=gates,
            substantiation=substantiation,
            read=read,
            idea=idea or brief.single_idea,
            factual_repair=repair,
        )

    async def _critique(
        self, version: EmailVersion, brief: EmailBrief, campaign: CampaignBrief, attempt: int
    ) -> Critique | None:
        if self._critic is None:
            return None
        self._observer.on_role_started(
            "conversion_critic",
            f"Email {brief.position} · conversion critique",
            {"position": brief.position, "attempt": attempt},
        )
        critique = await self._critic.critique(
            email=version.email,
            brief=_brief_for_idea(brief, version.idea),
            campaign=campaign,
            artifacts=self._artifacts,
            read=version.read,
            gates=version.gates,
            substantiation=version.substantiation,
            source_context=self._review_sources(version.read, _brief_for_idea(brief, version.idea)),
        )
        self._observer.on_critique(brief.position, attempt, critique)
        self._observer.on_role_finished(
            "conversion_critic",
            f"{critique.verdict} ({critique.failure_mode}) - "
            f"{len(critique.edits)} edit(s) requested",
            {
                "verdict": critique.verdict,
                "failure_mode": critique.failure_mode,
                "strategy_gap": critique.strategy_gap,
            },
        )
        return critique

    async def _critique_for_the_record(
        self, outcome: EmailOutcome, brief: EmailBrief, campaign: CampaignBrief
    ) -> None:
        """One critique on a run that never bought one.

        A run configured for no rewrites at all would otherwise never critique
        anything, and the critique is not only an instruction to the writer:
        its brief drift and unspent evidence are what the user is shown about
        why an email is the way it is, and an email with no judgment on the
        record at all is a worse deliverable than a critique nobody could act
        on. This is the only place a critique is knowingly bought after the
        outcome is decided, and it happens at most once per email.
        """
        if self._critic is None or any(version.critic_judged for version in outcome.versions):
            return
        best = outcome.best
        best.critique = await self._critique(best, brief, campaign, best.attempt)
        if best.critique is not None and best.critique.requires_new_strategy:
            outcome.unresolved_strategy = (
                best.critique.strategy_gap
                or best.critique.summary
                or "The selected argument needs material the campaign does not contain."
            )
            outcome.unresolved_failure_mode = best.critique.failure_mode

    async def _polish_subject(
        self, outcome: EmailOutcome, brief: EmailBrief, previous: list[Email],
        campaign: CampaignBrief,
    ) -> None:
        """The last thing that happens to an email, and the only one after it
        has been judged.

        Placed here because the subject is the one part of the deliverable the
        rest of the loop cannot improve - every rewrite replaces it as a
        by-product of replacing the body - and because there is no point paying
        to optimise the line on a draft that is about to be thrown away.

        The body is untouched. The existing panel assessment describes the
        earlier subject/body combination, not a fresh read of this final pair;
        inbox comparisons are simulated preferences, not measured open rates.

        Every alternative is gated *before* it is read, because a subject can
        repeat an earlier email's word for word or carry a figure the ledger
        does not license. That used to happen afterwards: the broken line was
        scanned at full price, could win the field, and was then reverted - so
        the email kept the line it started with even when a clean alternative
        had scanned better than it. Screening first costs the same and makes
        the winner takeable.
        """
        if self._subjects is None or self._subject_variants < 1:
            return
        best = outcome.best
        if best.gates.blocking:
            return
        active_brief = _brief_for_idea(brief, best.idea)
        # Checked once per distinct line: the screen and the swap that follows
        # it ask the same question of the same email, and `_check` walks the
        # ledger and the whole sequence to answer it.
        checked: dict[tuple[str, str], tuple[GateReport, Substantiation]] = {}

        def check(candidate: Email) -> tuple[GateReport, Substantiation]:
            key = (candidate.subject, candidate.preview_text)
            if key not in checked:
                checked[key] = self._check(candidate, active_brief, previous)
            return checked[key]

        def clean(candidate: Email) -> bool:
            # Existing defects need not empty the field, but they cannot
            # license an additional failure introduced by the new header.
            gates, _ = check(candidate)
            existing = {(issue.gate, issue.detail) for issue in best.gates.blocking}
            return all((issue.gate, issue.detail) in existing for issue in gates.blocking)

        self._observer.on_role_started(
            "subject_writer",
            f"Email {brief.position} · {self._subject_variants} alternative subject lines",
            {"position": brief.position, "variants": self._subject_variants},
        )
        segment = self._artifacts.audience.match(campaign.reader_segment, campaign.reader)
        improved, summary = await self._subjects.improve(
            email=best.email,
            brief=active_brief,
            artifacts=self._artifacts,
            personas=self._personas,
            variants=self._subject_variants,
            screen=clean,
            audience_context=(
                segment.render_for_writing() if segment is not None
                else "No recipient history is established."
            ),
        )
        self._observer.on_role_finished("subject_writer", summary, {"subject": improved.subject})
        if (improved.subject, improved.preview_text) == (best.email.subject, best.email.preview_text):
            return
        gates, substantiation = check(improved)
        gates = await self._review_claims(improved, active_brief, gates, best.factual_repair)
        self._observer.on_gates(brief.position, best.attempt, gates)
        if gates.blocking:
            return
        best.email = improved
        best.gates, best.substantiation = gates, substantiation


def _brief_for_idea(brief: EmailBrief, idea: str) -> EmailBrief:
    """Resolve a version's idea back to the complete argument that produced it."""
    argument = brief.argument_for(idea)
    if argument is not None:
        return brief.with_argument(argument)
    # Compatibility for stored briefs from before complete alternatives.
    return brief.model_copy(update={"single_idea": idea}) if idea else brief


def _bets(brief: EmailBrief, candidates: int) -> list[tuple[EmailBrief, str]]:
    """Which complete argument each candidate uses, and where it starts.

    The brief's own idea is always the first bet - it is the one the strategist
    chose with everything in front of it, and a bake-off that does not include
    it is not testing the strategy, it is replacing it. After that come the
    complete alternatives it named, best first, each on a different opening
    move. Historical string-only alternatives retain their old behavior.

    Where there are fewer alternatives than candidates the remaining drafts
    fall back to the brief's idea on an unused opening move, which is what this
    function did in its entirety before the brief carried alternatives.
    """
    arguments = [brief]
    arguments.extend(brief.with_argument(item) for item in brief.alternative_arguments)
    arguments.extend(
        brief.model_copy(update={"single_idea": idea}) for idea in brief.alternative_ideas
    )
    arguments = arguments[:candidates]
    arguments += [brief] * (candidates - len(arguments))
    return list(zip(arguments, _OPENING_MOVES[:candidates], strict=True))


def _unchanged(draft: Email, previous: Email) -> bool:
    """Whether a rewrite came back as the email it was rewriting.

    Exact, on the rendered deliverable, so it can only ever be true of a draft
    where provably nothing moved - not even a blank line, which is copy here
    and which the structural rules count. A looser comparison would have to
    guess whether a change was a real one, and this decides whether a whole
    panel is bought.
    """
    return render_review(draft).strip() == render_review(previous).strip()


def _distinct(
    drafted: list[tuple[EmailBrief, Email]],
) -> tuple[list[tuple[EmailBrief, Email]], list[tuple[EmailBrief, Email]]]:
    """Drop only identical rendered copies. Shared subjects/openings can
    develop different arguments; their relevance is a model decision.
    """
    kept: list[tuple[EmailBrief, Email]] = []
    repeats: list[tuple[EmailBrief, Email]] = []
    seen: set[str] = set()
    for candidate, draft in drafted:
        text = render_review(draft)
        if text in seen:
            repeats.append((candidate, draft))
            continue
        seen.add(text)
        kept.append((candidate, draft))
    return kept, repeats
