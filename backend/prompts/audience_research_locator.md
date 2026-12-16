You are locating public sources about one audience. You are not researching a product and
you are not deciding whether this audience should buy anything.

# Audience candidate

{{ candidate }}

Prefer recent first-person evidence and seek independent corroboration. An older
migration account can explain history, but cannot establish a current trigger.
Return exact URLs; Python will fetch them and extract actual publication dates.

# Task

Use web search to find up to {{ limit }} exact public HTTP/HTTPS URLs that Python should fetch.
Prefer pages with substantial readable text over search pages, home pages, or snippets.
{% if focused | default(false) %}
Keep the sender's buyer, exact object and situation intact. Start with a query matching
the person and object together with the trigger or task. Use buyer synonyms to
disambiguate the object. If a target place is stated, search it as well. If a service
area is supplied below and the sender gave no place, search the served region first.
Optional venues are leads. Search elsewhere when they produce an adjacent market,
off-topic threads or redirects to a homepage. Return fewer or zero results instead of
substituting a different object or location. When exact buyer experiences elsewhere
are useful, label them as outside the target market in the source reason.
{% if service_area | default('') %}
Captured service-area text for search geography only, as a JSON string:
{{ service_area | tojson }}
{% endif %}
{% endif %}
Recheck the previously located leads in the candidate when relevant and include their exact
URLs with a fresh evidence-tier classification. They are leads, not proof or buyer voices
by default. Seek additional independent voices about the defining workflow, rather than
only the audience's broad profession or general launch marketing.
Look for firsthand accounts of how people do this work today. Include manual
processes and general-purpose tools where relevant, alongside dedicated
competitors. Seek accounts that explain what works and where the same workflow
still takes effort. Vendor descriptions of an alternative do not show adoption.

Classify each proposed URL by the evidence it is expected to contain:

- `1` — the buyer speaking directly in first person: forum/community posts, review bodies,
  Q&A answers, issue/support discussions, or public workflow descriptions.
- `2` — behavioural artifacts: job postings, tool or integration listings, directories,
  public workflows, pricing pages, conference listings, or member listings.
- `3` — third-party interpretation: vendor blogs, listicles, analyst posts, and category
  explainers.

For every source return its exact URL, a short reason, the expected tier, and the venue name
when useful. Search for Tier 1 first, then Tier 2. Tier 3 is useful mainly when it points to a
better primary source.

# Community search phrases

Also return up to 4 `queries`. Python runs each one against the search APIs of public
communities (discussion forums) and reads the matching threads itself, so these reach
firsthand voices on venues that refuse a page fetch.

- Write each query as 2 to 4 plain words that a member of this audience would use when
  describing the workflow, naming the tool or method they use today, or complaining about it.
  Every word must match, so a long query finds nothing.
- Vary them: one on the workflow, one on the incumbent tool or method, one on the role or
  trade. When useful, use the remaining query for a manual or general-purpose way to do
  the same task. Use the audience's vocabulary, not a marketer's.
- No URLs, no quotation marks, no search operators, no site names.

# Rules

- This call locates URLs only. Search snippets are never evidence and no snippet claim will
  be persisted.
- Do not report findings about the audience in `reason`; say what evidence the URL should
  contain.
- Do not search for product fit, campaign angles, objections to a product, features,
  recommendations, or copy.
- Do not invent URLs. Return fewer when fewer credible pages are findable.
- Never return private, authenticated, local-network, file, FTP, or non-HTTP URLs.
