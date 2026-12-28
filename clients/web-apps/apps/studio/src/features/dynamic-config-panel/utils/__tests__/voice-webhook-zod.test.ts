// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import type { DCPFieldSchemaType } from "../../types/dcp-field-schema-type";
import { generateZodSchema, withVoiceAgentEngineRefinement } from "../generate-zod-schema";

const WEBHOOK_CONFIG: DCPFieldSchemaType[] = [
  {
    direction: "Input",
    type: "text",
    name: "__EngineMode__Voice",
    defaultValue: "",
  },
  {
    direction: "Input",
    type: "switch",
    name: "__TranscriptWebhookEnabled__Voice",
    defaultValue: false,
  },
  {
    direction: "Input",
    type: "text",
    name: "__TranscriptWebhookUrl__Voice",
    defaultValue: "",
  },
  {
    direction: "Input",
    type: "password",
    name: "__TranscriptWebhookSecret__Voice",
    defaultValue: "",
  },
];

const schema = withVoiceAgentEngineRefinement(generateZodSchema(WEBHOOK_CONFIG), WEBHOOK_CONFIG);

const parseWebhook = (values: Record<string, unknown>) => schema.safeParse(values);

describe("voice transcript webhook schema", () => {
  it("accepts an enabled webhook with an HTTPS URL and no signing secret", () => {
    const result = parseWebhook({
      __TranscriptWebhookEnabled__Voice: true,
      __TranscriptWebhookUrl__Voice: "https://example.com/hook",
      __TranscriptWebhookSecret__Voice: "",
    });

    expect(result.success).toBe(true);
  });

  it("accepts an enabled webhook with a 16+ character signing secret", () => {
    const result = parseWebhook({
      __TranscriptWebhookEnabled__Voice: true,
      __TranscriptWebhookUrl__Voice: "https://example.com/hook",
      __TranscriptWebhookSecret__Voice: "super-secret-signing-key",
    });

    expect(result.success).toBe(true);
  });

  it("rejects a signing secret shorter than 16 characters", () => {
    const result = parseWebhook({
      __TranscriptWebhookEnabled__Voice: true,
      __TranscriptWebhookUrl__Voice: "https://example.com/hook",
      __TranscriptWebhookSecret__Voice: "short-secret",
    });

    expect(result.success).toBe(false);
    expect(result.error?.issues).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          path: ["__TranscriptWebhookSecret__Voice"],
          message: "Signing secret must be at least 16 characters.",
        }),
      ]),
    );
  });

  it("rejects a signing secret shorter than 16 characters when the webhook is disabled", () => {
    const result = parseWebhook({
      __TranscriptWebhookEnabled__Voice: false,
      __TranscriptWebhookSecret__Voice: "short-secret",
    });

    expect(result.success).toBe(false);
    expect(result.error?.issues).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          path: ["__TranscriptWebhookSecret__Voice"],
          message: "Signing secret must be at least 16 characters.",
        }),
      ]),
    );
  });

  it("requires an HTTPS URL when enabled", () => {
    const result = parseWebhook({
      __TranscriptWebhookEnabled__Voice: true,
      __TranscriptWebhookUrl__Voice: "http://example.com/hook",
      __TranscriptWebhookSecret__Voice: "",
    });

    expect(result.success).toBe(false);
    expect(result.error?.issues).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          path: ["__TranscriptWebhookUrl__Voice"],
          message: expect.stringContaining("HTTPS"),
        }),
      ]),
    );
  });

  it("rejects an HTTPS URL containing userinfo", () => {
    const result = parseWebhook({
      __TranscriptWebhookEnabled__Voice: true,
      __TranscriptWebhookUrl__Voice: "https://user:pass@example.com/hook",
      __TranscriptWebhookSecret__Voice: "",
    });

    expect(result.success).toBe(false);
    expect(result.error?.issues).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          path: ["__TranscriptWebhookUrl__Voice"],
          message: expect.stringContaining("HTTPS"),
        }),
      ]),
    );
  });

  it("rejects a legacy credential-reference signing secret with a re-entry message", () => {
    const result = parseWebhook({
      __TranscriptWebhookEnabled__Voice: true,
      __TranscriptWebhookUrl__Voice: "https://example.com/hook",
      __TranscriptWebhookSecret__Voice: { credential_name: "Billing signer" },
    });

    expect(result.success).toBe(false);
    expect(result.error?.issues).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          path: ["__TranscriptWebhookSecret__Voice"],
          message: "Signing secret must be re-entered as plain text of at least 16 characters.",
        }),
      ]),
    );
  });

  it("defaults the secret to an empty string", () => {
    const result = parseWebhook({
      __TranscriptWebhookEnabled__Voice: false,
    });

    expect(result.success).toBe(true);
    if (result.success) {
      expect(result.data.__TranscriptWebhookSecret__Voice).toBe("");
    }
  });
});
