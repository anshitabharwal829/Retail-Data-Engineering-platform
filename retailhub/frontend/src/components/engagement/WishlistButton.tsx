import { Heart } from "lucide-react";
import { useLocation, useNavigate } from "react-router";

import { errorMessage } from "@/api/client";
import { useAddToWishlist, useRemoveFromWishlist, useWishlist } from "@/api/engagement";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { useToasts } from "@/stores/toast";

/** Heart toggle for one variant. Guests are sent to log in first. */
export function WishlistButton({ variantId, label }: { variantId: number | undefined; label: string }) {
  const user = useAuth((s) => s.user);
  const navigate = useNavigate();
  const location = useLocation();
  const wishlist = useWishlist();
  const add = useAddToWishlist();
  const remove = useRemoveFromWishlist();
  const toast = useToasts((s) => s.show);
  const saved = wishlist.data?.find((w) => w.variant_id === variantId);
  const busy = add.isPending || remove.isPending;

  function toggle() {
    if (!user) return navigate(`/login?next=${encodeURIComponent(location.pathname)}`);
    if (variantId === undefined) return;
    if (saved) remove.mutate(saved.id);
    else
      add.mutate(variantId, {
        onSuccess: () => toast({ title: "Saved to your wishlist", description: label, action: { label: "View wishlist", href: "/account/wishlist" } }),
        onError: (error) => toast({ title: "Could not save", description: errorMessage(error) }),
      });
  }

  return (
    <Button
      type="button"
      size="lg"
      variant="outline"
      onClick={toggle}
      disabled={busy || variantId === undefined}
      aria-pressed={Boolean(saved)}
      aria-label="Save to wishlist"
      title={saved ? "Remove from wishlist" : "Add to wishlist"}
      className={cn("px-4", saved && "border-rose-200 bg-rose-50 text-rose-600 hover:border-rose-300 hover:bg-rose-100")}
    >
      <Heart aria-hidden className={cn("transition-transform", saved && "scale-110 fill-rose-500 text-rose-500")} />
    </Button>
  );
}
