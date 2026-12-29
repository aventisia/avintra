import { useEffect, useMemo, useRef, useState } from "react";
import { useFormContext } from "react-hook-form";

import type { VoiceOption } from "../types/voice-provider.type";
import {
  type VoiceSelection,
  findOfferedLanguage,
  findOfferedVoice,
  getVoiceLanguageUnavailableNote,
  getVoiceModelUnavailableNote,
  getVoiceSelectionReset,
} from "../utils/voice-selection-reset.util";

type VoiceSelectionResetOptions = {
  fields: { language: string; voice: string };
  provider?: string;
  model?: string;
  credential?: string;
  language?: string;
  voice?: string;
  languages: VoiceOption[];
  voices: VoiceOption[];
  languagesReady: boolean;
  voicesReady: boolean;
  isDirty: boolean;
};

type ValidationReason = "initial" | "model";

const getVoicesKey = (identityKey: string, language: string) => `${identityKey}\u0000${language}`;

/**
 * Keeps saved voice selections until a loaded catalog proves them invalid,
 * clears values required by provider/credential/language changes, and returns
 * the visible note for the latest clear.
 */
export const useVoiceSelectionReset = ({
  fields,
  provider,
  model,
  credential,
  language,
  voice,
  languages,
  voices,
  languagesReady,
  voicesReady,
  isDirty,
}: VoiceSelectionResetOptions) => {
  const { setValue, formState } = useFormContext();
  const [clearedNote, setClearedNote] = useState<string | null>(null);
  const previousRef = useRef<VoiceSelection | null>(null);
  const validatedLanguagesKeyRef = useRef<string | null>(null);
  const validatedVoicesKeyRef = useRef<string | null>(null);
  const validationReasonRef = useRef<ValidationReason>("initial");

  const current = useMemo<VoiceSelection>(
    () => ({
      provider: (provider ?? "").trim(),
      model: (model ?? "").trim(),
      credential: (credential ?? "").trim(),
      language: language ?? "",
      voice: voice ?? "",
    }),
    [provider, model, credential, language, voice],
  );
  const identityKey = `${current.provider}\u0000${current.model}\u0000${current.credential}`;
  const languageField = fields.language;
  const voiceField = fields.voice;

  useEffect(() => {
    if (formState.disabled) return;
    const previous = previousRef.current;
    let effective: VoiceSelection = { ...current };
    let nextNote: string | null | undefined;

    if (!previous) {
      previousRef.current = effective;
    } else if (!isDirty) {
      const changed =
        previous.provider !== current.provider ||
        previous.model !== current.model ||
        previous.credential !== current.credential ||
        previous.language !== current.language ||
        previous.voice !== current.voice;
      if (changed) {
        if (
          previous.provider !== current.provider ||
          previous.model !== current.model ||
          previous.credential !== current.credential
        ) {
          validatedLanguagesKeyRef.current = null;
          validatedVoicesKeyRef.current = null;
          validationReasonRef.current = "initial";
        } else if (previous.language !== current.language) {
          validatedVoicesKeyRef.current = null;
        }
        nextNote = null;
      }
      previousRef.current = effective;
    } else if (
      previous.provider !== current.provider ||
      previous.credential !== current.credential
    ) {
      const reset = getVoiceSelectionReset(previous, current);
      if (reset.clearLanguage) {
        effective = { ...effective, language: "" };
        setValue(languageField, "", { shouldDirty: true });
      }
      if (reset.clearVoice) {
        effective = { ...effective, voice: "" };
        setValue(voiceField, "", { shouldDirty: true });
      }
      previousRef.current = effective;
      validatedLanguagesKeyRef.current = null;
      validatedVoicesKeyRef.current = null;
      validationReasonRef.current = "initial";
      if (reset.note) nextNote = reset.note;
    } else if (previous.language !== current.language) {
      const reset = getVoiceSelectionReset(previous, current);
      if (reset.clearVoice) {
        effective = { ...effective, voice: "" };
        setValue(voiceField, "", { shouldDirty: true });
      }
      previousRef.current = effective;
      validatedVoicesKeyRef.current = null;
      validationReasonRef.current = "initial";
      if (reset.note) nextNote = reset.note;
      else if (current.language) nextNote = null;
    } else if (previous.model !== current.model) {
      previousRef.current = effective;
      validatedLanguagesKeyRef.current = null;
      validatedVoicesKeyRef.current = null;
      validationReasonRef.current = "model";
    } else if (previous.voice !== current.voice) {
      previousRef.current = effective;
      if (current.voice) nextNote = null;
    } else {
      previousRef.current = effective;
    }

    const validationShouldDirty = validationReasonRef.current === "model" || isDirty;

    if (languagesReady && validatedLanguagesKeyRef.current !== identityKey) {
      validatedLanguagesKeyRef.current = identityKey;
      if (effective.language) {
        const offeredLanguage = findOfferedLanguage(languages, effective.language);
        if (!offeredLanguage) {
          const note = getVoiceModelUnavailableNote(
            validationReasonRef.current,
            effective.language,
            effective.voice,
          );
          setValue(languageField, "", { shouldDirty: validationShouldDirty });
          if (effective.voice) {
            setValue(voiceField, "", { shouldDirty: validationShouldDirty });
          }
          effective = { ...effective, language: "", voice: "" };
          previousRef.current = effective;
          validatedVoicesKeyRef.current = null;
          if (note) nextNote = note;
        } else if (offeredLanguage !== effective.language) {
          setValue(languageField, offeredLanguage, { shouldDirty: validationShouldDirty });
          effective = { ...effective, language: offeredLanguage };
          previousRef.current = effective;
          validatedVoicesKeyRef.current = null;
        }
      }
    }

    if (
      languagesReady &&
      voicesReady &&
      effective.language &&
      validatedVoicesKeyRef.current !== getVoicesKey(identityKey, effective.language)
    ) {
      validatedVoicesKeyRef.current = getVoicesKey(identityKey, effective.language);
      if (effective.voice) {
        const offeredVoice = findOfferedVoice(voices, effective.voice);
        if (!offeredVoice) {
          const note = getVoiceLanguageUnavailableNote(
            validationReasonRef.current,
            effective.voice,
          );
          setValue(voiceField, "", { shouldDirty: validationShouldDirty });
          effective = { ...effective, voice: "" };
          previousRef.current = effective;
          if (note) nextNote = note;
        } else if (offeredVoice !== effective.voice) {
          setValue(voiceField, offeredVoice, { shouldDirty: validationShouldDirty });
          effective = { ...effective, voice: offeredVoice };
          previousRef.current = effective;
        }
      }
    }

    const languagesValidated = languagesReady && validatedLanguagesKeyRef.current === identityKey;
    const voicesValidated =
      !effective.language ||
      (voicesReady &&
        validatedVoicesKeyRef.current === getVoicesKey(identityKey, effective.language));
    if (languagesValidated && voicesValidated) {
      validationReasonRef.current = "initial";
    }

    if (nextNote !== undefined) setClearedNote(nextNote);
  }, [
    current,
    isDirty,
    languages,
    languagesReady,
    voices,
    voicesReady,
    languageField,
    voiceField,
    setValue,
    identityKey,
    formState.disabled,
  ]);

  return clearedNote;
};
