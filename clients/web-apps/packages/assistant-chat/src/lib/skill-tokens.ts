const INLINE_SKILL_PATTERN = /(?:^|\s)\/([A-Za-z0-9][A-Za-z0-9_-]*)/g;

export const INLINE_SKILL_RESERVED: readonly string[] = [
  "new",
  "files",
  "table",
  "chart",
  "page",
  "diagram",
  "doc",
];

export const INLINE_SKILL_MAX_COUNT = 20;

/** Skill names typed as `/name` in the composer text, excluding reserved commands. */
export const extractInlineSkillNames = (text: string): string[] | undefined => {
  const names: string[] = [];
  for (const match of text.matchAll(INLINE_SKILL_PATTERN)) {
    const name = match[1];
    if (!INLINE_SKILL_RESERVED.includes(name) && !names.includes(name)) names.push(name);
    if (names.length >= INLINE_SKILL_MAX_COUNT) break;
  }
  return names.length > 0 ? names : undefined;
};

export type InlineSkillTokens = {
  /** Skill names typed as `/name`, in order of appearance. */
  skills: string[];
  /** The message without its `/skill` tokens, with newlines preserved. */
  rest: string;
};

/** Splits `/skill` tokens out of a user message, keeping the remaining text. */
export const splitInlineSkillTokens = (text: string): InlineSkillTokens => {
  const skills: string[] = [];
  const rest = text
    .replace(INLINE_SKILL_PATTERN, (full, name: string) => {
      if (INLINE_SKILL_RESERVED.includes(name)) return full;
      const leading = /^\s/.test(full) ? full[0] : " ";
      if (skills.includes(name)) return leading;
      if (skills.length >= INLINE_SKILL_MAX_COUNT) return full;
      skills.push(name);
      return leading;
    })
    .replace(/\r\n?/g, "\n")
    .replace(/[ \t]+/g, " ")
    .replace(/[ \t]*\n[ \t]*/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
  return { skills, rest };
};
