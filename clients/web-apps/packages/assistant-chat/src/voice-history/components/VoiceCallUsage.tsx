import type { VoiceHistoryOverview } from "../voice-history.type";
import { VoiceHistorySection } from "./VoiceHistorySection";

const COUNT_CLASS = "py-2 pl-4 text-right tabular-nums";

const Counts = ({ inputTokens, outputTokens }: { inputTokens: number; outputTokens: number }) => (
  <>
    <td className={COUNT_CLASS}>{inputTokens.toLocaleString()}</td>
    <td className={COUNT_CLASS}>{outputTokens.toLocaleString()}</td>
    <td className={COUNT_CLASS}>{(inputTokens + outputTokens).toLocaleString()}</td>
  </>
);

/** The tokens the call's replies used, per model. */
export const VoiceCallUsage = ({ tokens }: { tokens: VoiceHistoryOverview["tokens"] }) => (
  <VoiceHistorySection title={tokens?.isPartial ? "Token usage (partial)" : "Token usage"}>
    {tokens ? (
      <div className="px-4 py-1">
        <table className="w-full text-body-sm text-ink">
          <thead>
            <tr className="border-b border-line text-xs text-muted-foreground">
              <th scope="col" className="py-2 text-left font-normal">
                Model
              </th>
              {["Input", "Output", "Total"].map((label) => (
                <th key={label} scope="col" className="py-2 pl-4 text-right font-normal">
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {tokens.models.map(({ model, ...counts }) => (
              <tr key={model}>
                <th scope="row" className="break-all py-2 text-left font-medium">
                  {model ?? "Model not recorded"}
                </th>
                <Counts {...counts} />
              </tr>
            ))}
            {tokens.models.length > 1 ? (
              <tr className="font-medium">
                <th scope="row" className="py-2 text-left font-medium">
                  All models
                </th>
                <Counts {...tokens} />
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    ) : (
      <p className="px-4 py-3 text-body-sm text-ink">Not recorded</p>
    )}
  </VoiceHistorySection>
);
