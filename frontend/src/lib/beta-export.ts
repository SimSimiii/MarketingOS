import { api, readAccessToken } from "@/lib/api-client";
import type { ApiSchemas } from "@/lib/api-schema";

/** Record an observed action without delaying the actual copy or download. */
export function recordBetaExport(executionId: string | undefined, assetId: string | null, method: ApiSchemas["BetaExportCreate"]["method"]) {
  try {
    if (!executionId || !readAccessToken()) return;
    void api.recordBetaExport(executionId, { event_id: crypto.randomUUID(), asset_id: assetId, method }).catch(() => undefined);
  } catch {
    // Telemetry must not turn a successful export into a failed one.
  }
}
