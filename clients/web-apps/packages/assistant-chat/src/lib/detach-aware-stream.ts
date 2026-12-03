const isDetachAbort = (signal: AbortSignal): boolean =>
  signal.aborted && (signal.reason as { detach?: unknown } | undefined)?.detach === true;

/**
 * A request signal that follows the run's abort only when the user stops the
 * run. Leaving the page detaches the run instead, and the request carries on.
 */
export function stopOnlySignal(runSignal: AbortSignal): AbortSignal {
  const request = new AbortController();
  const forwardStop = () => {
    if (!isDetachAbort(runSignal)) request.abort(runSignal.reason);
  };
  if (runSignal.aborted) forwardStop();
  else runSignal.addEventListener("abort", forwardStop, { once: true });
  return request.signal;
}

async function drain(frames: AsyncGenerator<string>): Promise<void> {
  try {
    while (!(await frames.next()).done);
  } catch {
    // IMPORTANT NOTE: the run is already abandoned, so a broken stream has nobody to report to.
  }
}

export interface DetachAwareStream {
  frames: AsyncGenerator<string>;
  /** Reads what is left of a stream abandoned by a detached run; null when nothing is left. */
  drainIfDetached: () => Promise<void> | null;
}

/**
 * Wraps a frame stream so that a run detached by leaving the page does not close
 * it: the server keeps streaming (and saving) the turn while the rest is drained.
 */
export function holdOpenWhenDetached(
  source: AsyncGenerator<string>,
  runSignal: AbortSignal,
): DetachAwareStream {
  let open = true;

  async function* frames(): AsyncGenerator<string> {
    try {
      while (true) {
        const next = await source.next();
        if (next.done) {
          open = false;
          return;
        }
        yield next.value;
      }
    } catch (error) {
      open = false;
      throw error;
    } finally {
      if (open && !isDetachAbort(runSignal)) {
        open = false;
        await source.return(undefined);
      }
    }
  }

  return {
    frames: frames(),
    drainIfDetached: () => (open && isDetachAbort(runSignal) ? drain(source) : null),
  };
}
