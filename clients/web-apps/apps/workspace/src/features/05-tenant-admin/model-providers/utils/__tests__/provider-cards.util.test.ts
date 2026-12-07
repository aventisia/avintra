import { ModelProviderEnum } from "@avplatform/ui/enums";
import { describe, expect, it } from "vitest";

import { VaultCredentialAppsEnum } from "@/features/02-configure/vault-credentials/enums/vault-credential-apps.enum";

import { type ModelProviderDefinition } from "../../constants/model-provider-definitions";
import { TenantModelProviderDto } from "../../dtos/model-provider-dto";
import { groupProviderCards } from "../provider-cards.util";

const definition = (value: ModelProviderEnum, label: string): ModelProviderDefinition => ({
  value,
  label,
  vaultCredentialType: VaultCredentialAppsEnum.OpenAI,
  description: "",
});

const definitions = [
  definition(ModelProviderEnum.OpenAI, "OpenAI"),
  definition(ModelProviderEnum.Anthropic, "Anthropic"),
  definition(ModelProviderEnum.Google, "Gemini"),
];

const config = (providerType: ModelProviderEnum, isDisabled: boolean): TenantModelProviderDto => ({
  providerType,
  enabledModelIds: [],
  isDisabled,
});

const labels = (entries: { provider: ModelProviderDefinition }[]) =>
  entries.map((entry) => entry.provider.label);

describe("groupProviderCards", () => {
  it("splits set-up providers from available ones and keeps the definitions' order", () => {
    const { configured, available } = groupProviderCards({
      definitions,
      configs: [config(ModelProviderEnum.Google, false), config(ModelProviderEnum.OpenAI, true)],
      search: "",
    });
    expect(labels(configured)).toEqual(["OpenAI", "Gemini"]);
    expect(labels(available)).toEqual(["Anthropic"]);
  });

  it("does not move a card when its provider is turned off", () => {
    const enabled = groupProviderCards({
      definitions,
      configs: [config(ModelProviderEnum.OpenAI, false), config(ModelProviderEnum.Google, false)],
      search: "",
    });
    const disabled = groupProviderCards({
      definitions,
      configs: [config(ModelProviderEnum.OpenAI, true), config(ModelProviderEnum.Google, false)],
      search: "",
    });
    expect(labels(disabled.configured)).toEqual(labels(enabled.configured));
  });

  it("filters both groups by provider name, ignoring case", () => {
    const { configured, available } = groupProviderCards({
      definitions,
      configs: [config(ModelProviderEnum.OpenAI, false)],
      search: "  anth ",
    });
    expect(configured).toEqual([]);
    expect(labels(available)).toEqual(["Anthropic"]);
  });
});
