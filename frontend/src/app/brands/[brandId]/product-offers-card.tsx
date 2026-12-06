"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api-client";
import { refreshPage, usePageData } from "@/lib/page-data";

export function ProductOffersCard({ brandId }: { brandId: string }) {
  const router = useRouter();
  const products = usePageData(() => api.listProductOffers(brandId), [brandId]);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");

  async function addProduct(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    try {
      const product = await api.createProductOffer(brandId, { name: name.trim(), url: url.trim() });
      setOpen(false);
      setName("");
      setUrl("");
      refreshPage();
      router.push(`/brands/${product.id}`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save this product.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader><CardTitle>Products</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        <Dialog open={open} onOpenChange={setOpen}>
          <DialogTrigger render={<Button variant="outline">Promote a specific product</Button>} />
          <DialogContent>
            <form onSubmit={addProduct} className="space-y-4">
              <DialogHeader>
                <DialogTitle>Promote a specific product</DialogTitle>
                <DialogDescription>Start with the exact page for a physical or digital product. Its buyers, sources and competitors are saved under this brand.</DialogDescription>
              </DialogHeader>
              <div className="space-y-2">
                <Label htmlFor="offer-name">Product name</Label>
                <Input id="offer-name" required maxLength={160} value={name} onChange={(event) => setName(event.target.value)} />
              </div>
              <div className="space-y-2">
                <Label htmlFor="offer-url">Public product page</Label>
                <Input id="offer-url" required type="url" pattern="https?://.+" maxLength={2048}
                  value={url} onChange={(event) => setUrl(event.target.value)} />
                <p className="text-xs text-muted-foreground">Use the link for the exact variant or edition when one is available.</p>
              </div>
              <DialogFooter>
                <Button type="submit" disabled={busy || !name.trim() || !url.trim()}>{busy ? "Opening…" : "Open product workspace"}</Button>
              </DialogFooter>
            </form>
          </DialogContent>
        </Dialog>
        {products.status === "ready" && products.data.length > 0 && (
          <ul className="divide-y border-t">
            {products.data.map((product) => (
              <li key={product.id}>
                <Link href={`/brands/${product.id}`} className="block py-2.5 text-sm font-medium hover:underline">{product.name}</Link>
              </li>
            ))}
          </ul>
        )}
        {products.status === "failed" && <p className="text-sm text-muted-foreground">Saved products could not be loaded.</p>}
      </CardContent>
    </Card>
  );
}
