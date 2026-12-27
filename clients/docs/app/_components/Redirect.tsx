"use client";

import { useEffect } from "react";

// IMPORTANT NOTE: the site is a static export, so moved pages keep a stub that forwards in the
// browser. Released Avintra versions still link to the old addresses from their in-app help.
/** Forwards a moved page to its new address. */
export default function Redirect({ to }: { to: string }) {
  useEffect(() => {
    window.location.replace(to + window.location.hash);
  }, [to]);

  return (
    <p data-pagefind-ignore="all">
      This page has moved to <a href={to}>{to}</a>.
    </p>
  );
}
