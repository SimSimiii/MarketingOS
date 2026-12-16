"use client";

import { useState } from "react";
import Link from "next/link";
import { toast } from "sonner";

import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api-client";
import { formatAbsolute } from "@/lib/format";
import { refreshPage } from "@/lib/page-data";
import type { KnowledgeBase, ProductOffer } from "@/lib/types";
import type { ApiSchemas } from "@/lib/api-schema";

export function ProductProfile({ product, base, sourceReview }: {
  product: ProductOffer;
  base: KnowledgeBase | null;
  sourceReview: ApiSchemas["ProductSourceReview"] | null;
}) {
  const [refreshing, setRefreshing] = useState(false);
  const facts = (base?.shelves ?? [])
    .filter(({ category }) => ["product", "commercial", "technical"].includes(category))
    .flatMap(({ entries }) => entries.filter(({ citable, verbatim }) => citable && verbatim))
    .sort((a, b) => b.value - a.value)
    .slice(0, 5);

  async function checkPage() {
    if (refreshing) return;
    setRefreshing(true);
    try {
      const result = await api.refreshProductSource(product.id);
      refreshPage();
      toast.success(result.impacts?.length ? "Some email passages need a source check." : "Product page checked.");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not check the product page.");
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <Card>
      <CardHeader><CardTitle>Product facts and offer</CardTitle></CardHeader>
      <CardContent className="space-y-4 text-sm">
        <div>
          <p className="font-medium">Product page and email destination</p>
          <a className="break-all text-violet-300 underline underline-offset-2" href={product.url}
            target="_blank" rel="noreferrer">{product.url}</a>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm" variant="outline" disabled={refreshing} onClick={checkPage}>
            {refreshing ? "Checking…" : "Check the product page again"}
          </Button>
          {sourceReview?.captured_at && <span className="text-muted-foreground">Saved version from {formatAbsolute(sourceReview.captured_at)}</span>}
        </div>
        {sourceReview?.evidence_needs_refresh && (
          <p role="status" className="rounded-md border border-amber-400/30 p-3 text-amber-200">
            The saved page differs from the compiled evidence. Preparing a new brief will refresh the product facts.
          </p>
        )}
        {Boolean(sourceReview?.impacts?.length) && (
          <div className="space-y-2 rounded-md border border-amber-400/30 p-3">
            <p className="font-medium">Recent emails with a quotation missing from the saved page</p>
            <p className="text-muted-foreground">Open the email to request an adjustment to the passages listed here.</p>
            <ul className="space-y-3">
              {sourceReview?.impacts?.map((impact) => (
                <li key={impact.asset_id}>
                  <Link className="text-violet-300 underline underline-offset-2"
                    href={`/campaigns/${impact.campaign_id}/executions/${impact.execution_id}#email-${impact.asset_id}`}>{impact.title}</Link>
                  <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
                    {impact.passages.map((passage) => <li key={passage}>{passage}</li>)}
                  </ul>
                </li>
              ))}
            </ul>
          </div>
        )}
        {facts.length ? (
          <ul className="divide-y border-y">
            {facts.map((fact) => (
              <li key={fact.id} className="py-2.5">
                <details>
                  <summary className="cursor-pointer font-medium">{fact.statement}</summary>
                  <blockquote className="mt-2 border-l-2 border-violet-400/40 pl-3 text-muted-foreground">{fact.verbatim}</blockquote>
                  {fact.context?.conditions && <p className="mt-2 text-muted-foreground">{fact.context.conditions}</p>}
                  {fact.context?.limitations && <p className="mt-1 text-muted-foreground">{fact.context.limitations}</p>}
                  {/^(https?):\/\//i.test(fact.source) && (
                    <a className="mt-2 inline-block text-violet-300 underline underline-offset-2"
                      href={fact.source} target="_blank" rel="noreferrer">Open source</a>
                  )}
                </details>
              </li>
            ))}
          </ul>
        ) : <p className="text-muted-foreground">{base ? "The saved analysis has no citable product facts yet." : "Prepare an email to read this page and save what it supports."}</p>}
        {base && <Link href={`/brands/${product.id}/knowledge/base`} className={buttonVariants({ variant: "outline", size: "sm" })}>
          See all saved evidence
        </Link>}
      </CardContent>
    </Card>
  );
}
