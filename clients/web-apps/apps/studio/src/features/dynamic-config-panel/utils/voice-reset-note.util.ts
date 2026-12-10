type VoiceResetInput = {
  providerChanged: boolean;
  languageChanged: boolean;
  modelChanged?: boolean;
  credentialChanged?: boolean;
  language?: string;
  voice?: string;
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
    const cleared = [language ? "language" : null, voice ? "voice" : null].filter(Boolean);
    if (cleared.length === 0) return null;
    const verb = cleared.length > 1 ? "were" : "was";
    return `The ${cleared.join(" and ")} ${verb} cleared because the provider changed.`;
  }

  if (languageChanged && voice) return "The voice was cleared because the language changed.";

  if ((modelChanged || credentialChanged) && voice) {
    const changed = [modelChanged ? "model" : null, credentialChanged ? "credential" : null]
      .filter(Boolean)
      .join(" and ");
    return `The voice was cleared because the ${changed} changed.`;
  }

  return null;
};
