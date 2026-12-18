import { ExternalLink } from "lucide-react";

export function sourceUrl(value?: string | null) {
  if (!value) return null;
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

export function SourceLink({ source, label }: { source?: string | null; label?: string }) {
  const href = sourceUrl(source);
  if (!href) return source ? <span className="break-all text-xs text-muted-foreground">{source}</span> : null;
  return (
    <a href={href} target="_blank" rel="noreferrer" className="inline-flex items-baseline gap-1 break-all text-xs font-medium text-violet-300 underline underline-offset-4">
      {label || new URL(href).hostname}<ExternalLink className="size-3 shrink-0" aria-hidden="true" />
    </a>
  );
}
