import { useCallback, useState } from "react";

/**
 * How many list items are revealed so far, growing by `batchSize` on each call to `revealMore`
 * and returning to one batch whenever `resetKey` changes.
 */
export const useRevealedCount = (batchSize: number, resetKey: string) => {
  const [revealed, setRevealed] = useState({ resetKey, count: batchSize });

  if (revealed.resetKey !== resetKey) setRevealed({ resetKey, count: batchSize });
  const count = revealed.resetKey === resetKey ? revealed.count : batchSize;

  const revealMore = useCallback(
    () => setRevealed({ resetKey, count: count + batchSize }),
    [batchSize, count, resetKey],
  );

  return { count, revealMore };
};
