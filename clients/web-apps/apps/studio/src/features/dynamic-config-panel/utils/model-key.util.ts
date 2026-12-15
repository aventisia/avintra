const MODEL_KEY_SEPARATOR = "::";

/** Joins a provider and model into the single key the model picker uses. */
export const encodeModelKey = (provider: string, model: string): string =>
  `${provider}${MODEL_KEY_SEPARATOR}${model}`;

/** Splits a picker key into its provider and model; null when the key has no separator. */
export const decodeModelKey = (key: string): { provider: string; model: string } | null => {
  const separatorIndex = key.indexOf(MODEL_KEY_SEPARATOR);
  if (separatorIndex < 0) return null;
  return {
    provider: key.slice(0, separatorIndex),
    model: key.slice(separatorIndex + MODEL_KEY_SEPARATOR.length),
  };
};
