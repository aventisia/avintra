import { create } from "zustand";

import type { VoiceBuilderSectionId, VoiceReadinessCheck } from "../types/voice-builder.type";

type VoiceBuilderState = {
  activeSection: VoiceBuilderSectionId;
  /** Required steps the open settings form still fails; null while no form is open. */
  pendingChecks: VoiceReadinessCheck[] | null;
  /** Increments on every settings edit so views can drop results from older settings. */
  configRevision: number;
  /** Current form value of the call-recording toggle, including unsaved edits. */
  callRecording: boolean;
  /** Current form value of the consent requirement, including unsaved edits. */
  callRecordingConsentRequired: boolean;
  setActiveSection: (section: VoiceBuilderSectionId) => void;
  setPendingChecks: (checks: VoiceReadinessCheck[]) => void;
  bumpConfigRevision: () => void;
  setCallRecording: (enabled: boolean) => void;
  setCallRecordingConsentRequired: (required: boolean) => void;
  reset: () => void;
};

const INITIAL_STATE = {
  activeSection: "prompt",
  pendingChecks: null,
  configRevision: 0,
  callRecording: false,
  callRecordingConsentRequired: true,
} satisfies Pick<
  VoiceBuilderState,
  | "activeSection"
  | "pendingChecks"
  | "configRevision"
  | "callRecording"
  | "callRecordingConsentRequired"
>;

export const useVoiceBuilderStore = create<VoiceBuilderState>((set) => ({
  ...INITIAL_STATE,
  setActiveSection: (activeSection) => set({ activeSection }),
  setPendingChecks: (pendingChecks) => set({ pendingChecks }),
  bumpConfigRevision: () => set((state) => ({ configRevision: state.configRevision + 1 })),
  setCallRecording: (callRecording) => set({ callRecording }),
  setCallRecordingConsentRequired: (callRecordingConsentRequired) =>
    set({ callRecordingConsentRequired }),
  reset: () => set(INITIAL_STATE),
}));
