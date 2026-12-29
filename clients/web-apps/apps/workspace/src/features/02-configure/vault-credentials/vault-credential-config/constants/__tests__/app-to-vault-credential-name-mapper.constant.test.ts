import { describe, expect, it } from "vitest";

import { appToVaultCredentialNameMapper } from "../app-to-vault-credential-name-mapper.constant";
import {
  getDistinctVaultCredentialAppSelectOptions,
  getTenantVaultCredentialAppSelectOptions,
} from "../vault-credential-app-select-options.constant";

describe("appToVaultCredentialNameMapper", () => {
  it("prefills ElevenLabs with its curated name instead of the catalog fallback", () => {
    expect(appToVaultCredentialNameMapper["ElevenLabs"]).toBe("eleven_labs");
  });

  it("prefills model providers missing from the catalog", () => {
    expect(appToVaultCredentialNameMapper["Groq"]).toBe("groq_api_key");
    expect(appToVaultCredentialNameMapper["Bedrock"]).toBe("bedrock_aws_access_key");
    expect(appToVaultCredentialNameMapper["Mistral"]).toBe("mistral_api_key");
    expect(appToVaultCredentialNameMapper["OllamaCloud"]).toBe("ollama_cloud_api_key");
    expect(appToVaultCredentialNameMapper["Deepgram"]).toBe("deepgram_credentials");
  });

  it("keeps curated names for model providers that are also in the catalog", () => {
    expect(appToVaultCredentialNameMapper["OpenAI"]).toBe("openai_api_key");
    expect(appToVaultCredentialNameMapper["Anthropic"]).toBe("anthropic_api_key");
    expect(appToVaultCredentialNameMapper["GoogleGemini"]).toBe("google_gemini");
    expect(appToVaultCredentialNameMapper["OpenRouter"]).toBe("open_router");
  });

  it("prefills space-level types missing from the catalog", () => {
    expect(appToVaultCredentialNameMapper["AWS"]).toBe("aws_access_key");
    expect(appToVaultCredentialNameMapper["GeneralCredentials"]).toBe("general_credentials");
    expect(appToVaultCredentialNameMapper["AzureStorage"]).toBe("azure_storage");
    expect(appToVaultCredentialNameMapper["ConnectionString"]).toBe("connection_string");
    expect(appToVaultCredentialNameMapper["CustomApiTool"]).toBe("custom_api_tool");
  });

  it("generates catalog fallback names for catalog-only integrations", () => {
    expect(appToVaultCredentialNameMapper["Ably"]).toBe("ably_credentials");
    expect(appToVaultCredentialNameMapper["Slack"]).toBe("slack_credentials");
  });

  it("gives every offered credential type a non-empty default name", () => {
    const options = [
      ...getDistinctVaultCredentialAppSelectOptions(),
      ...getTenantVaultCredentialAppSelectOptions(),
    ];

    for (const option of options) {
      expect(appToVaultCredentialNameMapper[option.value], option.value).toBeTruthy();
    }
  });
});
