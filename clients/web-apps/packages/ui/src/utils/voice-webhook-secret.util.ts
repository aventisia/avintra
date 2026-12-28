const VOICE_WEBHOOK_SECRET_INPUT_KEY = "__TranscriptWebhookSecret__Voice";

type CanvasNode = {
  data?: { inputs?: { key?: unknown; value?: unknown }[] };
};

/** Returns canvas nodes with the transcript webhook signing secret blanked, for exported files. */
export const blankVoiceWebhookSecret = <TNode>(nodes: TNode[]): TNode[] =>
  nodes.map((node) => {
    const data = (node as CanvasNode | null)?.data;
    if (!Array.isArray(data?.inputs)) return node;

    return {
      ...node,
      data: {
        ...data,
        inputs: data.inputs.map((input) =>
          input?.key === VOICE_WEBHOOK_SECRET_INPUT_KEY ? { ...input, value: "" } : input,
        ),
      },
    } as TNode;
  });
