/**
 * Lets Studio offer plain "System Prompt" / "User Prompt" boxes for actions whose
 * input is an OpenAI-style `messages` list, which a form cannot express.
 */
export function hasChatMessages(inputSchema: any): boolean {
  const fields = inputSchema?.fields;
  const item = fields?.messages?.items?.fields;
  if (!item?.role || !item.content || fields.systemPrompt || fields.userPrompt) return false;
  return !item.role.enum || item.role.enum.includes("system");
}

/** Build `messages` from the prompt boxes, around any history already in `messages`. */
export function composeChatMessages(inputSchema: any, payload: any): any {
  if (!hasChatMessages(inputSchema)) return payload;
  const { systemPrompt, userPrompt, ...rest } = payload ?? {};
  if (!systemPrompt && !userPrompt) return rest;
  const history = Array.isArray(rest.messages) ? rest.messages : [];
  return {
    ...rest,
    messages: [
      ...(systemPrompt ? [{ role: "system", content: systemPrompt }] : []),
      ...history,
      ...(userPrompt ? [{ role: "user", content: userPrompt }] : []),
    ],
  };
}
