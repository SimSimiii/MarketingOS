import asyncio
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any, Literal

from pydantic import BaseModel

from app.ai.base import (
    AIMessage,
    AIProvider,
    AIRequest,
    AIResponse,
    ProviderCallError,
    ResearchTool,
)
from app.ai.model_router import ModelRouter, ModelTier
from app.ai.models import usage_cost_usd
from app.runtime.events import (
    EventBus,
    ModelCallFinished,
    ModelCallRetried,
    ModelCallStarted,
)
from app.runtime.exceptions import (
    CapabilityUnavailableError,
    OutputValidationError,
    ProviderError,
)
from app.runtime.json_parsing import JsonOutputError, parse_model_json
from app.runtime.prompt_engine import PromptEngine

logger = logging.getLogger("marketingos.runtime")

#: A structured answer that came back malformed gets its own errors handed
#: back once. Past that the call fails: a model that has stopped following a
#: schema does not usually start again on the third ask, and the phase above
#: has cheaper recovery than a loop here.
_STRUCTURED_ATTEMPTS = 2

#: How many times one call may be *sent*, when the failure is transport rather
#: than content: the CLI refusing to spawn, a dropped socket, a subprocess
#: that died before it answered.
#:
#: Distinct from `_STRUCTURED_ATTEMPTS`, which re-asks a model that answered
#: badly. This re-asks a model that never answered at all, and it is the
#: cheaper of the two by a wide margin - a call that failed in transport
#: consumed no tokens, so a retry costs latency and nothing else.
#:
#: It is also the difference between a blip and a lost campaign. A balanced
#: run makes tens of calls, each one a subprocess spawn; at any per-call
#: failure rate p, the chance a whole run survives is (1-p)^n, and without a
#: retry there is nothing between one unlucky spawn and thirteen minutes of
#: billed work thrown away.
_PROVIDER_ATTEMPTS = 3

#: Seconds to wait before the *second* resend, and each one after it. The
#: first resend is immediate on purpose: the failures this exists for - a
#: subprocess that lost a spawn race, a pipe the peer closed - are already
#: over by the time they are reported, and a second spent waiting for them to
#: clear is a second spent against a deadline the pipeline is holding.
#:
#: A provider that is genuinely down fails the immediate retry too, and only
#: then is anything waited on.
_RETRY_BACKOFF_SECONDS = 1.0


def _schema_text(schema: type[BaseModel]) -> str:
    """The schema as the model is shown it: compact, and without the `title`
    keys Pydantic generates.

    Pretty-printing a JSON schema spends about a third of its characters on
    indentation, and every `title` is a restatement of the field name beside
    it ("Single Idea" above `single_idea`) that tells a model nothing its own
    key did not. The field names and descriptions - which do carry meaning -
    are untouched. Across a run this is a few thousand tokens for no change in
    what was communicated.
    """
    return json.dumps(_without_titles(schema.model_json_schema()), separators=(",", ":"))


def _without_titles(node: Any) -> Any:
    if isinstance(node, dict):
        return {
            key: _without_titles(value) for key, value in node.items() if key != "title"
        }
    if isinstance(node, list):
        return [_without_titles(item) for item in node]
    return node


@dataclass(frozen=True)
class RoleCall:
    """One model round-trip, as the run's ledger records it."""

    role: str
    model: str
    tier: ModelTier
    input_tokens: int
    output_tokens: int
    duration_ms: float
    #: Input priced as a cache write and as a cache read. Separate fields
    #: rather than folded into `input_tokens` because they are the difference
    #: between an honest and a fictional budget - see AIUsage.
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    #: What this call cost, provider-reported where possible.
    cost_usd: float = 0.0
    web_search_calls: int = 0

    @property
    def billable_input_tokens(self) -> int:
        return (
            self.input_tokens + self.cache_creation_input_tokens + self.cache_read_input_tokens
        )


@dataclass
class Usage:
    """Running spend for one campaign run, across every role."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    cost_usd: float = 0.0
    calls: list[RoleCall] = field(default_factory=list)

    @property
    def billable_input_tokens(self) -> int:
        return (
            self.input_tokens + self.cache_creation_input_tokens + self.cache_read_input_tokens
        )

    @property
    def total_tokens(self) -> int:
        """Every token this run consumed, cached input included.

        Cached input is the majority of what a campaign spends and it used to
        be invisible here, so `ExecutionPolicy.max_total_tokens` was comparing
        a real budget against a number several times too small and never
        fired. A budget that cannot be exceeded is not a budget.
        """
        return self.billable_input_tokens + self.output_tokens

    def record(self, call: RoleCall) -> None:
        self.calls.append(call)
        self.input_tokens += call.input_tokens
        self.output_tokens += call.output_tokens
        self.cache_creation_input_tokens += call.cache_creation_input_tokens
        self.cache_read_input_tokens += call.cache_read_input_tokens
        self.cost_usd += call.cost_usd

    def since(self, marker: int) -> "Usage":
        """Spend recorded after `marker` calls - how a phase reports what it
        cost without every role having to count for itself."""
        recent = self.calls[marker:]
        return Usage(
            input_tokens=sum(call.input_tokens for call in recent),
            output_tokens=sum(call.output_tokens for call in recent),
            cache_creation_input_tokens=sum(
                call.cache_creation_input_tokens for call in recent
            ),
            cache_read_input_tokens=sum(call.cache_read_input_tokens for call in recent),
            cost_usd=sum(call.cost_usd for call in recent),
            calls=list(recent),
        )


class ModelSession:
    """The single way anything in MarketingOS talks to a model.

    This is what is left of the old generic agent runtime, and the deletions
    are the point. There is no BaseAgent, no injected AgentContext and no
    shared memory blackboard, because the reasoning roles are concrete classes
    that are handed exactly what they need by the pipeline - a role that can
    receive arbitrary context through a bag is a role whose inputs nobody can
    reason about.

    What the runtime did earn stays here: prompts are rendered from disk and
    never hardcoded, vendor exceptions become typed ProviderErrors so one blip
    fails a call rather than a campaign, tokens are counted without any role
    doing bookkeeping, and every call announces itself on the event bus - which
    is what fills the minutes a campaign spends inside a single generate().
    """

    def __init__(
        self,
        provider: AIProvider,
        prompt_engine: PromptEngine,
        events: EventBus,
        model_router: ModelRouter,
        execution_id: str,
        on_call: Callable[[RoleCall], None] | None = None,
        effort: Literal["low", "medium", "high"] | None = None,
        replay: dict[str, list[str]] | None = None,
    ) -> None:
        self._provider = provider
        self._prompts = prompt_engine
        self._events = events
        self._router = model_router
        self._execution_id = execution_id
        self._on_call = on_call
        self._effort = effort
        # A resumed run can replay closed requests with the exact same inputs.
        # No model-call event or usage is recorded unless a request is sent.
        self._replay = {key: list(values) for key, values in (replay or {}).items()}
        self.completed_responses: dict[str, list[str]] | None = {} if replay is not None else None
        self.quota_message: str | None = None
        self.quota_role: str | None = None
        self.interrupted_role: str | None = None
        from app.core.config import get_settings

        self._credit_meter = None
        if get_settings().credit_billing_enabled:
            from app.services.credit_meter import CreditMeter

            self._credit_meter = CreditMeter(execution_id)
        self.usage = Usage()

    def render(self, template: str, variables: dict[str, Any]) -> str:
        """Render a prompt template without calling anything - for the one
        caller that builds a system prompt itself (the blind reader, whose
        whole prompt is the email it must react to)."""
        return self._prompts.render(template, variables)

    def template_fingerprint(self, template: str) -> str:
        """Let source caches invalidate when the extraction instructions change."""
        return self._prompts.fingerprint(template)

    async def text(
        self,
        *,
        role: str,
        tier: ModelTier,
        task: str,
        template: str | None = None,
        variables: dict[str, Any] | None = None,
        system_prompt: str | None = None,
        tools: list[ResearchTool] | None = None,
    ) -> str:
        """One turn: a system prompt (rendered from `template`, or passed in
        already rendered) plus the task message, answered as free text."""
        system = (
            system_prompt
            if system_prompt is not None
            else self._prompts.render(template or role, variables or {})
        )
        model = self._router.resolve(role, tier)
        return await self._generate(
            role, tier, model, system, task, template or "", tools=tools or []
        )

    async def structured[T: BaseModel](
        self,
        *,
        role: str,
        tier: ModelTier,
        task: str,
        schema: type[T],
        validate_output: Callable[[T], None] | None = None,
        template: str | None = None,
        variables: dict[str, Any] | None = None,
        system_prompt: str | None = None,
        tools: list[ResearchTool] | None = None,
        max_turns: int | None = None,
        repair_output: bool = True,
    ) -> T:
        """One turn answered as a single JSON object matching `schema`.

        The schema is appended to the task rather than described in the prompt
        template, so a role's output model can change without anyone editing
        markdown - and a malformed answer is handed its own validation errors
        for one correction turn.
        """
        system = (
            system_prompt
            if system_prompt is not None
            else self._prompts.render(template or role, variables or {})
        )
        model = self._router.resolve(role, tier)
        message = (
            f"{task}\n\nRespond with ONLY a single JSON object matching this schema "
            f"(no prose, no code fences):\n{_schema_text(schema)}"
        )

        attempts = _STRUCTURED_ATTEMPTS if repair_output else 1
        last_error: JsonOutputError | None = None
        for _ in range(attempts):
            response = await self._generate(
                role, tier, model, system, message, template or "", tools=tools or [], max_turns=max_turns,
            )
            try:
                parsed = parse_model_json(response, schema)
                if validate_output is not None:
                    validate_output(parsed)
                return parsed
            except (JsonOutputError, ValueError) as exc:
                if not isinstance(exc, JsonOutputError):
                    exc = JsonOutputError(str(exc), raw_text=response)
                last_error = exc
                message = (
                    f"Your previous response was not valid {schema.__name__} JSON ({exc}).\n\n"
                    f"--- what you sent ---\n{response}\n--- end ---\n\n"
                    "Respond again with ONLY the JSON object, nothing before or after it."
                )
                if not response.strip():
                    message += f"\n\nOriginal task and schema:\n{task}\n{_schema_text(schema)}"

        raise OutputValidationError(
            f"Role '{role}' did not return valid {schema.__name__} JSON after "
            f"{attempts} attempt(s): {last_error}",
            role=role,
            raw_response=last_error.raw_text if last_error else None,
        )

    # ------------------------------------------------------------- internals

    async def structured_image(self, *, role, image, mime_type, schema, instruction):
        from app.ai.base import ImageInput

        tier = ModelTier.BALANCED
        response = await self._generate(
            role, tier, self._router.resolve(role, tier), instruction,
            f"Read this image. Return only JSON matching: {_schema_text(schema)}",
            "image_extraction", image=ImageInput(data=image, mime_type=mime_type),
        )
        return parse_model_json(response, schema)

    async def _send(self, request: AIRequest, role: str, model: str) -> AIResponse:
        """Hand one request to the provider, resending it if it never landed.

        The retry is here rather than in the provider because this is the only
        place that knows the call is a role turn in a run somebody is paying
        for. Everything above it - the craft loop, the pipeline - is written to
        survive a *result* it does not like; none of it is written to survive
        the transport, and before this a single failed spawn escaped as a
        `ProviderError` through a pipeline that catches `CampaignError`, taking
        every finished email in the run with it.

        Only the transport is retried. A model that answered something
        unusable is `structured`'s problem and has its own, differently-shaped
        correction turn; resending that same prompt here would buy a second
        copy of the same bad answer at full price.
        """
        last: Exception | None = None
        attempts = 0
        # An ambiguous transport failure may still have consumed paid tokens.
        # Never resend it automatically from a prepaid customer balance.
        from app.core.config import get_settings

        max_attempts = 1 if self._credit_meter or get_settings().ai_billing == "api" else _PROVIDER_ATTEMPTS
        for attempt in range(1, max_attempts + 1):
            attempts = attempt
            from app.runtime.work_limits import WorkLimitError, current_work

            permit = current_work.get()
            if permit is not None:
                try:
                    permit.attempt()
                except WorkLimitError as exc:
                    raise ProviderError(
                        str(exc), provider=type(self._provider).__name__, role=role,
                        cause=type(exc).__name__, attempts=0, request_sent=False,
                    ) from exc
            try:
                response = await self._provider.generate(request)
                if permit is not None:
                    permit.record_usage(response.usage.total_tokens)
                return response
            except Exception as exc:  # noqa: BLE001 - re-raised as ProviderError below
                last = exc
                if attempt == max_attempts or (
                    isinstance(exc, ProviderCallError) and not exc.retryable
                ) or isinstance(exc, WorkLimitError):
                    break
                detail = str(exc) or type(exc).__name__
                logger.info(
                    "model_session: %s call %d/%d failed in transport (%s) - resending",
                    role,
                    attempt,
                    max_attempts,
                    detail,
                )
                self._events.publish(
                    ModelCallRetried(
                        agent_id=role,
                        execution_id=self._execution_id,
                        model=model,
                        attempt=attempt,
                        error=detail,
                    )
                )
                if attempt > 1:
                    await asyncio.sleep(_RETRY_BACKOFF_SECONDS * (attempt - 1))

        # Vendor exceptions often stringify to nothing, so keep the type
        # name: "" is not a debuggable failure message.
        detail = str(last) or type(last).__name__
        raise ProviderError(
            f"{type(self._provider).__name__} call failed after {attempts} "
            f"attempt(s): {detail}",
            provider=type(self._provider).__name__,
            role=role,
            cause=type(last).__name__,
            attempts=attempts,
            user_message=last.user_message if isinstance(last, ProviderCallError) else "",
        ) from last

    async def _generate(
        self,
        role: str,
        tier: ModelTier,
        model: str,
        system: str,
        task: str,
        template: str = "",
        tools: list[ResearchTool] | None = None,
        image=None,
        max_turns: int | None = None,
    ) -> str:
        wanted = list(dict.fromkeys(tools or []))
        if wanted:
            # Checked here, once, rather than trusted to the provider. See
            # `CapabilityUnavailableError`: the cost of finding out late is
            # not a failed call, it is a successful-looking one.
            # Asked about *this* model, not about the provider in general:
            # once roles can be pinned to different vendors, "can we search the
            # web" has a different answer per call.
            offered = self._provider.available_tools(model)
            if missing := [tool for tool in wanted if tool not in offered]:
                raise CapabilityUnavailableError(
                    f"Role '{role}' asked for {', '.join(missing)}, which '{model}' "
                    "cannot offer. This role reads the open web and has nothing to "
                    "report without it - put it on a Claude model.",
                    role=role,
                    provider=type(self._provider).__name__,
                    missing=[str(tool) for tool in missing],
                )
        from app.core.config import get_settings

        # Sonnet 5 includes adaptive thinking in the API's output limit.
        # Keep a bounded allowance for both reasoning and the requested answer.
        max_tokens = 4096
        if get_settings().ai_billing == "api" and model in {"sonnet", "claude-sonnet-5"}:
            max_tokens = 12_288 if wanted else 8192
        request = AIRequest(
            system_prompt=system,
            messages=[AIMessage(role="user", content=task)],
            model=model,
            role=role,
            template=template,
            tools=wanted,
            image=image,
            max_turns=max_turns,
            effort=self._effort,
            max_tokens=max_tokens,
        )
        replay_key = None
        if self.completed_responses is not None and not wanted and image is None:
            replay_key = sha256(request.model_dump_json().encode()).hexdigest()
            if saved := self._replay.get(replay_key):
                content = saved.pop(0)
                self.completed_responses.setdefault(replay_key, []).append(content)
                return content
        hold = None
        if self._credit_meter is not None:
            try:
                hold = self._credit_meter.reserve(request)
            except (ValueError, RuntimeError) as exc:
                raise ProviderError(str(exc), role=role, provider="credits") from exc
        try:
            self._events.publish(
                ModelCallStarted(
                    agent_id=role,
                    execution_id=self._execution_id,
                    model=model,
                    prompt_chars=len(system) + len(task),
                )
            )
        except Exception as exc:
            if hold is None:
                raise
            self._credit_meter.release_unsent(hold)
            raise ProviderError(
                "Could not record the model call before sending it. No request was sent.",
                role=role, provider="credits", cause=type(exc).__name__,
                attempts=0, request_sent=False,
            ) from exc
        started = time.perf_counter()
        try:
            response = await self._send(request, role, model)
        except ProviderError as exc:
            self.interrupted_role = role
            if isinstance(exc.__cause__, ProviderCallError) and exc.__cause__.quota_exhausted:
                self.quota_message = exc.__cause__.user_message or "Try again after the model quota resets."
                self.quota_role = role
            if hold is not None and exc.details.get("request_sent") is False:
                self._credit_meter.release_unsent(hold)
            raise
        duration_ms = (time.perf_counter() - started) * 1000
        if replay_key is not None and self.completed_responses is not None:
            self.completed_responses.setdefault(replay_key, []).append(response.content)
        resolved_model = response.model or model
        try:
            cost_usd = (
                self._credit_meter.measured_cost(resolved_model, response.usage)
                if self._credit_meter is not None
                else usage_cost_usd(resolved_model, response.usage)
            )
        except ValueError as exc:
            raise ProviderError(str(exc), role=role, provider="credits") from exc
        call = RoleCall(
            role=role,
            model=resolved_model,
            tier=tier,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            duration_ms=duration_ms,
            cache_creation_input_tokens=response.usage.cache_creation_input_tokens,
            cache_read_input_tokens=response.usage.cache_read_input_tokens,
            cost_usd=cost_usd,
            web_search_calls=response.usage.web_search_calls,
        )
        self.usage.record(call)
        if hold is not None:
            self._credit_meter.settle(hold, call.cost_usd)
        if self._on_call is not None:
            self._on_call(call)
        self._events.publish(
            ModelCallFinished(
                agent_id=role,
                execution_id=self._execution_id,
                model=call.model,
                input_tokens=call.input_tokens,
                output_tokens=call.output_tokens,
                duration_ms=duration_ms,
                response_chars=len(response.content),
                cache_creation_input_tokens=call.cache_creation_input_tokens,
                cache_read_input_tokens=call.cache_read_input_tokens,
                cost_usd=call.cost_usd,
                web_search_calls=call.web_search_calls,
            )
        )
        return response.content
