import { backgroundReplyEnd } from "@avplatform/assistant-chat/background-replies";
import { createAssistantUIModelAdapter } from "@avplatform/assistant-chat/model-adapter";
import { describe, expect, it, vi } from "vitest";

const { streamChatCompletion } = vi.hoisted(() => ({ streamChatCompletion: vi.fn() }));

vi.mock("../../../../assistant-chat/src/apis/streaming-chat-apis", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  streamChatCompletion,
}));

const frame = (type: string, output: unknown) => JSON.stringify({ type, output });

const userMessage = {
  id: "u1",
  role: "user",
  content: [{ type: "text", text: "Hi" }],
  attachments: [],
  createdAt: new Date(),
  metadata: { custom: {} },
};

class RunAbort extends Error {
  constructor(readonly detach: boolean) {
    super();
  }
}

const startRun = (onRunFinished: () => void, onReplyStart?: () => void) => {
  const runAbort = new AbortController();
  const adapter = createAssistantUIModelAdapter({
    getConversationId: async () => "c1",
    releaseRunAtDone: true,
    onRunFinished,
    onReplyStart,
  });
  const run = adapter.run({
    messages: [userMessage],
    abortSignal: runAbort.signal,
  } as never) as AsyncGenerator<unknown>;
  return { run, runAbort };
};

describe("model adapter when the run is aborted", () => {
  it("keeps the request open and drains it when the page is left", async () => {
    let requestSignal!: AbortSignal;
    let finishStream!: () => void;
    const streamFinished = new Promise<void>((resolve) => (finishStream = resolve));
    const reachedEnd = vi.fn();
    streamChatCompletion.mockImplementation(async function* (_request, signal: AbortSignal) {
      requestSignal = signal;
      yield frame("delta", "Hi");
      await streamFinished;
      yield frame("delta", " there");
      yield frame("done", "Hi there");
      reachedEnd();
    });
    const onRunFinished = vi.fn();
    const { run, runAbort } = startRun(onRunFinished);

    await run.next();
    runAbort.abort(new RunAbort(true));
    await run.return(undefined);

    expect(requestSignal.aborted).toBe(false);
    expect(onRunFinished).not.toHaveBeenCalled();
    const replyEnded = vi.fn();
    void backgroundReplyEnd("c1").then(replyEnded);
    await Promise.resolve();
    expect(replyEnded).not.toHaveBeenCalled();
    finishStream();
    await vi.waitFor(() => expect(onRunFinished).toHaveBeenCalledOnce());
    expect(reachedEnd).toHaveBeenCalledOnce();
    await vi.waitFor(() => expect(replyEnded).toHaveBeenCalledOnce());
  });

  it("reports the reply start on its first frame, even when that frame is not text", async () => {
    streamChatCompletion.mockImplementation(async function* () {
      yield frame("reasoning", "Thinking");
      yield frame("done", "");
    });
    const onReplyStart = vi.fn();
    const { run } = startRun(vi.fn(), onReplyStart);

    await run.next();

    expect(onReplyStart).toHaveBeenCalledOnce();
    await run.return(undefined);
  });

  it("cancels the request when the user stops the run", async () => {
    let requestSignal!: AbortSignal;
    streamChatCompletion.mockImplementation(async function* (_request, signal: AbortSignal) {
      requestSignal = signal;
      yield frame("delta", "Hi");
      yield frame("delta", " there");
    });
    const { run, runAbort } = startRun(vi.fn());

    await run.next();
    runAbort.abort(new RunAbort(false));

    expect(requestSignal.aborted).toBe(true);
    await run.return(undefined);
  });
});
