"""The campaign brief: the single artifact that decides whether the copy is good.

Everything before this phase gathers; everything after it executes. A writer
handed a brief that names one idea, the evidence that carries it and the
objection it has to beat cannot write a generic email - there is no room left
for one. A writer handed "write a compelling onboarding email" has nothing but
room.

The briefs are also where sequence design happens, and it happens before a
single word is written. Deciding email 3's angle after emails 1 and 2 have
already spent the two strongest proofs is how sequences end up with a good
opener and four pieces of filler.
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.market.audience_research import EvidenceReference, ReportedMethod
from app.marketing.acquisition import AcquisitionChoice
from app.marketing.contract import DeliverableContract
from app.marketing.intent import CampaignIntent


class EssentialProof(BaseModel):
    evidence_ids: list[str] = Field(min_length=1)
    purpose: str = Field(min_length=1)


class BuyerTrigger(BaseModel):
    text: str
    source_quotes: dict[str, str]
    qualification: str = ""


class BuyerSwitchContext(BaseModel):
    current_method: ReportedMethod
    reported_friction: str
    friction_evidence: EvidenceReference


class DecisionExample(BaseModel):
    """Illustrative buyer situation with a product operation grounded in evidence."""

    situation: str = Field(min_length=1)
    current_task: str = Field(min_length=1)
    decision_at_stake: str = Field(min_length=1)
    product_operation: str = Field(min_length=1)
    observable_result: str = Field(min_length=1)
    evidence_ids: list[str] = Field(min_length=1)
    before: str = ""
    after: str = ""
    buyer_consequence: str = ""


class BuyingDecision(BaseModel):
    """A conditional interpretation of the offer for this audience."""

    current_alternative: str = Field(min_length=1)
    tradeoff: str = Field(min_length=1)
    reason_to_choose: str = Field(min_length=1)


PresentationForm = Literal["risk", "missed_benefit", "before_after", "documented_example", "direct_explanation"]


class ArgumentPresentation(BaseModel):
    form: PresentationForm
    opening: str = Field(min_length=1)
    buyer_gain: str = Field(min_length=1)
    evidence_ids: list[str] = Field(min_length=1)
    next_step: str = Field(min_length=1)


class PresentationComparison(BaseModel):
    candidates: list[ArgumentPresentation] = Field(min_length=1, max_length=3)
    selected_form: PresentationForm
    selection_reason: str = Field(min_length=1)

    @property
    def selected(self) -> ArgumentPresentation | None:
        matches = [item for item in self.candidates if item.form == self.selected_form]
        return matches[0] if len(matches) == 1 else None

    def for_evidence(self, allowed: set[str]) -> "PresentationComparison | None":
        if self.selected is None or not set(self.selected.evidence_ids) <= allowed:
            return None
        return self.model_copy(update={
            "candidates": [item for item in self.candidates if set(item.evidence_ids) <= allowed],
        })


class ReplyQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=240)
    reader_interest: str = Field(min_length=1, max_length=240)
    effort: str = Field(min_length=1, max_length=160)
    decision_advanced: str = Field(min_length=1, max_length=240)
    intent: Literal["diagnostic", "choice", "interest"] | None = None


class ReplyRationale(BaseModel):
    """The reader's own reason to answer and the effort the reply takes."""

    reason_to_answer: str = Field(min_length=1)
    effort: str = Field(min_length=1)
    candidates: list[ReplyQuestion] = Field(default_factory=list, max_length=3)


class ValueCase(BaseModel):
    """Proposed reader value, not new factual authority.

    The strategist distinguishes operational value from the CTA's payoff and
    visible decision conditions from internal prohibitions. Missing in old briefs.
    """

    reader_benefit: str = ""
    commercial_consequence: str = ""
    buyer_situation: str = ""
    mechanism: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    decision_conditions: list[str] = Field(default_factory=list)
    essential_proofs: list[EssentialProof] = Field(default_factory=list)
    buyer_trigger_id: str = ""
    buyer_trigger: BuyerTrigger | None = None
    switch_context: BuyerSwitchContext | None = None
    decision_example: DecisionExample | None = None
    buying_decision: BuyingDecision | None = None
    primary_differentiator: EssentialProof | None = None
    presentation: PresentationComparison | None = None

    def planned_proofs(self) -> list[EssentialProof]:
        proof = self.primary_differentiator
        return [
            *([proof] if proof else []),
            *(item for item in self.essential_proofs
              if proof is None or set(item.evidence_ids) != set(proof.evidence_ids)),
        ]

    def for_evidence(self, allowed: set[str]) -> "ValueCase":
        # All dependencies are necessary: never keep a benefit with just the
        # surviving half of its support after normalization or user exclusions.
        if (not self.reader_benefit.strip() and self.switch_context is None
                or not self.evidence_ids or not set(self.evidence_ids) <= allowed):
            return ValueCase()
        example = self.decision_example
        differentiator = self.primary_differentiator
        return self.model_copy(update={
            "essential_proofs": [proof for proof in self.essential_proofs if set(proof.evidence_ids) <= allowed],
            "decision_example": example if example and set(example.evidence_ids) <= allowed else None,
            "primary_differentiator": (
                differentiator if differentiator and set(differentiator.evidence_ids) <= allowed else None
            ),
            "presentation": self.presentation.for_evidence(allowed) if self.presentation else None,
        })

    def render(self, allowed: set[str]) -> str:
        value = self.for_evidence(allowed)
        if not value.reader_benefit and value.switch_context is None:
            return ""
        decision = value.buying_decision
        presentation = value.presentation.selected if value.presentation else None
        return (
            ("Reader value to explain (proposed interpretation; verify against quoted evidence): "
             + value.reader_benefit if value.reader_benefit else "")
            + (f"\nPossible buying situation (illustration, never a fact about the recipient): "
               f"{value.buyer_situation}" if value.buyer_situation else "")
            + (f"\nCommercial consequence for the buyer: {value.commercial_consequence}"
               if value.commercial_consequence else "")
            + (f"\nBuying decision (frame conditionally unless established by sources): "
               f"If the reader currently relies on {decision.current_alternative}, "
               f"the tradeoff is {decision.tradeoff}. "
               f"The supported reason to choose the offer is {decision.reason_to_choose}."
               if decision else "")
            + (f"\nSelected presentation: {presentation.opening}\n"
               f"Buyer gain to make visible: {presentation.buyer_gain}\n"
               f"Presentation evidence: {', '.join(presentation.evidence_ids)}\n"
               "Use this presentation of the same argument. The brief's CTA governs the next step.\n"
               if presentation else "")
            + (f"\nReason to act in this audience: {value.buyer_trigger.text}"
               f"\nAudience sources: {value.buyer_trigger.source_quotes}"
               f"\nAudience source qualification: {value.buyer_trigger.qualification or 'none recorded'}"
               "\nKeep the recognizable reason to act legible. Use conditional framing for the reader."
               if value.buyer_trigger else "")
            + (f"\nReported method and friction: {value.switch_context.model_dump_json()}"
               "\nThese are audience observations. If useful, frame that situation conditionally and explain "
               "which supported operation addresses the friction. Only promise to preserve an advantage "
               "when the assigned product evidence establishes it. "
               "Avoid attributing the method to this recipient, claiming a tool lacks a feature, naming a competitor, "
               "or implying the buyer must replace the rest of their workflow."
               if value.switch_context else "")
            + "\nSupporting evidence: " + ", ".join(value.evidence_ids)
            + (f"\nIllustrative buyer decision: {value.decision_example.model_dump_json(exclude_defaults=True)}\n"
               "Keep the same concrete detail in the situation, supported operation and result. "
               "If the example has before and after details, make the difference visible in the email. "
               "Frame the situation as hypothetical and show what the reader could decide or do. "
               "The illustration is not itself proof or a customer result."
               if value.decision_example else "")
            + "".join(
                f"\n{'Primary differentiator' if proof is value.primary_differentiator else 'Essential proof'} "
                f"[{', '.join(proof.evidence_ids)}] - {proof.purpose}"
                for proof in value.planned_proofs()
            )
            + "\nConcrete operation that makes this useful: " + (value.mechanism or "check assigned quotations")
            + "\nConditions to check for the specific promise made in the draft: "
            + ("; ".join(value.decision_conditions) or "none identified; still check source conditions")
            + "\nInclude only qualifications necessary for that promise to be accurate. "
            "Preserve the supported mechanism and its useful consequence through edits. "
            "Internal prohibitions constrain claims; they are not an instruction to list warnings.\n"
        )


class PropositionLinks(BaseModel):
    problem_ids: list[str] = Field(default_factory=list)
    offer_id: str = ""
    action_id: str = ""
    selection_reason: str = ""
    next_step_url: str = ""
    destination_kind: Literal["web", "reply", "offline"] = "web"
    destination_rejected: bool = False
    argument_issue: str = Field(
        default="",
        description=(
            "An unresolved dependency that prevents the proposed argument or next-step payoff "
            "from being supported. Empty when the proposition is supported within stated "
            "limits; known exclusions belong in must_not_say or next_step_limit."
        ),
    )
    value_case: ValueCase = Field(default_factory=ValueCase)
    reply_rationale: ReplyRationale | None = None
    claim_conditions: list[str] = Field(default_factory=list)

    def render_conditions(self) -> str:
        if not self.claim_conditions:
            return ""
        return (
            "Conditions that apply to the relevant claim or action:\n"
            + "\n".join(f"- {item}" for item in self.claim_conditions)
            + "\nIf the draft makes a claim, keep the conditions needed to make that claim true. "
            "These planning notes do not require mentioning optional terms. Details about a price, "
            "quota or optional step apply only if the draft relies on that specific term. "
            "The user's explicit requirements and exclusions still apply.\n"
        )

    def render_reply_rationale(self, question: str) -> str:
        if self.destination_kind != "reply" or not self.reply_rationale:
            return ""
        selected = next((item for item in self.reply_rationale.candidates
                         if item.question == question), None)
        return (
            f"Reader's own reason to answer: {self.reply_rationale.reason_to_answer}\n"
            f"Effort to reply: {self.reply_rationale.effort}\n"
            + (f"Decision this particular question advances: {selected.decision_advanced}\n" if selected else "")
            + "Keep this connected to the buyer decision. A reply is not a promise of follow-up.\n"
        )


class ArgumentOption(PropositionLinks):
    """One complete commercial bet for an email slot.

    An alternative is useful only when everything that makes the claim true and
    actionable moves with it. A bare replacement for ``single_idea`` leaves the
    old evidence, objection and CTA attached to a new claim, which produces a
    coherent sentence and an incoherent email.
    """

    single_idea: str = ""
    felt_need: str = ""
    status_quo: str = ""
    why_it_fails: str = ""
    mechanism: str = ""
    belief_shift: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    must_not_say: list[str] = Field(default_factory=list)
    objection: str = ""
    call_to_action: str = ""
    #: The buyer decision this action makes easier, what the destination or
    #: action actually gives them, which ledger facts support that payoff, and
    #: the boundary it does not validate.  Keeping these with the proposition
    #: prevents a generic trial CTA from masquerading as an answer to a
    #: platform-specific integration question.
    next_step_decision: str = ""
    next_step_value: str = ""
    next_step_evidence_ids: list[str] = Field(default_factory=list)
    next_step_limit: str = ""
    subject_strategy: str = ""

    def render(self) -> str:
        evidence = ", ".join(self.evidence_ids) or "none assigned"
        return (
            self.value_case.render(set(self.evidence_ids))
            + self.render_conditions()
            + self.render_reply_rationale(self.call_to_action)
            + f"Idea: {self.single_idea}\n"
            f"Need: {self.felt_need or 'not established'}\n"
            f"Current approach: {self.status_quo or 'not established'}\n"
            f"Its supported limitation: {self.why_it_fails or 'not established'}\n"
            f"Mechanism: {self.mechanism or 'not established'}\n"
            f"Belief shift: {self.belief_shift or 'not specified'}\n"
            f"Evidence: {evidence}\n"
            f"Limits: {'; '.join(self.must_not_say) or 'none named'}\n"
            f"Objection: {self.objection or 'none assigned'}\n"
            f"CTA: {self.call_to_action or 'the single next step'}\n"
            f"Decision the CTA enables: {self.next_step_decision or 'not established'}\n"
            f"What the next step delivers: {self.next_step_value or 'not established'}\n"
            f"Evidence for that payoff: {', '.join(self.next_step_evidence_ids) or 'none assigned'}\n"
            f"What it does not validate: {self.next_step_limit or 'not established'}\n"
            f"Subject approach: {self.subject_strategy or 'concrete, no clickbait'}"
        )


class EmailSteering(BaseModel):
    """The slice of the user's own choices one email has to honour.

    Set in code by `app.marketing.steering.apply_steering`, never by a model.
    It lives on the brief so it is persisted with the run, read again by the
    post-generation editor, and rendered into every writer and critic call -
    which is what keeps a preference alive through every rewrite rather than
    in the one prompt that first heard it. Empty for a run nobody steered,
    and then it renders nothing at all.
    """

    directions: list[str] = Field(default_factory=list)
    include_evidence_ids: list[str] = Field(default_factory=list)
    exclude_evidence_ids: list[str] = Field(default_factory=list)
    use: list[str] = Field(default_factory=list)
    avoid: list[str] = Field(default_factory=list)
    context_only: list[str] = Field(default_factory=list)
    #: Normalized figures and quotations found only in excluded material -
    #: what `steering_gate` blocks.
    excluded_values: list[str] = Field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not (self.directions or self.use or self.avoid or self.context_only
                    or self.excluded_values or self.include_evidence_ids)

    def render(self) -> str:
        if self.is_empty:
            return ""
        lines = [("User steering for this email (the user's own preferences: honour them, "
                  "but evidence limits and automatic checks still win):")]
        lines += [f"- Use: {line}" for line in self.use]
        lines += [f"- Do not use, mention or argue from: {line}" for line in self.avoid]
        lines += [f"- Context only, not verified - never state it as fact: {line}"
                  for line in self.context_only]
        lines += [f"- Direction: {line}" for line in self.directions]
        return "\n".join(lines)


class EmailBrief(PropositionLinks):
    """One slot in the sequence, decided before any of it is written."""

    position: int = 1
    user_request: str = ""
    acquisition_argument: AcquisitionChoice | None = None
    purchase_condition_evidence_ids: list[str] = Field(default_factory=list)
    affiliate_purchase: bool = False
    own_offer_acquisition: bool = False
    declared_sender: str = ""
    merchant_offer_url: str = ""
    #: Pinned by normalization from the selected audience, never chosen by the
    #: planner or changed by switching to another proposition.
    target_audience: str = ""
    #: What this email is for. "Get them to connect a data source", not
    #: "introduce the product".
    job: str = ""
    #: The one thing it argues. Two briefs must never be able to swap these.
    single_idea: str = ""
    #: --- the argument, in four beats -------------------------------------
    #:
    #: `single_idea` is the claim this email makes. These four are the
    #: argument that makes the claim mean anything, and until they existed
    #: the brief had no place to put one. A writer given a claim, proof for
    #: the claim and an objection to answer writes an assertion with a
    #: citation attached: true, checkable, and no reason for a stranger to
    #: care. What was missing is the shape every piece of persuasion has -
    #: here is what you are living with, here is what you do about it now,
    #: here is why that keeps failing, here is what this does instead.
    #:
    #: Filled by the Strategist, the only role with both the audience model
    #: and the positioning map in front of it. Left empty they render as a
    #: refusal to invent one, which is the honest answer and the one that
    #: tells the writer to argue from what it does have.
    #:
    #: The problem as the reader would say it out loud, in their words. Not
    #: the problem the product solves - the one they would name unprompted if
    #: somebody asked what their week was like.
    felt_need: str = ""
    #: What they do about it today. A spreadsheet, an in-house script, an
    #: agency, a junior's Thursday, or nothing at all. Every reader is
    #: already solving this somehow, and copy that does not know how is
    #: arguing against an alternative it has never met.
    status_quo: str = ""
    #: Where that approach structurally falls short - the reason it fails
    #: that is about the approach and not about the people using it. This is
    #: the beat the system had no field for and could therefore never argue.
    #: It is what makes a claim land: "we are fast" is a boast, and "the
    #: reason every one of these is slow is that it re-reads the whole corpus
    #: per call" is an argument. Only the second earns the sentence after it.
    #:
    #: About the category's approach, never about a named competitor. Naming
    #: a rival moves the email onto their ground and hands the reader a
    #: second brand to think about; naming the mechanism they all share is
    #: the same insight with none of that cost.
    why_it_fails: str = ""
    #: What this product does instead, at the level of how rather than what.
    #: The reason it is not subject to the failure above - the design
    #: decision, the constraint, the thing it does differently. Not a
    #: benefit: "so you save time" is where a mechanism gets thrown away and
    #: replaced by the adjective it was supposed to have earned.
    mechanism: str = ""
    #: Other claims this slot could have owned, best first.
    #:
    #: Which argument a stranger responds to is not derivable from the brief -
    #: it is the one thing about a campaign that has to be found out - and
    #: until this existed the strategist picked one and the whole run defended
    #: it. The bake-off wrote several openings onto the same claim, so three
    #: drafts were three first sentences over one bet, and every rewrite was
    #: told to keep the idea. A run could therefore discover that the idea was
    #: wrong and had no way to act on it.
    #:
    #: These are what the bake-off actually varies, and what the loop pivots to
    #: when rewriting stops moving the copy.
    alternative_ideas: list[str] = Field(default_factory=list)
    #: Fully specified alternatives for the bake-off and the one allowed pivot.
    #: New briefs use this field. ``alternative_ideas`` remains readable for
    #: historical stored briefs and scripted fixtures, but can only change the
    #: claim because those records never carried the rest of the argument.
    alternative_arguments: list[ArgumentOption] = Field(default_factory=list)
    #: What the reader believes before this email and what they believe after
    #: it. The field that says where an email belongs in a sequence: `job` is
    #: the outcome and `single_idea` is the claim, but neither says what has
    #: to change in the reader's head - which is the whole difference between
    #: email 1 and email 3, and the thing a sequence can be checked against.
    belief_shift: str = ""
    #: Ledger ids this email spends. Evidence is finite: an id used here
    #: should not be the backbone of another email.
    evidence_ids: list[str] = Field(default_factory=list)
    #: What this email deliberately does not say, though it could. The one
    #: field here that subtracts: everything else a brief carries is a reason
    #: to put something on the page, and a system with only additive pressure
    #: turns every email into a product page by the third rewrite.
    must_not_say: list[str] = Field(default_factory=list)
    #: V2 product facts that remain in the complete ledger for gates/history
    #: but must not enter writer or critic prompt material.
    forbidden_evidence_ids: list[str] = Field(default_factory=list)
    #: Capability ids the current product profile does not license. Unlike a
    #: prose warning, these feed a deterministic scope gate on every draft.
    forbidden_capability_ids: list[str] = Field(default_factory=list)
    #: The reason this reader would not act, which this email answers by name.
    objection: str = ""
    #: How it should feel - "matter-of-fact", "slightly impatient", "warm".
    tone: str = ""
    #: The single thing it asks for, taken from the offer sheet.
    call_to_action: str = ""
    #: The explicit bridge from that action to the reader's decision. A CTA
    #: can exist on the offer sheet and still be useless for this proposition.
    next_step_decision: str = ""
    next_step_value: str = ""
    next_step_evidence_ids: list[str] = Field(default_factory=list)
    next_step_limit: str = ""
    subject_strategy: str = ""
    #: Angles, proofs and opening moves already spent by earlier emails.
    must_not_reuse: list[str] = Field(default_factory=list)
    #: What the user asked of this email before the run. See EmailSteering.
    steering: EmailSteering = Field(default_factory=EmailSteering)

    def primary_argument(self) -> ArgumentOption:
        return ArgumentOption(
            **self.model_dump(include=set(PropositionLinks.model_fields)),
            single_idea=self.single_idea,
            felt_need=self.felt_need,
            status_quo=self.status_quo,
            why_it_fails=self.why_it_fails,
            mechanism=self.mechanism,
            belief_shift=self.belief_shift,
            evidence_ids=list(self.evidence_ids),
            must_not_say=list(self.must_not_say),
            objection=self.objection,
            call_to_action=self.call_to_action,
            next_step_decision=self.next_step_decision,
            next_step_value=self.next_step_value,
            next_step_evidence_ids=list(self.next_step_evidence_ids),
            next_step_limit=self.next_step_limit,
            subject_strategy=self.subject_strategy,
        )

    def with_argument(self, argument: ArgumentOption) -> "EmailBrief":
        """Return this slot with one whole argument applied atomically.

        A fact the user asked for moves with the slot, not with the argument:
        pivoting to another idea is the loop's decision, and it does not get
        to drop the user's.
        """
        evidence_ids = list(dict.fromkeys([
            *argument.evidence_ids, *self.steering.include_evidence_ids,
        ]))
        return self.model_copy(
            update={
                **argument.model_dump(include=set(PropositionLinks.model_fields)),
                "value_case": argument.value_case.model_copy(deep=True),
                "reply_rationale": argument.reply_rationale.model_copy(deep=True) if argument.reply_rationale else None,
                "claim_conditions": list(dict.fromkeys([
                    *self.claim_conditions, *argument.claim_conditions,
                ])),
                "single_idea": argument.single_idea,
                "felt_need": argument.felt_need,
                "status_quo": argument.status_quo,
                "why_it_fails": argument.why_it_fails,
                "mechanism": argument.mechanism,
                "belief_shift": argument.belief_shift,
                "evidence_ids": evidence_ids,
                # Safety and scope constraints from the slot remain binding;
                # the alternative may narrow them further.
                "must_not_say": list(dict.fromkeys([
                    *self.must_not_say,
                    *argument.must_not_say,
                ])),
                "objection": argument.objection,
                "call_to_action": argument.call_to_action,
                "next_step_decision": argument.next_step_decision,
                "next_step_value": argument.next_step_value,
                "next_step_evidence_ids": list(argument.next_step_evidence_ids),
                "next_step_limit": argument.next_step_limit,
                "subject_strategy": argument.subject_strategy,
                # Keep the durable ledger intact while removing the previous
                # proposition's proof from this candidate's prompt slice.
                "forbidden_evidence_ids": list(
                    dict.fromkeys(
                        [
                            *self.forbidden_evidence_ids,
                            *(
                                evidence_id
                                for evidence_id in self.evidence_ids
                                if evidence_id not in evidence_ids
                            ),
                        ]
                    )
                ),
            }
        )

    def argument_for(self, idea: str) -> ArgumentOption | None:
        key = " ".join(idea.casefold().split())
        if not key or key == " ".join(self.single_idea.casefold().split()):
            return self.primary_argument()
        return next(
            (
                item
                for item in self.alternative_arguments
                if " ".join(item.single_idea.casefold().split()) == key
            ),
            None,
        )

    def render_argument(self) -> str:
        """The proposed argument, kept separate from audience evidence.

        These are the strategist's interpretations, including when they
        describe a status quo. Labels must not promote that interpretation
        into a fact about the recipient or require a fixed paragraph order.
        """
        beats = [
            ("Need to address (check audience support)", self.felt_need),
            ("Proposed status quo (not evidence of their history)", self.status_quo),
            ("Proposed limitation (must apply to that same approach)", self.why_it_fails),
            ("What this does instead, and how", self.mechanism),
        ]
        written = [(label, value.strip()) for label, value in beats if value.strip()]
        if not written:
            return (
                "    Not established - nothing was handed down about what this reader does "
                "today or why it falls short. Do not invent a status quo to knock down: "
                "argue from the evidence and the specifics you were given."
            )
        return "\n".join(
            f"    {index}. {label}: {value}"
            for index, (label, value) in enumerate(written, start=1)
        )

    def render(self, *, for_writer: bool = False) -> str:
        # Deliberately without either alternative field. A writer shown the
        # arguments this email could have used gestures at all of them; the
        # alternatives belong to the loop, and each draft receives one only.
        #
        # `for_writer` drops what the next step does not validate. The critic
        # needs that line to catch a promise past it; a writer handed it
        # publishes it. "14 pouces ne précise pas les dimensions internes" went
        # from this field into Cabaia's email almost word for word, which is a
        # reservation the reader never asked for. `must_not_say` stays, and it
        # is what keeps the claim out.
        return (
            (
                f"Selected audience constraint (campaign target, not observed biography): {self.target_audience}\n"
                "Its stated job or format constrains the proposed idea. Discovery suggestions "
                "are not additional requirements. Product evidence limits still apply. Correct "
                "a plan that changes this target; do not promise the target outcome.\n"
                if self.target_audience else ""
            )
            + self.value_case.render(set(self.evidence_ids) - set(self.forbidden_evidence_ids))
            + self.render_conditions()
            + self.render_reply_rationale(self.call_to_action)
            + f"Proposition references: problems={', '.join(self.problem_ids) or 'none required'}; offer={self.offer_id or 'unspecified'}; action={self.action_id or 'unspecified'}\n"
            f"Why this proposition: {self.selection_reason or 'not supplied'}\n"
            f"Destination: {self.next_step_url or 'not fixed'}\n"
            + (f"Unresolved argument: {self.argument_issue}\n" if self.argument_issue else "") +
            f"Position: {self.position}\n"
            f"Its job: {self.job}\n"
            f"The one idea it owns: {self.single_idea}\n"
            + ("This acquisition argument was explicitly selected before writing. Keep it as the central reason to act. "
               "If its outcome depends on complementary operations, show how those operations work together for the buyer "
               "and preserve their source conditions. Include only operations needed for that outcome.\n"
               if self.acquisition_argument else "") +
            f"Argument material (use the order that serves its job):\n{self.render_argument()}\n"
            f"What has to change in their head: {self.belief_shift or 'not specified'}\n"
            f"Evidence it spends: {', '.join(self.evidence_ids) or 'none assigned'}\n"
            f"What it leaves out on purpose: {'; '.join(self.must_not_say) or 'nothing named'}\n"
            f"The objection it answers: {self.objection or 'none assigned'}\n"
            f"Register: {self.tone or 'plain and direct'}\n"
            f"What it asks for: {self.call_to_action or 'the single next step'}\n"
            f"Decision that step enables: {self.next_step_decision or 'not established'}\n"
            f"What the step actually delivers: {self.next_step_value or 'not established'}\n"
            f"Evidence for that payoff: {', '.join(self.next_step_evidence_ids) or 'none assigned'}\n"
            + ("" if for_writer else
               f"What the step does not validate: {self.next_step_limit or 'not established'}\n")
            + f"Subject approach: {self.subject_strategy or 'concrete, no clickbait'}\n"
            f"Do not reuse: {'; '.join(self.must_not_reuse) or 'nothing spent yet'}"
            + (f"\n{steering}" if (steering := self.steering.render()) else "")
        )

    def summary(self) -> str:
        return f"#{self.position} {self.single_idea or self.job}"


class AcquisitionOpportunity(BaseModel):
    """A possible buying argument, with references to the facts it depends on."""

    buyer_situation: str
    reader_benefit: str
    evidence_ids: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class CampaignBrief(BaseModel):
    """What this campaign says, to whom, in what order."""

    #: How the request was read, stated out loud. An onboarding request is not
    #: a sales request, and getting that wrong silently is how a run produces
    #: five well-written emails aimed at the wrong person.
    interpretation: str = ""
    pipeline_version: int = 2
    strategy_mode: Literal["planned", "direct"] = "planned"
    focused_activation: bool = False
    intent: CampaignIntent | None = None
    #: Audience context reconstructed from the selected segment and user input.
    #: The strategist's expanded persona is not evidence about the recipient.
    reader: str = ""
    #: The name of the audience segment `reader` was drawn from, exactly as
    #: the audience model spells it. This is what decides who reads the drafts
    #: cold: a campaign aimed at a founder with no engineer, graded by a
    #: mid-market product manager, fails on a premise the reader does not
    #: have, and every rewrite after that answers the wrong person's doubts.
    reader_segment: str = ""
    #: Set in code from the user's custom audience, never from model biography.
    reader_profile_override: str = ""
    #: Current dossier-qualified scope, distinct from the user's audience choice.
    reader_scope: str = ""
    #: Set from the user request in code; evidence sources cannot replace it.
    fixed_cta_url: str = ""
    #: The one promise the whole campaign makes.
    promise: str = ""
    #: What this company sells, in one plain sentence a stranger could repeat
    #: back. The sentence every email in the sequence has to leave the reader
    #: holding, however it gets there.
    #:
    #: Campaign-level rather than per-email because it is the same sentence
    #: every time and it is not the argument - each email argues its own idea
    #: and all of them are selling the same thing. Written by the Strategist
    #: rather than lifted from the business profile because the profile says
    #: what the company does and this says what it is *to this reader*: the
    #: same product is "a way to stop losing Friday afternoons" to one
    #: segment and "an audit trail your compliance team will accept" to
    #: another, and a writer handed the wrong one writes past its reader.
    #:
    #: This exists because of a specific, repeatable failure. Every rule the
    #: writer follows pushes the product off the page - open on the reader,
    #: argue one idea, prefer specifics to adjectives, stay under two hundred
    #: words - and followed well they produce an email that describes a
    #: Tuesday with real precision and never says what is being sold. The
    #: cold reader would report it and nothing consumed the report. Now the
    #: sentence is decided once, in the brief, where it can be checked.
    orientation: str = ""
    #: How the sequence escalates from first to last.
    arc: str = ""
    sequence_rationale: str = ""
    acquisition_opportunities: list[AcquisitionOpportunity] = Field(default_factory=list)
    emails: list[EmailBrief] = Field(default_factory=list)
    #: Anything about voice this campaign needs beyond the brand's default.
    voice_notes: str = ""
    contract: DeliverableContract = Field(default_factory=DeliverableContract)

    def render(self) -> str:
        emails = "\n\n".join(
            f"### Email {brief.position}\n{brief.render()}" for brief in self.emails
        )
        return (
            (self.intent.render() + "\n" if self.intent else "") +
            f"How the request was read: {self.interpretation}\n"
            f"Writing to: {self.reader}\n"
            + (f"Qualified scope: {self.reader_scope}\n" if self.reader_scope else "")
            +
            f"What we are selling them, in one sentence: {self.orientation}\n"
            f"The promise: {self.promise}\n"
            f"The arc: {self.arc}\n"
            f"Why this order: {self.sequence_rationale}\n\n"
            f"{emails}"
        )

    def render_arc(self) -> str:
        """The shape of the sequence without the detail - what a single email's
        writer needs to know about the ones it is not writing."""
        return "\n".join(
            f"- Email {brief.position}: {brief.job} - {brief.single_idea}"
            for brief in self.emails
        ) or "- single email, no sequence"

    def brief_for(self, position: int) -> EmailBrief | None:
        return next((brief for brief in self.emails if brief.position == position), None)
