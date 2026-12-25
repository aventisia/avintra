type VoiceResetInput = {
  providerChanged: boolean;
  languageChanged: boolean;
  modelChanged?: boolean;
  credentialChanged?: boolean;
  language?: string;
  voice?: string;
};

const clearedValues = (language?: string, voice?: string) =>
  [language ? "language" : null, voice ? "voice" : null].filter(Boolean) as string[];

const clearedSentence = (language?: string, voice?: string) => {
  const cleared = clearedValues(language, voice);
  if (cleared.length === 0) return null;
  return {
    subject: cleared.join(" and "),
    verb: cleared.length > 1 ? "were" : "was",
  };
};

/** Names what a provider, language, model, or credential change cleared, for the note under the voice pickers. */
export const getVoiceClearedNote = ({
  providerChanged,
  languageChanged,
  modelChanged = false,
  credentialChanged = false,
  language,
  voice,
}: VoiceResetInput): string | null => {
  if (providerChanged) {
    const sentence = clearedSentence(language, voice);
    if (!sentence) return null;
    return `The ${sentence.subject} ${sentence.verb} cleared because the provider changed.`;
  }

  if (languageChanged) {
    if (!voice) return null;
    return "The voice was cleared because the language changed.";
  }

  if (modelChanged || credentialChanged) {
    const sentence = clearedSentence(language, voice);
    if (!sentence) return null;
    const changed = [modelChanged ? "model" : null, credentialChanged ? "credential" : null]
      .filter(Boolean)
      .join(" and ");
    return `The ${sentence.subject} ${sentence.verb} cleared because the ${changed} changed.`;
  }

  return null;
};

type VoiceUnavailableInput = {
  scope: "model" | "language";
  languageCleared: boolean;
  voiceCleared: boolean;
};

/** Names a saved selection that the loaded catalog no longer offers. */
export const getVoiceUnavailableNote = ({
  scope,
  languageCleared,
  voiceCleared,
}: VoiceUnavailableInput): string | null => {
  const cleared = [languageCleared ? "language" : null, voiceCleared ? "voice" : null].filter(
    Boolean,
  ) as string[];
  if (cleared.length === 0) return null;
  const subject = cleared.join(" and ");
  const verb = cleared.length > 1 ? "are" : "is";
  return `The ${subject} ${verb} no longer offered for this ${scope}.`;
};
