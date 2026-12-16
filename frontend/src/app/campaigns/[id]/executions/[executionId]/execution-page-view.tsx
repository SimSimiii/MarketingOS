"use client";


import { ExecutionLiveView } from "@/app/campaigns/[id]/executions/[executionId]/execution-live-view";
import { api, nullIfMissing } from "@/lib/api-client";
import { PageData, notFound, usePageData, useRouteIds } from "@/lib/page-data";

export function ExecutionResultView() {
  const { campaignId: id, executionId } = useRouteIds();
  const state = usePageData(async () => {

  // The brand, so answers to the run's own questions can be kept with the
  // business rather than with this one campaign - what a company charges is
  // true of the company, and the next campaign should not have to ask again.
  // Fetched beside the result rather than behind it: the campaign id comes from
  // the route, so nothing here needs the result to know what to ask for.
  const [result, campaign] = await Promise.all([
    api.getExecutionResult(executionId).catch(nullIfMissing),
    api.getCampaign(id).catch(nullIfMissing),
  ]);
  if (!result) {
    notFound();
  }
  return { result, campaign };
  }, [id, executionId]);

  return (
    <PageData state={state}>
      {({ result, campaign }) => {


  return (
    <ExecutionLiveView key={executionId}
      executionId={executionId}
      campaignId={id}
      brandId={campaign?.brand_id ?? null}
      campaignName={campaign?.name ?? null}
      campaign={campaign}
      initialStatus={result.status}
      initialAssets={result.assets}
      initialResult={result.result}
      initialErrorMessage={result.error_message}
      initialQuotaMessage={result.quota_resume_message ?? null}
      initialQuotaRole={result.quota_resume_role ?? null}
      startedAt={result.started_at}
      completedAt={result.completed_at}
    />
  );
      }}
    </PageData>
  );
}
