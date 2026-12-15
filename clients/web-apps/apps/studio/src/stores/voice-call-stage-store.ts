import { create } from "zustand";

interface VoiceCallStageState {
  /** A live voice test call takes the whole studio, so the app header hides until it ends. */
  isCallActive: boolean;
  setCallActive: (isActive: boolean) => void;
}

export const useVoiceCallStageStore = create<VoiceCallStageState>((set) => ({
  isCallActive: false,

  setCallActive: (isActive) => set({ isCallActive: isActive }),
}));
