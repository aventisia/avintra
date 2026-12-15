export type MentionableConnector = { id: string; name: string };

const TOKEN_CHAR = /[\p{L}\p{N}_]/u;

const isBoundary = (text: string, index: number) =>
  index < 0 || index >= text.length || !TOKEN_CHAR.test(text[index]);

/**
 * Returns the connector catalog ids named by `@name` tokens in the message.
 * Matching is case-insensitive, requires token boundaries, and lets the
 * longest connector name claim an occurrence before a shorter prefix can.
 */
export const getMentionedConnectorIds = (
  text: string,
  connectors: readonly MentionableConnector[],
): string[] => {
  if (!text) return [];
  const haystack = text.toLowerCase();
  const candidates = connectors
    .map((connector) => ({ connector, needle: `@${connector.name.trim()}` }))
    .filter(({ needle }) => needle.length > 1)
    .sort((left, right) => right.needle.length - left.needle.length);
  const claimed: Array<[number, number]> = [];
  const matchedIds = new Set<string>();

  for (const { connector, needle } of candidates) {
    const lowerNeedle = needle.toLowerCase();
    let from = 0;
    while (from < haystack.length) {
      const start = haystack.indexOf(lowerNeedle, from);
      if (start === -1) break;
      const end = start + lowerNeedle.length;
      const overlaps = claimed.some(
        ([claimedStart, claimedEnd]) => start < claimedEnd && end > claimedStart,
      );
      if (isBoundary(text, start - 1) && isBoundary(text, end) && !overlaps) {
        claimed.push([start, end]);
        matchedIds.add(connector.id);
      }
      from = start + 1;
    }
  }

  return connectors
    .filter((connector) => matchedIds.has(connector.id))
    .map((connector) => connector.id);
};
