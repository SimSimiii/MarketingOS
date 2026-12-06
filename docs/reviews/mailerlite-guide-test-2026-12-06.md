# MarketingOS first-use test with MailerLite

The integrated browser completed the guided acquisition workflow on 6 December 2026. MarketingOS delivered one English email and the downloaded text matched the stored draft. The email quoted a Polish-market price for an audience with no stated country. I would correct that before using the draft.

- [Homepage supplied to MarketingOS](https://www.mailerlite.com/)
- [Downloaded text](../optimization/mailerlite-guide-test-2026-12-06/marketingos-drafts.txt)
- [Stored HTML](../optimization/mailerlite-guide-test-2026-12-06/runs/55b7eeb6-1ad4-4521-a8a1-fad62d9461c1/email.html)
- [Brief screenshot](../optimization/mailerlite-guide-test-2026-12-06/screenshots/05-campaign-brief.jpg) and [delivery screenshot](../optimization/mailerlite-guide-test-2026-12-06/screenshots/06-delivered-email.jpg)
- [Run trace](../optimization/mailerlite-guide-test-2026-12-06/runs/55b7eeb6-1ad4-4521-a8a1-fad62d9461c1/result.json)

## What happened

The original installation saved the brand, then displayed “We couldn’t load this page.” Clicking **Try again** reproduced the failure. The campaign list returned HTTP 500 because the SQLite schema lacked `campaign.steering`. I switched the local backend to a separate database initialized with the full migration chain and created the brand again in the integrated browser. The original installation still requires its own migration review. [Initial error screenshot](../optimization/mailerlite-guide-test-2026-12-06/screenshots/01-brand-load-error.jpg)

For the successful attempt I entered only the business name and homepage. Both optional fields stayed blank. MarketingOS considered a small e-commerce business owner first. It could not verify which Shopify triggers were included in the free plan or trial. It then selected “Solo creator or small business owner growing an email list” and recommended a limited email based on product facts. I ran the first campaign with the recommended settings and no override.

| Stage | Observed result | Editorial assessment |
|---|---|---:|
| Collection | Nine initial pages. Two further pages came from the app’s own product verification. Three initial pages were national versions of pricing. | 7/10 |
| Knowledge | Knowledge reached version 2. The English pricing page was collected, but the campaign screen highlighted three Polish citations. | 6/10 |
| Product capabilities | Seven catalog entries in the saved snapshot. The workflow retained uncertainty about Shopify entitlements. | 7/10 |
| Competitors | Three named candidates and one profiled competitor in the guided scan. | 6/10 |
| Positioning | The positioning map was available. A narrow comparison provides limited grounds for a claim of uniqueness. | 5/10 |
| Audience map | Two specific use cases with different product requirements. The app changed target automatically when the first target needed more verification. | 7/10 |
| Selected audience research | Four sources fetched, three fetch failures and zero source-backed problems retained. | 4/10 |
| Relevance dossier | Current dossier `017329e8-b994-42ce-90d5-d045a030f50d`, generation version 1, schema 2. The run trace confirms it was used and no withheld evidence was selected. | 6/10 |
| Email and export | One English email passed source review. The subject, body, signature, link and special characters survived export and matched the stored draft. The desktop HTML preview loaded. Mobile layout remains unverified because the capture still returned desktop dimensions. | 7/10 |

## Email review

The email makes a clear offer to a small business that wants signup forms, websites and automations in one plan. The trace marks E13, E5 and E2 as assigned and used. The English pricing page confirms Comfort's feature limits and lists a starting price of $12/month. The email instead uses the Polish price of 55 zł/month without saying that this is the Polish offer. The call to action opened MailerLite's official registration page in the integrated browser. The page confirmed the 14-day trial and no card requirement. I did not submit the form. [English pricing and plan terms](https://www.mailerlite.com/pricing) · [Trial signup](https://accounts.mailerlite.com/signup)

**Editorial score 71/100.** Factual support 16/25, audience and offer clarity 15/20, specificity and argument 12/20, subject and call-to-action continuity 13/15, polish and rendering 7/10, absence of unsupported promises and repetition 8/10.

The necessary edit is to remove the regional price or qualify it for the intended market. A more concrete opening could show how a buyer would use a signup form and follow-up automation together. The test did not include a human recipient or measure purchases, replies or willingness to pay.

## Tester feedback

| Question | Rating |
|---|---:|
| Knowing where to click and what to do on the migrated instance | 4/5 |
| Understanding the proposed audience | 4/5 |
| Trusting the facts for the intended market | 3/5 |
| Understanding the offer from the email alone | 4/5 |
| Finding the argument persuasive | 3/5 |
| Obtaining a usable export | 5/5 |

Preparation took **11 min 25 s** and 18 model calls. Generation took **2 min 30 s** and three model calls, reusing Knowledge from this preparation. That is **13 min 55 s of processing**, excluding the initial environment repair and manual review. Hands-on time was not timed separately. The app estimated $3.36 for preparation and $0.96 for generation. These are app estimates for calls made through configured subscriptions.

The organizer had to recover from a database schema mismatch. After that, the browser workflow needed no extra facts, manual audience changes or second generation. I would use the draft after correcting the price and reviewing the opening. The regional pricing issue remains in the preserved first-run output. The result is one completed usability test, with commercial validation still open.
