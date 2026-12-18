import { useEffect, useRef, useState } from "react";

/**
 * Gives a key that restarts the chat session when the route moves to another agent or
 * conversation, but not when the route only catches up with a conversation the session just created.
 */
export const useChatSessionKey = (flowVersionId?: string, conversationId?: string) => {
  const [sessionKey, setSessionKey] = useState(0);
  const allocatedIdRef = useRef<string>();
  const previousRef = useRef({ flowVersionId, conversationId });

  useEffect(() => {
    const previous = previousRef.current;
    previousRef.current = { flowVersionId, conversationId };
    if (previous.flowVersionId === flowVersionId && previous.conversationId === conversationId)
      return;
    if (conversationId && conversationId === allocatedIdRef.current) return;
    setSessionKey((key) => key + 1);
  }, [flowVersionId, conversationId]);

  return {
    sessionKey,
    markAllocated: (id: string) => {
      allocatedIdRef.current = id;
    },
  };
};
