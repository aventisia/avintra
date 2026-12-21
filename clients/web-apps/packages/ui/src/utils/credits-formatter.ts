/** Full credits value with thousands separators and up to 2 decimals, never compacted to K/M/B. */
export const formatCredits = (credits: number) =>
  credits.toLocaleString("en-US", { maximumFractionDigits: 2 });
