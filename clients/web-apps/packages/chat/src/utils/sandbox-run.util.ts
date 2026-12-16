export const SANDBOX_TOOL_NAME = "run_python";
export const SKILL_SCRIPT_TOOL_NAME = "run_skill_script";

/** Whether a tool call runs code in the chat sandbox. */
export const isSandboxToolName = (toolName: string): boolean =>
  toolName === SANDBOX_TOOL_NAME || toolName === SKILL_SCRIPT_TOOL_NAME;

type SandboxReport = {
  stdout?: string;
  stderr?: string;
  exit_code?: number | null;
  files_saved_to_chat?: string[];
  files_not_saved?: { name: string; reason: string }[];
  notes?: string[];
};

export type SandboxRunView = { code: string | null; output: string | null };

const parseReport = (result: unknown): SandboxReport | null => {
  if (typeof result !== "string") return null;
  try {
    const parsed: unknown = JSON.parse(result);
    return parsed && typeof parsed === "object" ? (parsed as SandboxReport) : null;
  } catch {
    return null;
  }
};

/** Reads a code sandbox step into the program that ran and the text it printed. */
export const readSandboxRun = (args: unknown, result: unknown): SandboxRunView => {
  const code = (args as { code?: unknown } | null | undefined)?.code;
  const view: SandboxRunView = { code: typeof code === "string" ? code : null, output: null };
  if (result === undefined || result === null || result === "") return view;
  const report = parseReport(result);
  if (!report) return { ...view, output: String(result) };

  const sections = [
    report.stdout?.trimEnd(),
    report.stderr?.trim() ? `stderr:\n${report.stderr.trimEnd()}` : "",
    ...(report.notes ?? []),
    ...(report.files_not_saved ?? []).map((file) => `Not saved: ${file.name} (${file.reason})`),
    report.files_saved_to_chat?.length ? `Files: ${report.files_saved_to_chat.join(", ")}` : "",
    report.exit_code ? `Exit code ${report.exit_code}` : "",
  ].filter(Boolean);
  return { ...view, output: sections.join("\n") || "(no output)" };
};

/** The names of the files a code run saved to the chat. */
export const readSandboxFileNames = (result: unknown): string[] =>
  parseReport(result)?.files_saved_to_chat ?? [];

type SkillScriptArgs = {
  skill_name?: unknown;
  file_name?: unknown;
  inputs?: unknown;
  arguments?: unknown;
};

/** Reads a skill-script step into the skill and script it named. */
export const readSkillScriptRun = (args: unknown): string | null => {
  const {
    skill_name: skill,
    file_name: script,
    inputs,
    arguments: scriptArguments,
  } = (args ?? {}) as SkillScriptArgs;
  if (typeof skill !== "string" || !skill || typeof script !== "string" || !script) return null;

  const lines = [`Skill: ${skill}`, `Script: ${script}`];
  if (inputs && typeof inputs === "object" && Object.keys(inputs).length > 0)
    lines.push(`Inputs: ${JSON.stringify(inputs)}`);
  if (Array.isArray(scriptArguments) && scriptArguments.length > 0)
    lines.push(`Arguments: ${scriptArguments.map(String).join(" ")}`);
  return lines.join("\n");
};
