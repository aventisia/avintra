import { describe, expect, it } from "vitest";

import { blankVoiceWebhookSecret } from "../voice-webhook-secret.util";

describe("blankVoiceWebhookSecret", () => {
  it("blanks only the signing secret and leaves the source nodes alone", () => {
    const url = { key: "__TranscriptWebhookUrl__Voice", value: "https://example.com/hook" };
    const secret = { key: "__TranscriptWebhookSecret__Voice", value: "super-secret-signing-key" };
    const nodes = [{ id: "voice", data: { inputs: [url, secret] } }, { id: "start" }];

    expect(blankVoiceWebhookSecret(nodes)).toEqual([
      { id: "voice", data: { inputs: [url, { ...secret, value: "" }] } },
      { id: "start" },
    ]);
    expect(secret.value).toBe("super-secret-signing-key");
  });
});
