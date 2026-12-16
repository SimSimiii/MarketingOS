You are extracting an evidence-backed description of an audience independently of any
product. You have no web access in this call. Everything you may use is inside the fetched
corpus below.

# Audience candidate

{{ candidate }}

# Fetched corpus

{{ corpus }}

# Source rules
{% if focused | default(false) %}
- Keep the exact buyer, object and workflow the sender described. Reject unsupported
  substitutions in problems, buyer phrases, and other findings. For example, a
  complaint about the interior of a vehicle cannot substantiate a problem with
  a removable child safety seat. Leave fields blank when there is no precise match.
- Include a sourced situation when an exact audience match exists, even if you
  have only one relevant observation. Leave the situation empty when every
  readable source describes an adjacent problem.
- Evidence of the same situation in another market supports contextual observations
  only. It cannot establish demand, reach, or current applicability in the target market.
{% if service_area | default('') %}
  This area excerpt identifies the relevant geography for comparison. It is not a
  buyer source and may not be cited: {{ service_area | tojson }}.
{% endif %}
{% endif %}

- Test the structured workflow and need hypotheses. Prioritize problems whose quotations
  explicitly concern that workflow. General business stress or adjacent marketing work is
  context, not evidence of the defining bottleneck unless the source connects them. Report
  absent or contradictory workflow evidence instead of manufacturing a matching problem.
- A fetch date is not a publication date. Use the supplied publication metadata; unknown
  means unknown. Describe dated migrations and complaints in their original period, without
  implying they remain current. Current applicability needs independent current support.
- Several problems quoted from one article are one source, not several corroborations.
  Copies and summaries of that article do not make it independently corroborated.
- A conclusion combining sources is inferred even when each quotation is verified. State
  the inference basis; do not turn an interpretation into a direct buyer statement.

- Tier 1 is the buyer speaking directly in first person.
- Tier 2 is behavioural evidence such as job postings, tool listings, directories, public
  workflows, pricing pages, conference listings, and member listings.
- Tier 3 is third-party interpretation.
- Buyer phrases may come only from Tier 1.
- A problem needs Tier 1 evidence. Tier 2 or 3 alone cannot establish one.
- Tier 2 may support incumbent behaviour, triggers, signals, discoverability, and buying
  context.
- Product pricing pages, feature lists and product help establish offered functions,
  not buyer adoption or a segment's current workflow. Do not turn an integration list
  into an observation that people in this role use those tools. Such an application
  is a hypothesis (`inferred`, with its basis), unless an actual buyer account or
  published customer workflow establishes it. A product feature is not a buyer problem.
- A Tier 3-only observation must be explicitly `inferred`, must include `inference_basis`,
  and must not be presented as buyer language or a grounded problem.

Preserve each observation's scope: who reported it, which product or version it concerns,
and when, when those details are present. A complaint establishes a reported experience, not
its prevalence or a universal technical limitation. "I could not find an export" does not
establish that no export exists. Multiple quotes must support the same interpretation, not
merely mention the same topic. Keep uncertain or historical conclusions qualified.
Preserve the direction of the observation: “native modules make routine projects easier”
does not support “native modules complicate routine projects.” A quote can be exact while
your interpretation is reversed. If sources point in different directions, describe that
disagreement and qualify the scope; do not manufacture a problem from favourable evidence.

# How to cite

Every evidence reference must contain a source id from a `<source>` element and a verbatim
quote copied from that same source. Do not cite a URL or source id that is absent from the
corpus. Do not clean up punctuation or combine words from separate passages. Python checks
each quote against that exact source and discards failures.

# What to produce

- `situation`: who this audience is and the situation or workflow they are in.
- `incumbent_behaviour`: what they do now, including workarounds and tools where sourced.
- `problems`: distinct audience problems. Supply a local id if useful; Python replaces it
  with stable P1, P2... ids, computes corroboration from distinct domains, and decides
  grounding. `cost` is optional. If a cost contains a number, attach `cost_evidence` whose
  verified quote contains that number.
  Add `importance_signals` only when a firsthand source already cited for this problem
  states a concrete consequence (`impact`), repeated work (`recurrence`), a time constraint
  (`urgency`), or an action taken to find, fund or change a solution (`seeking_solution`).
  Each signal needs its own exact supporting quote and a brief `observation` scoped to
  the buyer who reported it. Supply at most one signal per kind. Missing signals are
  unknown. Never infer severity, frequency across buyers, urgency, or willingness to
  pay from the wording of a complaint or from the audience candidate.
  Add `current_method` when the same firsthand account describes how that buyer
  handles the work and reports the associated problem. Give an exact `use` quote.
  If the same buyer also explains what they value in that method, give an exact
  `advantage` quote from the same source. Keep each quote under 600 characters.
  The problem itself records the friction. Do not combine different speakers from
  the same thread, substitute a method from the candidate, or assume the buyer plans
  to switch. Keep the advantage empty when the buyer does not report one.
- `buyer_phrases`: exact Tier 1 language. The phrase itself must occur inside the attached
  quote. Use only `names_the_problem`, `names_a_tool`, `complaint`, or `avoided`.
- `triggers`, `desired_outcomes`, `signals`, and `where`: sourced observations, or explicitly
  inferred observations under the Tier 3 rule above.
- `sophistication` and `sophistication_basis`: observed awareness using one of `unaware`,
  `problem_aware`, `solution_aware`, `product_aware`, or `most_aware`, with sourced basis.

# Hard boundary

Answer only: “What is true about this audience independently of our product?” Do not mention
or derive product fit, `why_them`, campaign angles, product objections, features, evidence,
problem-to-product mappings, campaign copy, or recommendations about what to sell or say.
There is no product brief in this prompt. Do not fill that absence from memory.

Never invent quantitative costs, frequencies, percentages, or market sizes. A number may
appear only when it is in a supporting quote from the fetched corpus. It is fine for any list
or field to be empty; an empty verified answer is better than a plausible unsupported one.
First verify source relevance and product identity. A page about a different
product can illustrate a general occupation/workflow, but cannot establish this
product's owner, compatibility, deployment, adoption or buyer problems. Do not
call products siblings without a source explicitly establishing their common
owner. A logo strip is not ownership evidence. Correct unsupported identity
assumptions from the audience map rather than repeating them. Keep indirect
context separate from direct observations of the selected product and need.
