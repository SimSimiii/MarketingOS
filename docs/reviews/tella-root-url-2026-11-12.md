# Tella, first-use acquisition test

The [brand audit](../optimization/tella-root-url-2026-11-12/journal.md) started with a new SaaS and its homepage. The guided own-offer brief used the default language, audience and acquisition instructions. No extra evidence, target, angle or CTA was entered. The application UI was offline. The run exercised the real routes and configured model subscription with a freshly migrated database, then rendered the exported HTML in Edge. [Tella homepage](https://www.tella.com/)

| Stage | Result | Editorial assessment |
| --- | --- | --- |
| Import | Nine pages and 33,477 words. The changelog supplied 74% of the text. | 6/10. Pricing and usable documentation were captured. The source mix was expensive for a first email. |
| First compilation and generation | 22 min 41 s, 20 completed model calls, 0 emails. | 3/10. The deadline was exceeded during knowledge compilation. The knowledge remained available. |
| Audience and argument on reuse | SaaS founder or product marketer preparing launch demos. One export can publish to several supported destinations. | 8/10. A plausible buyer and a concrete reason to pay attention. |
| Generation on reuse | 2 min 35 s, three completed model calls, one source-approved email. | 7/10. The copy uses much of its space explaining publishing controls. The CTA opens the homepage although it exposes a signup link. |
| Export | Plain text and HTML, rendered at 1280 and 390 pixels with no horizontal overflow. | 9/10. The link is consistent across exports. The live MarketingOS export controls remain untested. |

The delivered email scored **82/100** on editorial review. The components were facts 25/25, audience and offer 16/20, specificity and argument 13/20, subject, body and CTA 9/15, rendering 10/10, and unsupported promises or repetition 9/10. The published release note confirms the exact distribution workflow. It was discovered by the crawler. [Tella changelog](https://www.tella.com/docs/changelog)

The factual review passed and the report records that the guided path skips cold reading. The execution summary still displays a generic editorial warning because `CampaignExecution.review_reasons` treats `landed=false` as a warning without checking whether a cold reading was expected. This is separate from the editorial assessment above. [Execution summary logic](../../backend/app/models/campaign_execution.py)

I would not pay for this first-use experience. A prospecting draft eventually appeared after a separate restart. The initial workflow spent its full deadline compiling sources. The next product correction should reduce the amount compiled before the first email while keeping recent passages such as the changelog entry that supported this argument. The guided own-offer strategy also needs to give a stronger preference to a documented signup, trial or purchase destination when available. The application estimated USD 10.7736 and USD 1.0156 for the two executions. These figures estimate model usage under a subscription and are not observed charges. No conversion or live send was measured.

- [First execution](../optimization/tella-root-url-2026-11-12/isolated/runs/7308af13-695e-4379-9047-d5bba2e56692/result.json)
- [Email text](../optimization/tella-root-url-2026-11-12/isolated/runs/9975f955-2ca0-4379-b816-49f090881037/email-1.txt) · [HTML](../optimization/tella-root-url-2026-11-12/isolated/runs/9975f955-2ca0-4379-b816-49f090881037/email-1.html) · [Mobile rendering](../optimization/tella-root-url-2026-11-12/isolated/runs/9975f955-2ca0-4379-b816-49f090881037/email-1-390.png)
- [Commercial review](../optimization/tella-root-url-2026-11-12/commercial-review.json)
