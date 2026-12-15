/** A live track tapped into an analyser; `disconnect` releases its audio nodes. */
export type AudioProbe = {
  analyser: AnalyserNode;
  disconnect: () => void;
};

/** Taps a live track into a new analyser; null when the browser has no usable Web Audio. */
export const openAudioProbe = (
  getContext: () => AudioContext,
  track: MediaStreamTrack,
  options: AnalyserOptions,
): AudioProbe | null => {
  try {
    if (typeof AudioContext === "undefined") return null;
    const context = getContext();
    const source = context.createMediaStreamSource(new MediaStream([track]));
    const analyser = Object.assign(context.createAnalyser(), options);
    // IMPORTANT NOTE: an analyser without a sink is not pulled in some
    // browsers, so route it to the destination through a silent gain.
    const sink = context.createGain();
    sink.gain.value = 0;
    source.connect(analyser);
    analyser.connect(sink);
    sink.connect(context.destination);
    void context.resume();
    return {
      analyser,
      disconnect: () => [source, analyser, sink].forEach((node) => node.disconnect()),
    };
  } catch {
    return null;
  }
};
