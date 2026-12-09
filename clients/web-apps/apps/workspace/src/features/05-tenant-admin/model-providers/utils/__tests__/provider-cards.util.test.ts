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
  definition(ModelProviderEnum.Aiml, "Aiml"),
  definition(ModelProviderEnum.Anthropic, "Anthropic"),
  definition(ModelProviderEnum.OpenAI, "OpenAI"),
  definition(ModelProviderEnum.Baseten, "Baseten"),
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
  it("lists popular providers most popular first and the rest in the definitions' order", () => {
    const { configured, popular, other } = groupProviderCards({
      definitions,
      configs: [],
      search: "",
    });
    expect(configured).toEqual([]);
    expect(labels(popular)).toEqual(["OpenAI", "Anthropic", "Gemini"]);
    expect(labels(other)).toEqual(["Aiml", "Baseten"]);
  });

  it("moves set-up providers, popular or not, into the configured group", () => {
    const { configured, popular, other } = groupProviderCards({
      definitions,
      configs: [config(ModelProviderEnum.Google, false), config(ModelProviderEnum.Baseten, true)],
      search: "",
    });
    expect(labels(configured)).toEqual(["Baseten", "Gemini"]);
    expect(labels(popular)).toEqual(["OpenAI", "Anthropic"]);
    expect(labels(other)).toEqual(["Aiml"]);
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

  it("filters every group by provider name, ignoring case", () => {
    const { configured, popular, other } = groupProviderCards({
      definitions,
      configs: [config(ModelProviderEnum.OpenAI, false)],
      search: "  T ",
    });
    expect(configured).toEqual([]);
    expect(labels(popular)).toEqual(["Anthropic"]);
    expect(labels(other)).toEqual(["Baseten"]);
  });
});
