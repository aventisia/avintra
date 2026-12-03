const backgroundReplies = new Map<string, Promise<void>>();

/** Remembers a conversation's reply that is still streaming after its chat page closed. */
export function trackBackgroundReply(conversationId: string, reply: Promise<void>): void {
  const tracked: Promise<void> = reply.finally(() => {
    if (backgroundReplies.get(conversationId) === tracked) backgroundReplies.delete(conversationId);
  });
  backgroundReplies.set(conversationId, tracked);
}

/** Resolves once the conversation has no reply streaming in the background. */
export const backgroundReplyEnd = (conversationId: string): Promise<void> =>
  backgroundReplies.get(conversationId) ?? Promise.resolve();
