export type VoiceHistoryConfigSection = {
  title: string;
  rows: { label: string; value: string }[];
};

const toText = (value: unknown): string | null => {
  if (typeof value === "string" && value.trim()) return value.trim();
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return null;
};

const toOnOff = (value: unknown): string | null => {
  if (typeof value !== "boolean") return null;
  return value ? "On" : "Off";
};

const toYesNo = (value: unknown): string | null => {
  if (typeof value !== "boolean") return null;
  return value ? "Yes" : "No";
};

const toAvailable = (value: unknown): string | null => {
  if (typeof value !== "boolean") return null;
  return value ? "Available" : "Not available";
};

const formatModel = (model: unknown): string | null => {
  if (typeof model !== "object" || model === null) return null;
  const record = model as Record<string, unknown>;
  const provider = toText(record.provider);
  const name = toText(record.model);
  if (!provider && !name) return null;
  return [provider, name].filter(Boolean).join(" / ");
};

export const formatVoiceHistoryConfig = (
  config: Record<string, unknown> | null | undefined,
): VoiceHistoryConfigSection[] => {
  if (!config) return [];
  const sections: VoiceHistoryConfigSection[] = [];
  const push = (title: string, rows: { label: string; value: string }[]) => {
    const visible = rows.filter((row) => row.value.trim() !== "" && row.value !== "Not recorded");
    sections.push({ title, rows: visible.length > 0 ? visible : rows });
  };

  push("Session", [
    { label: "Agent", value: toText(config.agentName) ?? "Not recorded" },
    { label: "Engine", value: toText(config.engineMode) ?? "Not recorded" },
    { label: "First speaker", value: toText(config.firstSpeaker) ?? "Not recorded" },
    { label: "Introduction", value: toAvailable(config.hasIntroduction) ?? "Not recorded" },
  ]);

  push("Options", [
    {
      label: "Preemptive generation",
      value: toOnOff(config.preemptiveGeneration) ?? "Not recorded",
    },
    { label: "Recording", value: toOnOff(config.callRecording) ?? "Not recorded" },
    {
      label: "Consent required",
      value: toYesNo(config.callRecordingConsentRequired) ?? "Not recorded",
    },
    { label: "Noise cancellation", value: toText(config.noiseCancellation) ?? "Not recorded" },
  ]);

  push("Models", [
    { label: "LLM", value: formatModel(config.llm) ?? "Not recorded" },
    { label: "STT", value: formatModel(config.stt) ?? "Not recorded" },
    { label: "TTS", value: formatModel(config.tts) ?? "Not recorded" },
    { label: "Realtime", value: formatModel(config.realtime) ?? "Not recorded" },
  ]);

  const tools = Array.isArray(config.tools) ? config.tools : [];
  const shownTools = tools.slice(0, 8);
  push("Tools", [
    { label: "Tool count", value: tools.length ? String(tools.length) : "0" },
    ...shownTools.map((tool) => {
      const record = tool as Record<string, unknown>;
      const actions = Array.isArray(record.actions)
        ? (record.actions as Record<string, unknown>[])
            .map((action) => String(action.action ?? ""))
            .filter(Boolean)
            .join(", ")
        : "";
      return {
        label: record.tool === "builtin.run_python" ? "Run Python" : String(record.tool ?? "Tool"),
        value: actions || "No actions recorded",
      };
    }),
    ...(tools.length > shownTools.length
      ? [{ label: "More", value: `+${tools.length - shownTools.length} more` }]
      : []),
  ]);

  const kb = config.knowledgeBase as Record<string, unknown> | undefined;
  push("Knowledge", [
    {
      label: "Sources",
      value:
        Array.isArray(kb?.names) && kb.names.length
          ? (kb.names as string[]).join(", ")
          : "Not recorded",
    },
    { label: "Top K", value: toText(kb?.topK) ?? "Not recorded" },
  ]);

  const escalation = config.escalation as Record<string, unknown> | undefined;
  push("Escalation", [
    { label: "Enabled", value: toYesNo(escalation?.enabled) ?? "Not recorded" },
    { label: "Fallback", value: toText(escalation?.fallback) ?? "Not recorded" },
    {
      label: "Rules",
      value:
        Array.isArray(escalation?.rules) && (escalation.rules as unknown[]).length
          ? (escalation.rules as Record<string, unknown>[])
              .map((rule) => String(rule.label ?? rule.id ?? "Rule"))
              .join(", ")
          : "0",
    },
  ]);

  const analysis = config.analysis as Record<string, unknown> | null | undefined;
  if (analysis)
    push("Analysis", [
      { label: "Enabled", value: toYesNo(analysis.enabled) ?? "Not recorded" },
      { label: "Model", value: formatModel(analysis.model) ?? "Not recorded" },
    ]);

  return sections;
};
