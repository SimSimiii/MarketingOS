import { CheckCircle2 } from "lucide-react";

const steps = ["Offer", "Audience", "Argument", "Email & export"] as const;
export type AcquisitionStep = (typeof steps)[number];

export function AcquisitionSteps({ current, complete = false }: { current: AcquisitionStep; complete?: boolean }) {
  const active = steps.indexOf(current);
  return (
    <ol aria-label="Acquisition email progress" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      {steps.map((step, index) => {
        const done = complete || index < active;
        const selected = !complete && index === active;
        return (
          <li key={step} aria-current={selected ? "step" : undefined}
            className={`flex min-w-0 items-center gap-2 rounded-lg border px-3 py-2 text-xs font-medium ${selected ? "border-violet-400/60 bg-violet-400/10 text-violet-100" : done ? "border-emerald-400/20 text-emerald-200" : "border-border text-muted-foreground"}`}>
            {done && <CheckCircle2 className="size-3.5 shrink-0" aria-label="Complete" />}
            <span>{step}</span>
          </li>
        );
      })}
    </ol>
  );
}
