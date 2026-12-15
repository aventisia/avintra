import { useCurrentFlowStore } from "@/stores/current-flow-store";

/** Node-based automation agents only; chat and voice agents have their own flow types. */
export const useIsAutomationAgent = (): boolean =>
  useCurrentFlowStore((state) => !state.isChatAgent && !state.isVoiceAgent);
