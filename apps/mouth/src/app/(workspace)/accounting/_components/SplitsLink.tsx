"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { api } from "@/lib/api";
import { isMarginReader } from "@/lib/auth/owner";

/** The way to the confidential list. Shown to its two readers only; the server refuses anyone else. */
export function SplitsLink() {
  const [shown, setShown] = useState(false);
  useEffect(() => {
    let mounted = true;
    api
      .getProfile()
      .then((user) => {
        if (mounted) setShown(isMarginReader(user?.email));
      })
      .catch(() => {});
    return () => {
      mounted = false;
    };
  }, []);
  if (!shown) return null;
  return (
    <Link
      href="/accounting/splits"
      className="inline-flex items-center gap-1.5 text-sm font-semibold text-[var(--bz-text-2)] hover:text-[var(--bz-text-1)] max-sm:min-h-11"
    >
      Prices and splits <ArrowRight className="h-4 w-4" />
    </Link>
  );
}
