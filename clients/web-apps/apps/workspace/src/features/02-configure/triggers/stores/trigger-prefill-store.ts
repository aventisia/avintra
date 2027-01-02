import { create } from "zustand";

/** The agent and start a new trigger dialog opens with, for one dialog. */
export type TriggerPrefill = {
  rowId: string;
  agent: { id: string; name: string; versionNumber?: number };
  schedule?: {
    frequency?: string;
    interval?: number;
    atTime?: string;
    weekdays?: number[];
    monthDays?: number[];
    timezone?: string;
  };
};

export const useTriggerPrefillStore = create<{
  prefill: TriggerPrefill | null;
  setPrefill: (prefill: TriggerPrefill) => void;
}>()((set) => ({
  prefill: null,
  setPrefill: (prefill) => set({ prefill }),
}));

export const readTriggerPrefill = (rowId: string) => {
  const { prefill } = useTriggerPrefillStore.getState();
  return prefill?.rowId === rowId ? prefill : null;
};
