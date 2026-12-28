// @vitest-environment jsdom
import { useUserSessionStore } from "@avplatform/ui/stores";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AxiosError, AxiosHeaders } from "axios";
import { act } from "react";
import { Root, createRoot } from "react-dom/client";
import { FormProvider, type UseFormReturn, useForm } from "react-hook-form";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { listLanguages, listVoices } from "@/features/dynamic-config-panel/apis/voice-catalog.apis";
import type {
  LanguageInfoDto,
  VoiceInfoDto,
  VoicesResponseDto,
} from "@/features/dynamic-config-panel/dtos/voice-catalog.dto";
import { useDynamicConfigPanelStore } from "@/features/dynamic-config-panel/stores/dcp-store";
import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { ModelConfigField } from "../ModelConfigField";
import { VoiceConfigField, type VoiceConfigFieldProps } from "../VoiceConfigField";

vi.mock("@avplatform/ui", async () => {
  const React = await import("react");
  return {
    Switch: () => React.createElement("span"),
  };
});

vi.mock("@avplatform/ui/model-picker", async () => {
  const React = await import("react");
  return {
    ModelPicker: () => React.createElement("span"),
  };
});

vi.mock("@/utils/provider-brand-icons.util", () => ({
  getProviderBrandIcon: () => undefined,
}));

vi.mock("../VaultCredentialSelectField", async () => {
  const React = await import("react");
  return {
    VaultCredentialSelectField: ({ label }: { label?: string }) =>
      React.createElement("span", { "data-testid": "vault-credential" }, label),
  };
});

vi.mock("@/features/dynamic-config-panel/hooks/useFetchTenantEnabledModels.hook", () => ({
  useFetchTenantEnabledModels: () => ({
    data: {
      data: [
        { providerType: "OpenAI", modelId: "gpt-4o-mini-tts", capability: "Tts" },
        {
          providerType: "ElevenLabs",
          modelId: "eleven_multilingual_v2",
          capability: "Tts",
        },
      ],
    },
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  }),
}));

vi.mock("@avplatform/ui/form", async () => {
  const React = await import("react");
  const { useFormContext } = await import("react-hook-form");
  type Option = { label: string; value: string };
  return {
    FormControl: ({ children }: { children?: React.ReactNode }) =>
      React.createElement(React.Fragment, null, children),
    FormField: () => null,
    FormItem: ({ children }: { children?: React.ReactNode }) =>
      React.createElement(React.Fragment, null, children),
    FormLabelExt: () => null,
    FormMessage: () => null,
    InputField: () => null,
    SwitchField: () => null,
    SelectField: ({
      name,
      label,
      selectOptions,
      disabled,
      placeholder,
    }: {
      name: string;
      label?: string;
      selectOptions: Option[];
      disabled?: boolean;
      placeholder?: string;
    }) => {
      const { watch, setValue } = useFormContext();
      const value = (watch(name) as string | undefined) ?? "";
      return React.createElement(
        "label",
        null,
        label,
        React.createElement(
          "select",
          {
            "aria-label": label,
            name,
            value,
            disabled,
            onChange: (event: React.ChangeEvent<HTMLSelectElement>) =>
              setValue(name, event.target.value, { shouldDirty: true }),
          },
          [
            React.createElement("option", { key: "", value: "" }, placeholder ?? "Select"),
            ...selectOptions.map((option) =>
              React.createElement(
                "option",
                { key: option.value, value: option.value },
                option.label,
              ),
            ),
          ],
        ),
      );
    },
  };
});

vi.mock("@/react-toolkit/ui/searchable-select/SearchableSelectField", async () => {
  const React = await import("react");
  const { useFormContext } = await import("react-hook-form");
  type Option = { label: string; value: string };
  return {
    SearchableSelectField: ({
      name,
      label,
      selectOptions,
      disabled,
      placeholder,
      isLoading,
    }: {
      name: string;
      label?: string;
      selectOptions: Option[];
      disabled?: boolean;
      placeholder?: string;
      isLoading?: boolean;
    }) => {
      const { watch, setValue } = useFormContext();
      const value = (watch(name) as string | undefined) ?? "";
      return React.createElement(
        "select",
        {
          "aria-label": label,
          value,
          disabled,
          "data-loading": isLoading ? "true" : "false",
          "data-placeholder": placeholder,
          onChange: (event: React.ChangeEvent<HTMLSelectElement>) =>
            setValue(name, event.target.value, { shouldDirty: true }),
        },
        [
          React.createElement("option", { key: "", value: "" }, placeholder ?? "Select"),
          ...selectOptions.map((option) =>
            React.createElement("option", { key: option.value, value: option.value }, option.label),
          ),
        ],
      );
    },
  };
});

vi.mock("@/components/Slider/SliderField", async () => {
  const React = await import("react");
  return {
    SliderField: ({ label }: { label?: string }) =>
      React.createElement("span", { "data-testid": "slider" }, label),
  };
});

vi.mock("@avplatform/ui/buttons", async () => {
  const React = await import("react");
  return {
    Button: ({
      children,
      onClick,
      disabled,
    }: {
      children?: React.ReactNode;
      onClick?: () => void;
      disabled?: boolean;
    }) => React.createElement("button", { type: "button", onClick, disabled }, children),
    buttonVariants: () => "",
  };
});

vi.mock("@avplatform/ui/lib", () => ({
  cn: (...values: unknown[]) => values.filter(Boolean).join(" "),
}));

vi.mock("@avplatform/ui/popover", async () => {
  const React = await import("react");
  return {
    Popover: ({ children }: { children?: React.ReactNode }) =>
      React.createElement(React.Fragment, null, children),
    PopoverTrigger: ({ children }: { children?: React.ReactNode }) =>
      React.createElement("button", { type: "button" }, children),
    PopoverContent: ({ children }: { children?: React.ReactNode }) =>
      React.createElement("div", null, children),
  };
});

vi.mock("@phosphor-icons/react", async () => {
  const React = await import("react");
  const Icon = () => React.createElement("span");
  return { PlayIcon: Icon, SlidersHorizontalIcon: Icon, StopIcon: Icon };
});

vi.mock("@/features/dynamic-config-panel/hooks/useVoicePreview.hook", () => ({
  useVoicePreview: () => ({
    isSupported: true,
    canPreview: false,
    isPreviewing: false,
    error: null,
    playPreview: vi.fn(),
    stopPreview: vi.fn(),
  }),
}));

vi.mock("@/features/dynamic-config-panel/apis/voice-catalog.apis", () => ({
  listLanguages: vi.fn(),
  listVoices: vi.fn(),
}));

const languagesResponse = (languages: LanguageInfoDto[]) => ({
  provider: "provider",
  model: "model",
  capability: "tts" as const,
  languages,
  count: languages.length,
});

const voicesResponse = (
  voices: VoiceInfoDto[],
  capability: "tts" | "realtime" = "tts",
): VoicesResponseDto => ({
  provider: "provider",
  model: "model",
  capability,
  voices,
  count: voices.length,
});

const axiosFailure = (status: number, detail: string) => {
  const headers = new AxiosHeaders();
  return new AxiosError("request failed", undefined, { headers }, undefined, {
    status,
    statusText: "",
    headers,
    config: { headers },
    data: { detail },
  } as never);
};

let container: HTMLDivElement;
let root: Root;
let client: QueryClient;
let formRef: UseFormReturn<Record<string, unknown>> | undefined;

const Harness = ({
  initialValues,
  ...fieldProps
}: { initialValues: Record<string, unknown> } & VoiceConfigFieldProps) => {
  const form = useForm<Record<string, unknown>>({ defaultValues: initialValues });
  formRef = form;
  return (
    <FormProvider {...form}>
      <QueryClientProvider client={client}>
        <VoiceConfigField {...fieldProps} />
      </QueryClientProvider>
    </FormProvider>
  );
};

const renderHarness = (
  initialValues: Record<string, unknown>,
  fieldProps: VoiceConfigFieldProps,
) => {
  act(() => {
    root.render(<Harness initialValues={initialValues} {...fieldProps} />);
  });
};

const waitFor = async (predicate: () => boolean) => {
  for (let attempt = 0; attempt < 30; attempt += 1) {
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    if (predicate()) return;
  }
  throw new Error(`Timed out waiting for UI: ${container.textContent}`);
};

const setField = (name: string, value: unknown) => {
  act(() => {
    formRef?.setValue(name, value, { shouldDirty: true });
  });
};

const buttonByText = (text: string) =>
  Array.from(container.querySelectorAll("button")).find(
    (button) => button.textContent?.trim() === text,
  );

const TTS_FIELD_PROPS: VoiceConfigFieldProps = {
  name: "__VoiceConfig__TextToSpeech",
  providerPath: "__ModelConfig__TextToSpeech.provider",
  modelPath: "__ModelConfig__TextToSpeech.model",
  credentialPath: "__ModelConfig__TextToSpeech.credential_name",
  capability: "tts",
};

const REALTIME_FIELD_PROPS: VoiceConfigFieldProps = {
  name: "__VoiceConfig__TextToSpeech",
  providerPath: "__ModelConfig__RealtimeVoice.provider",
  modelPath: "__ModelConfig__RealtimeVoice.model",
  credentialPath: "__ModelConfig__RealtimeVoice.credential_name",
  capability: "realtime",
};

const baseValues = (overrides: Record<string, unknown> = {}) => ({
  "__ModelConfig__TextToSpeech.provider": "openai",
  "__ModelConfig__TextToSpeech.model": "gpt-4o-mini-tts",
  "__ModelConfig__TextToSpeech.credential_name": "",
  "__VoiceConfig__TextToSpeech.language": "",
  "__VoiceConfig__TextToSpeech.voice": "",
  "__VoiceConfig__TextToSpeech.speed": 1,
  ...overrides,
});

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  formRef = undefined;
  vi.mocked(listLanguages).mockReset();
  vi.mocked(listVoices).mockReset();
  useUserSessionStore.setState({ userSession: { tenantId: "tenant-1" } as never });
  useCurrentFlowStore.setState({
    currentFlow: { spaceId: "space-1", isPublished: false } as never,
  });
  useDynamicConfigPanelStore.setState({
    nodeData: { name: "CreateVoiceAIAgent" } as never,
  });
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
  client.clear();
  useDynamicConfigPanelStore.setState({ nodeData: undefined });
});

describe("VoiceConfigField inline editor", () => {
  it("loads languages, shows loading and empty states, and gates voices behind a selected language", async () => {
    let resolveLanguages: ((value: ReturnType<typeof languagesResponse>) => void) | undefined;
    vi.mocked(listLanguages).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveLanguages = resolve;
        }),
    );
    vi.mocked(listVoices).mockResolvedValue(
      voicesResponse([{ id: "alloy", name: "Alloy", sample: null }]),
    );

    renderHarness(baseValues(), TTS_FIELD_PROPS);

    expect(container.textContent).toContain("Loading languages…");
    expect(listVoices).not.toHaveBeenCalled();

    act(() => {
      resolveLanguages?.(
        languagesResponse([
          { id: "en", name: "English" },
          { id: "fr", name: "French" },
        ]),
      );
    });
    await waitFor(() => Boolean(container.querySelector('select[aria-label="Language"]')));

    const voiceSelect = container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement;
    expect(voiceSelect.disabled).toBe(true);
    expect(container.textContent).toContain("Pick a language to load its voices.");
    expect(listVoices).not.toHaveBeenCalled();

    setField("__VoiceConfig__TextToSpeech.language", "en");
    await waitFor(() => vi.mocked(listVoices).mock.calls.length > 0);

    expect(listVoices).toHaveBeenCalledWith(
      expect.objectContaining({ language: "en", credential_name: undefined }),
    );
    await waitFor(
      () =>
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
          ?.disabled,
    );
    expect(
      Array.from(
        (container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement).options,
      ).map((option) => option.value),
    ).toEqual(["", "alloy"]);
  });

  it("loads ElevenLabs languages and voices and disables selection with No voices available when the language has none", async () => {
    vi.mocked(listLanguages).mockResolvedValue(
      languagesResponse([
        { id: "en", name: "English" },
        { id: "ja", name: "Japanese" },
      ]),
    );
    vi.mocked(listVoices).mockImplementation(async (query) =>
      voicesResponse(
        query.language === "en"
          ? [{ id: "eleven-en-voice", name: "ElevenLabs English", sample: null }]
          : [],
      ),
    );

    renderHarness(
      baseValues({
        "__ModelConfig__TextToSpeech.provider": "elevenlabs",
        "__ModelConfig__TextToSpeech.model": "eleven_v3",
      }),
      TTS_FIELD_PROPS,
    );
    await waitFor(() => Boolean(container.querySelector('select[aria-label="Language"]')));
    expect(listLanguages).toHaveBeenCalledWith(
      expect.objectContaining({
        provider: "elevenlabs",
        model: "eleven_v3",
        capability: "tts",
      }),
    );
    expect(listVoices).not.toHaveBeenCalled();

    setField("__VoiceConfig__TextToSpeech.language", "en");
    await waitFor(
      () =>
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
          ?.disabled,
    );
    expect(listVoices).toHaveBeenLastCalledWith(
      expect.objectContaining({
        provider: "elevenlabs",
        model: "eleven_v3",
        language: "en",
      }),
    );
    const englishVoiceSelect = container.querySelector(
      'select[aria-label="Voice"]',
    ) as HTMLSelectElement;
    expect(Array.from(englishVoiceSelect.options).map((option) => option.value)).toEqual([
      "",
      "eleven-en-voice",
    ]);
    setField("__VoiceConfig__TextToSpeech.voice", "eleven-en-voice");
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.voice")).toBe("eleven-en-voice");

    setField("__VoiceConfig__TextToSpeech.language", "ja");
    await waitFor(() =>
      Boolean(container.textContent?.includes("No voices are offered for this language.")),
    );
    const emptyVoiceSelect = container.querySelector(
      'select[aria-label="Voice"]',
    ) as HTMLSelectElement;
    expect(emptyVoiceSelect.disabled).toBe(true);
    expect(emptyVoiceSelect.getAttribute("data-placeholder")).toBe("No voices available");
    expect(Array.from(emptyVoiceSelect.options).map((option) => option.value)).toEqual([""]);
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.voice")).toBe("");
    expect(listVoices).toHaveBeenLastCalledWith(
      expect.objectContaining({ provider: "elevenlabs", language: "ja" }),
    );

    setField("__VoiceConfig__TextToSpeech.language", "en");
    await waitFor(
      () =>
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
          ?.disabled,
    );
    setField("__VoiceConfig__TextToSpeech.voice", "eleven-en-voice");
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.voice")).toBe("eleven-en-voice");
  });

  it("shows credential errors with Retry and a distinct empty-language state", async () => {
    vi.mocked(listLanguages)
      .mockRejectedValueOnce(axiosFailure(400, "No valid credentials found."))
      .mockResolvedValueOnce(languagesResponse([]));
    vi.mocked(listVoices).mockResolvedValue(voicesResponse([]));

    renderHarness(baseValues(), TTS_FIELD_PROPS);
    await waitFor(() =>
      Boolean(
        container.querySelector('[role="alert"]')?.textContent?.includes("Credential error:"),
      ),
    );
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(
      "No valid credentials found.",
    );
    expect(listVoices).not.toHaveBeenCalled();

    await act(async () => {
      buttonByText("Retry")?.click();
    });
    await waitFor(() =>
      Boolean(container.textContent?.includes("No languages are offered for this model.")),
    );
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(listVoices).not.toHaveBeenCalled();
  });

  it("keeps valid saved values and applies the shared provider, credential, language, and model reset rules", async () => {
    vi.mocked(listLanguages).mockResolvedValue(
      languagesResponse([
        { id: "en", name: "English" },
        { id: "fr", name: "French" },
      ]),
    );
    vi.mocked(listVoices).mockImplementation(async (query) =>
      voicesResponse(
        query.model === "model-b"
          ? [{ id: "shimmer", name: "Shimmer", sample: null }]
          : [{ id: "alloy", name: "Alloy", sample: null }],
      ),
    );

    renderHarness(
      baseValues({
        "__ModelConfig__TextToSpeech.provider": "elevenlabs",
        "__ModelConfig__TextToSpeech.model": "eleven_multilingual_v2",
        "__VoiceConfig__TextToSpeech.language": "en",
        "__VoiceConfig__TextToSpeech.voice": "alloy",
      }),
      TTS_FIELD_PROPS,
    );
    await waitFor(
      () =>
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
          ?.disabled,
    );
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.language")).toBe("en");
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.voice")).toBe("alloy");
    expect(container.textContent).not.toContain("no longer offered");

    setField("__ModelConfig__TextToSpeech.provider", "openai");
    await waitFor(() =>
      Boolean(
        container.textContent?.includes(
          "The language and voice were cleared because the provider changed.",
        ),
      ),
    );
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.language")).toBe("");
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.voice")).toBe("");

    await waitFor(() => Boolean(container.querySelector('select[aria-label="Language"]')));
    setField("__VoiceConfig__TextToSpeech.language", "en");
    await waitFor(
      () =>
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
          ?.disabled,
    );
    setField("__VoiceConfig__TextToSpeech.voice", "alloy");

    setField("__ModelConfig__TextToSpeech.credential_name", "byok-key");
    await waitFor(() =>
      Boolean(
        container.textContent?.includes(
          "The language and voice were cleared because the credential changed.",
        ),
      ),
    );
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.language")).toBe("");
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.voice")).toBe("");

    await waitFor(() => Boolean(container.querySelector('select[aria-label="Language"]')));
    setField("__VoiceConfig__TextToSpeech.language", "en");
    await waitFor(
      () =>
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
          ?.disabled,
    );
    setField("__VoiceConfig__TextToSpeech.voice", "alloy");

    setField("__VoiceConfig__TextToSpeech.language", "fr");
    await waitFor(() =>
      Boolean(
        container.textContent?.includes("The voice was cleared because the language changed."),
      ),
    );
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.language")).toBe("fr");
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.voice")).toBe("");
    await waitFor(
      () =>
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
          ?.disabled,
    );
    setField("__VoiceConfig__TextToSpeech.voice", "alloy");

    setField("__ModelConfig__TextToSpeech.model", "model-b");
    await waitFor(() =>
      Boolean(container.textContent?.includes("The voice was cleared because the model changed.")),
    );
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.language")).toBe("fr");
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.voice")).toBe("");
  });

  it("clears an invalid saved selection on load with a visible no-longer-offered note", async () => {
    vi.mocked(listLanguages).mockResolvedValue(languagesResponse([{ id: "en", name: "English" }]));
    vi.mocked(listVoices).mockResolvedValue(
      voicesResponse([{ id: "alloy", name: "Alloy", sample: null }]),
    );

    renderHarness(
      baseValues({
        "__VoiceConfig__TextToSpeech.language": "en",
        "__VoiceConfig__TextToSpeech.voice": "missing",
      }),
      TTS_FIELD_PROPS,
    );
    await waitFor(() =>
      Boolean(container.textContent?.includes("The voice is no longer offered for this language.")),
    );
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.language")).toBe("en");
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.voice")).toBe("");
  });

  it("keeps a saved static Gemini language and lowercase voice in the inline editor", async () => {
    vi.mocked(listLanguages).mockResolvedValue(languagesResponse([{ id: "en", name: "English" }]));
    vi.mocked(listVoices).mockResolvedValue(
      voicesResponse([{ id: "puck", name: "Puck", sample: null }]),
    );

    renderHarness(
      baseValues({
        "__ModelConfig__TextToSpeech.provider": "googlegemini",
        "__ModelConfig__TextToSpeech.model": "gemini-2.5-flash-preview-tts",
        "__VoiceConfig__TextToSpeech.language": "en",
        "__VoiceConfig__TextToSpeech.voice": "puck",
      }),
      TTS_FIELD_PROPS,
    );

    await waitFor(
      () =>
        formRef?.getValues("__VoiceConfig__TextToSpeech.language") === "en" &&
        formRef?.getValues("__VoiceConfig__TextToSpeech.voice") === "puck",
    );
    await waitFor(
      () =>
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
          ?.disabled,
    );
    expect(listVoices).toHaveBeenCalledWith(
      expect.objectContaining({
        provider: "googlegemini",
        language: "en",
      }),
    );
    expect(container.textContent).not.toContain("no longer offered");
    expect(container.textContent).not.toContain("cleared");
  });

  it("prompts for a realtime credential and only loads voices after a language is selected", async () => {
    vi.mocked(listLanguages).mockResolvedValue(languagesResponse([{ id: "en", name: "English" }]));
    vi.mocked(listVoices).mockResolvedValue(
      voicesResponse([{ id: "marin", name: "Marin", sample: null }], "realtime"),
    );

    renderHarness(
      {
        "__ModelConfig__RealtimeVoice.provider": "openai",
        "__ModelConfig__RealtimeVoice.model": "gpt-realtime",
        "__ModelConfig__RealtimeVoice.credential_name": "",
        "__VoiceConfig__TextToSpeech.language": "",
        "__VoiceConfig__TextToSpeech.voice": "",
        "__VoiceConfig__TextToSpeech.speed": 1,
      },
      REALTIME_FIELD_PROPS,
    );

    expect(container.textContent).toContain(
      "Pick the credential this model uses to load its account voices.",
    );
    expect(listLanguages).not.toHaveBeenCalled();
    expect(listVoices).not.toHaveBeenCalled();

    setField("__ModelConfig__RealtimeVoice.credential_name", "realtime-key");
    await waitFor(() => Boolean(container.querySelector('select[aria-label="Language"]')));

    expect(listLanguages).toHaveBeenCalledWith(
      expect.objectContaining({ capability: "realtime", credential_name: "realtime-key" }),
    );
    expect(listVoices).not.toHaveBeenCalled();

    setField("__VoiceConfig__TextToSpeech.language", "en");
    await waitFor(() =>
      Boolean(
        container.querySelector('select[aria-label="Voice"]') &&
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement).disabled,
      ),
    );

    expect(listVoices).toHaveBeenCalledWith(
      expect.objectContaining({
        capability: "realtime",
        credential_name: "realtime-key",
        language: "en",
      }),
    );
  });

  it("preserves saved values through a voice error, shows Retry, and loads on retry", async () => {
    vi.mocked(listLanguages).mockResolvedValue(languagesResponse([{ id: "en", name: "English" }]));
    vi.mocked(listVoices)
      .mockRejectedValueOnce(
        axiosFailure(429, "The OpenAI voice catalog rate limit was reached. Try again later."),
      )
      .mockResolvedValueOnce(
        voicesResponse([{ id: "marin", name: "Marin", sample: null }], "realtime"),
      );

    renderHarness(
      {
        "__ModelConfig__RealtimeVoice.provider": "openai",
        "__ModelConfig__RealtimeVoice.model": "gpt-realtime",
        "__ModelConfig__RealtimeVoice.credential_name": "realtime-key",
        "__VoiceConfig__TextToSpeech.language": "en",
        "__VoiceConfig__TextToSpeech.voice": "marin",
        "__VoiceConfig__TextToSpeech.speed": 1,
      },
      REALTIME_FIELD_PROPS,
    );
    await waitFor(() =>
      Boolean(container.querySelector('[role="alert"]')?.textContent?.includes("Rate limit:")),
    );

    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.language")).toBe("en");
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.voice")).toBe("marin");
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(
      "The OpenAI voice catalog rate limit was reached. Try again later.",
    );

    await act(async () => {
      buttonByText("Retry")?.click();
    });
    await waitFor(
      () =>
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
          ?.disabled,
    );
    expect(listVoices).toHaveBeenCalledTimes(2);
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(formRef?.getValues("__VoiceConfig__TextToSpeech.voice")).toBe("marin");
  });
});

describe("ModelConfigField provider change with inline voice editor", () => {
  const ModelHarness = ({ initialValues }: { initialValues: Record<string, unknown> }) => {
    const form = useForm<Record<string, unknown>>({ defaultValues: initialValues });
    formRef = form;
    return (
      <FormProvider {...form}>
        <QueryClientProvider client={client}>
          <ModelConfigField name="__ModelConfig__TextToSpeech" specialty="tts" hideGroup hideByok />
        </QueryClientProvider>
      </FormProvider>
    );
  };

  it("keeps the provider-change cleared note after ModelConfigField clears model and credential", async () => {
    vi.mocked(listLanguages).mockResolvedValue(
      languagesResponse([{ id: "en-US", name: "English (US)" }]),
    );
    vi.mocked(listVoices).mockResolvedValue(
      voicesResponse([{ id: "alloy", name: "Alloy", sample: null }]),
    );

    act(() => {
      root.render(
        <ModelHarness
          initialValues={{
            "__ModelConfig__TextToSpeech.provider": "openai",
            "__ModelConfig__TextToSpeech.model": "gpt-4o-mini-tts",
            "__ModelConfig__TextToSpeech.credential_name": "byok-key",
            "__VoiceConfig__TextToSpeech.language": "en-US",
            "__VoiceConfig__TextToSpeech.voice": "alloy",
            "__VoiceConfig__TextToSpeech.speed": 1,
          }}
        />,
      );
    });

    await waitFor(() =>
      Boolean(
        container.querySelector('select[aria-label="Model provider"]') &&
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
          ?.disabled,
      ),
    );

    const providerSelect = container.querySelector(
      'select[aria-label="Model provider"]',
    ) as HTMLSelectElement;
    act(() => {
      providerSelect.value = "elevenlabs";
      providerSelect.dispatchEvent(new Event("change", { bubbles: true }));
    });

    await waitFor(
      () =>
        formRef?.getValues("__ModelConfig__TextToSpeech.model") === "" &&
        formRef?.getValues("__ModelConfig__TextToSpeech.credential_name") === "" &&
        formRef?.getValues("__VoiceConfig__TextToSpeech.language") === "" &&
        formRef?.getValues("__VoiceConfig__TextToSpeech.voice") === "",
    );
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    expect(container.textContent).toContain(
      "The language and voice were cleared because the provider changed.",
    );
  });
});
