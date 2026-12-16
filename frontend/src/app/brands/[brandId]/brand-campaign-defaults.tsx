"use client";

import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api-client";
import type { ApiSchemas } from "@/lib/api-schema";
import { refreshPage } from "@/lib/page-data";

export function BrandCampaignDefaults({ brandId, defaults }: {
  brandId: string;
  defaults: ApiSchemas["CampaignPreferences"];
}) {
  const [sender, setSender] = useState(defaults.sender_name ?? "");
  const [directions, setDirections] = useState(defaults.directions ?? "");
  const [saving, setSaving] = useState(false);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (saving) return;
    setSaving(true);
    try {
      const saved = await api.saveCampaignPreferences(brandId, { sender_name: sender, directions });
      setSender(saved.sender_name ?? "");
      setDirections(saved.directions ?? "");
      refreshPage();
      toast.success("Campaign defaults saved.");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save your defaults.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <details className="rounded-xl border p-4 text-sm">
      <summary className="cursor-pointer font-medium">Brand campaign defaults</summary>
      <form className="mt-4 max-w-xl space-y-3" onSubmit={save}>
        <p className="text-muted-foreground">Shared by this brand and its products. You can edit them when preparing each email.</p>
        <Label htmlFor="saved-campaign-sender">Sender name</Label>
        <Input id="saved-campaign-sender" value={sender} maxLength={256} onChange={(event) => setSender(event.target.value)} />
        <Label htmlFor="saved-campaign-directions">Market and writing directions</Label>
        <Textarea id="saved-campaign-directions" value={directions} maxLength={1000}
          placeholder="For example: Our readers are in France. Skip discounts in introductory emails."
          onChange={(event) => setDirections(event.target.value)} />
        <Button type="submit" size="sm" disabled={saving}>{saving ? "Saving…" : "Save defaults"}</Button>
      </form>
    </details>
  );
}
