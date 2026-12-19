"use client";

import { ChevronDown, Download } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import type { GeneratedAsset } from "@/lib/types";
import { recordBetaExport } from "@/lib/beta-export";

function downloadFile(content: string, name: string, type: string): boolean {
  const url = URL.createObjectURL(new Blob([content], { type }));
  try {
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    return true;
  } catch {
    toast.error("Could not download the email. Try copying it instead.");
    return false;
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

export function ExportEmailButton({ asset, executionId }: { asset: GeneratedAsset; executionId?: string }) {
  const name = `marketingos-email-${asset.position || 1}`;
  const pending = asset.asset_metadata?.sequence_review_pending === true;
  const text = `${pending ? "Sequence review pending.\n\n" : ""}${asset.content}`;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button type="button" variant="outline" size="sm" />}>
        <Download aria-hidden="true" /> {pending ? "Export draft" : "Export"} <ChevronDown aria-hidden="true" className="size-3" />
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        <DropdownMenuItem onClick={() => { if (downloadFile(text, `${name}${pending ? "-draft" : ""}.txt`, "text/plain;charset=utf-8")) recordBetaExport(executionId, asset.id, "download_text"); }}>{pending ? "Draft text (.txt)" : "Text (.txt)"}</DropdownMenuItem>
        {asset.content_html && !pending && <DropdownMenuItem onClick={() => { if (downloadFile(asset.content_html!, `${name}.html`, "text/html;charset=utf-8")) recordBetaExport(executionId, asset.id, "download_html"); }}>HTML (.html)</DropdownMenuItem>}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** A local text download works even when clipboard permission is unavailable. */
export function ExportAllButton({ assets, executionId }: { assets: GeneratedAsset[]; executionId?: string }) {
  if (assets.length === 0) return null;

  function download() {
    const text = [...assets].sort((a, b) => a.position - b.position).map((asset) => {
      const review = asset.asset_metadata?.sequence_review_pending === true
        ? "Sequence review pending.\n\n" : "";
      return `${asset.title}\n${"-".repeat(asset.title.length)}\n\n${review}${asset.content}`;
    }).join("\n\n\n");
    if (downloadFile(`\uFEFF${text}`, "marketingos-drafts.txt", "text/plain;charset=utf-8") && assets.some((asset) => asset.asset_type === "email")) {
      recordBetaExport(executionId, null, "download_text");
    }
  }

  return <Button type="button" variant="outline" size="sm" onClick={download}>
    <Download className="size-4" aria-hidden="true" />Download text
  </Button>;
}
