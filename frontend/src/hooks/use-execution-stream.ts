"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api-client";
import type { ExecutionStatus, LiveExecutionEvent } from "@/lib/types";
import { formatTime } from "@/lib/format";
import { startVisiblePolling } from "@/lib/visible-polling";
/** Poll saved snapshots while a run is active. */
export function useExecutionStream(executionId: string, initiallyLive: boolean) {
  const [events, setEvents] = useState<LiveExecutionEvent[]>([]);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const [snapshotStatus, setSnapshotStatus] = useState<ExecutionStatus | null>(null);
  const generation = useRef(0);
  const load = useCallback(async (active: () => boolean = () => true) => {
    const current = ++generation.current;
    try {
      const timeline = await api.getExecutionTimeline(executionId);
      if (!active() || current !== generation.current) return;
      setEvents(timeline.events);
      setSnapshotStatus(timeline.status ?? null);
      setUpdatedAt(formatTime(Date.now()));
      setPhase("ready");
      return timeline.events.some((event) => event.type === "execution_finished") ||
        (timeline.status != null && timeline.status !== "running" && timeline.status !== "pending");
    } catch {
      if (active() && current === generation.current) setPhase("error");
    }
  }, [executionId]);
  useEffect(() => {
    let cancelled = false;
    let stop: (() => void) | undefined;
    async function poll() {
      const finished = await load(() => !cancelled);
      if (finished) stop?.();
    }
    const timer = setTimeout(() => {
      void load(() => !cancelled).then((finished) => {
        if (!cancelled && initiallyLive && !finished) stop = startVisiblePolling(poll, 5000);
      });
    }, 0);
    return () => {
      cancelled = true;
      clearTimeout(timer);
      stop?.();
    };
  }, [initiallyLive, load]);
  const refresh = useCallback(async () => {
    setPhase("loading");
    api.invalidate();
    await load();
  }, [load]);
  return { events, phase, refresh, updatedAt, snapshotStatus };
}
