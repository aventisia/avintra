const readSelectedAgentIdentity = (value: unknown): string | null => {
  if (!value || typeof value !== "object") return null;
  const { id, flowId } = value as { id?: unknown; flowId?: unknown };
  if (typeof id !== "string" || !id || typeof flowId !== "string" || !flowId) return null;
  return JSON.stringify([flowId, id]);
};

/** Compares selected agents by `flowId` + `id`, ignoring extra DTO fields. */
export const isSameSelectedAgent = (current: unknown, prior: unknown): boolean =>
  readSelectedAgentIdentity(current) === readSelectedAgentIdentity(prior);
