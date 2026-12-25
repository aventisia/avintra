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
import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { VoiceOutputFields } from "../VoiceOutputFields";

vi.mock("@avplatform/ui/form", async () => {
  const React = await import("react");
  const { useFormContext } = await import("react-hook-form");
  type Option = { label: string; value: string };
  return {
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

vi.mock("../VoicePickerField", async () => {
  const React = await import("react");
  const { useFormContext } = await import("react-hook-form");
  type Voice = { label: string; value: string };
  return {
    VoicePickerField: ({
      name,
      voices,
      disabled,
      placeholder,
    }: {
      name: string;
      voices: Voice[];
      disabled?: boolean;
      placeholder?: string;
    }) => {
      const { watch, setValue } = useFormContext();
      const value = (watch(name) as string | undefined) ?? "";
      return React.createElement(
        "select",
        {
          "aria-label": "Voice",
          value,
          disabled,
          "data-placeholder": placeholder,
          onChange: (event: React.ChangeEvent<HTMLSelectElement>) =>
            setValue(name, event.target.value, { shouldDirty: true }),
        },
        [
          React.createElement("option", { key: "", value: "" }, placeholder ?? "Pick a voice"),
          ...voices.map((voice) =>
            React.createElement("option", { key: voice.value, value: voice.value }, voice.label),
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

vi.mock("@/features/dynamic-config-panel", async () => {
  const [
    { useFetchTenantEnabledModels },
    { useVoiceCatalog },
    { VoiceCatalogErrorAlert, VoiceCatalogStatusMessage },
    { useVoiceSelectionReset },
  ] = await Promise.all([
    import("@/features/dynamic-config-panel/hooks/useFetchTenantEnabledModels.hook"),
    import("@/features/dynamic-config-panel/hooks/useVoiceCatalog.hook"),
    import("@/features/dynamic-config-panel/components/fields-for-form/VoiceCatalogFeedback"),
    import("@/features/dynamic-config-panel/hooks/useVoiceSelectionReset.hook"),
  ]);
  return {
    useFetchTenantEnabledModels,
    useVoiceCatalog,
    VoiceCatalogErrorAlert,
    VoiceCatalogStatusMessage,
    useVoiceSelectionReset,
  };
});

vi.mock("@/features/dynamic-config-panel/hooks/useFetchTenantEnabledModels.hook", () => ({
  useFetchTenantEnabledModels: () => ({
    data: { data: [{ modelId: "enabled-model" }] },
    isSuccess: true,
  }),
}));

vi.mock("@/features/dynamic-config-panel/apis/voice-catalog.apis", () => ({
  listLanguages: vi.fn(),
  listVoices: vi.fn(),
}));

type Mode = "pipeline" | "realtime";

const PATHS: Record<
  Mode,
  {
    provider: string;
    model: string;
    credential: string;
    language: string;
    voice: string;
    speed: string;
  }
> = {
  pipeline: {
    provider: "__ModelConfig__TextToSpeech.provider",
    model: "__ModelConfig__TextToSpeech.model",
    credential: "__ModelConfig__TextToSpeech.credential_name",
    language: "__VoiceConfig__PipelineVoice.language",
    voice: "__VoiceConfig__PipelineVoice.voice",
    speed: "__VoiceConfig__PipelineVoice.speed",
  },
  realtime: {
    provider: "__ModelConfig__RealtimeVoice.provider",
    model: "__ModelConfig__RealtimeVoice.model",
    credential: "__ModelConfig__RealtimeVoice.credential_name",
    language: "__VoiceConfig__RealtimeVoice.language",
    voice: "__VoiceConfig__RealtimeVoice.voice",
    speed: "__VoiceConfig__RealtimeVoice.speed",
  },
};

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
  mode,
  initialValues,
}: {
  mode: Mode;
  initialValues: Record<string, unknown>;
}) => {
  const form = useForm<Record<string, unknown>>({ defaultValues: initialValues });
  formRef = form;
  const paths = PATHS[mode];
  const provider = form.watch(paths.provider) as string | undefined;
  const model = form.watch(paths.model) as string | undefined;
  const credential = form.watch(paths.credential) as string | undefined;

  return (
    <FormProvider {...form}>
      <QueryClientProvider client={client}>
        <VoiceOutputFields
          mode={mode}
          provider={provider}
          model={model}
          capability={mode === "pipeline" ? "tts" : "realtime"}
          credentialName={credential}
          showPreview={false}
          emptyMessage={
            mode === "pipeline"
              ? "Pick a text-to-speech model above to see its voices."
              : "Pick a supported realtime model above to see its voices."
          }
        />
      </QueryClientProvider>
    </FormProvider>
  );
};

const renderHarness = (mode: Mode, initialValues: Record<string, unknown>) => {
  act(() => {
    root.render(<Harness mode={mode} initialValues={initialValues} />);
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

const baseValues = (mode: Mode, overrides: Record<string, unknown> = {}) => {
  const paths = PATHS[mode];
  return {
    [paths.provider]: "openai",
    [paths.model]: mode === "pipeline" ? "gpt-4o-mini-tts" : "gpt-realtime",
    [paths.credential]: mode === "pipeline" ? "" : "realtime-key",
    [paths.language]: "",
    [paths.voice]: "",
    [paths.speed]: 1,
    ...overrides,
  };
};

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
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
  client.clear();
});

describe("VoiceOutputFields catalog gating and states", () => {
  it("shows a languages loading state, then gates voices behind a selected language in Pipeline", async () => {
    let resolveLanguages: ((value: ReturnType<typeof languagesResponse>) => void) | undefined;
    vi.mocked(listLanguages).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveLanguages = resolve;
        }),
    );
    let resolveVoices: ((value: VoicesResponseDto) => void) | undefined;
    vi.mocked(listVoices).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveVoices = resolve;
        }),
    );

    renderHarness(
      "pipeline",
      baseValues("pipeline", { "__ModelConfig__TextToSpeech.credential_name": "byok-key" }),
    );

    expect(container.textContent).toContain("Loading languages…");
    expect(container.querySelector('select[aria-label="Voice"]')).toBeNull();
    expect(listLanguages).toHaveBeenCalledWith(
      expect.objectContaining({ credential_name: "byok-key" }),
    );
    expect(listVoices).not.toHaveBeenCalled();

    act(() => {
      resolveLanguages?.(
        languagesResponse([
          { id: "en-US", name: "English (US)" },
          { id: "fr-FR", name: "French (FR)" },
        ]),
      );
    });
    await waitFor(() => Boolean(container.querySelector('select[aria-label="Voice language"]')));

    const languageSelect = container.querySelector(
      'select[aria-label="Voice language"]',
    ) as HTMLSelectElement;
    expect(Array.from(languageSelect.options).map((option) => option.value)).toEqual([
      "",
      "en-US",
      "fr-FR",
    ]);
    const voiceSelect = container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement;
    expect(voiceSelect.disabled).toBe(true);
    expect(container.textContent).toContain("Pick a language to see its voices.");
    expect(listVoices).not.toHaveBeenCalled();

    setField("__VoiceConfig__PipelineVoice.language", "fr-FR");
    await waitFor(() => Boolean(container.textContent?.includes("Loading voices…")));
    expect(listVoices).toHaveBeenCalledWith(
      expect.objectContaining({ language: "fr-FR", credential_name: "byok-key" }),
    );
    expect(container.querySelector('select[aria-label="Voice"]')?.hasAttribute("disabled")).toBe(
      true,
    );

    act(() => {
      resolveVoices?.(voicesResponse([{ id: "Amelie", name: "Amelie", sample: null }]));
    });
    await waitFor(
      () =>
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
          ?.disabled,
    );

    const enabledVoiceSelect = container.querySelector(
      'select[aria-label="Voice"]',
    ) as HTMLSelectElement;
    expect(Array.from(enabledVoiceSelect.options).map((option) => option.value)).toEqual([
      "",
      "Amelie",
    ]);
    expect(enabledVoiceSelect.textContent).not.toContain("English");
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
      "pipeline",
      baseValues("pipeline", {
        "__ModelConfig__TextToSpeech.provider": "elevenlabs",
        "__ModelConfig__TextToSpeech.model": "eleven_v3",
      }),
    );
    await waitFor(() => Boolean(container.querySelector('select[aria-label="Voice language"]')));
    expect(listLanguages).toHaveBeenCalledWith(
      expect.objectContaining({
        provider: "elevenlabs",
        model: "eleven_v3",
        capability: "tts",
      }),
    );
    expect(listVoices).not.toHaveBeenCalled();

    setField("__VoiceConfig__PipelineVoice.language", "en");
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
    setField("__VoiceConfig__PipelineVoice.voice", "eleven-en-voice");
    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.voice")).toBe("eleven-en-voice");

    setField("__VoiceConfig__PipelineVoice.language", "ja");
    await waitFor(() =>
      Boolean(container.textContent?.includes("No voices are offered for this language.")),
    );
    const emptyVoiceSelect = container.querySelector(
      'select[aria-label="Voice"]',
    ) as HTMLSelectElement;
    expect(emptyVoiceSelect.disabled).toBe(true);
    expect(emptyVoiceSelect.getAttribute("data-placeholder")).toBe("No voices available");
    expect(Array.from(emptyVoiceSelect.options).map((option) => option.value)).toEqual([""]);
    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.voice")).toBe("");
    expect(listVoices).toHaveBeenLastCalledWith(
      expect.objectContaining({ provider: "elevenlabs", language: "ja" }),
    );

    setField("__VoiceConfig__PipelineVoice.language", "en");
    await waitFor(
      () =>
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
          ?.disabled,
    );
    setField("__VoiceConfig__PipelineVoice.voice", "eleven-en-voice");
    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.voice")).toBe("eleven-en-voice");
  });

  it("prompts for a realtime credential before requesting any catalog", async () => {
    vi.mocked(listLanguages).mockResolvedValue(languagesResponse([{ id: "en", name: "English" }]));

    renderHarness(
      "realtime",
      baseValues("realtime", { "__ModelConfig__RealtimeVoice.credential_name": "" }),
    );

    expect(container.textContent).toContain(
      "Pick the credential this model uses to load its account voices.",
    );
    expect(listLanguages).not.toHaveBeenCalled();
    expect(listVoices).not.toHaveBeenCalled();

    setField("__ModelConfig__RealtimeVoice.credential_name", "realtime-key");
    await waitFor(() => vi.mocked(listLanguages).mock.calls.length > 0);

    expect(listLanguages).toHaveBeenCalledWith(
      expect.objectContaining({
        provider: "openai",
        model: "gpt-realtime",
        capability: "realtime",
        credential_name: "realtime-key",
      }),
    );
    expect(listVoices).not.toHaveBeenCalled();
  });

  it("keeps a saved language and voice while the loaded catalog still offers both", async () => {
    vi.mocked(listLanguages).mockResolvedValue(
      languagesResponse([
        { id: "en", name: "English" },
        { id: "fr", name: "French" },
      ]),
    );
    vi.mocked(listVoices).mockResolvedValue(
      voicesResponse([
        { id: "voice-1", name: "Voice One", sample: null },
        { id: "voice-2", name: "Voice Two", sample: null },
      ]),
    );

    renderHarness(
      "pipeline",
      baseValues("pipeline", {
        "__ModelConfig__TextToSpeech.provider": "elevenlabs",
        "__ModelConfig__TextToSpeech.model": "eleven_multilingual_v2",
        "__VoiceConfig__PipelineVoice.language": "en",
        "__VoiceConfig__PipelineVoice.voice": "voice-1",
      }),
    );
    await waitFor(
      () =>
        Boolean(
          (container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
            ?.options.length,
        ) && vi.mocked(listVoices).mock.calls.length > 0,
    );

    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.language")).toBe("en");
    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.voice")).toBe("voice-1");
    expect(listVoices).toHaveBeenCalledWith(
      expect.objectContaining({ language: "en", provider: "elevenlabs" }),
    );
    expect(container.textContent).not.toContain("no longer offered");
  });

  it("clears a saved language and voice no longer offered and shows a visible note", async () => {
    vi.mocked(listLanguages).mockResolvedValue(languagesResponse([{ id: "en", name: "English" }]));

    renderHarness(
      "pipeline",
      baseValues("pipeline", {
        "__VoiceConfig__PipelineVoice.language": "xx",
        "__VoiceConfig__PipelineVoice.voice": "alloy",
      }),
    );
    await waitFor(() =>
      Boolean(
        container.textContent?.includes(
          "The language and voice are no longer offered for this model.",
        ),
      ),
    );

    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.language")).toBe("");
    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.voice")).toBe("");
    expect(listVoices).not.toHaveBeenCalled();
  });

  it("clears a saved voice no longer offered for the selected language with a visible note", async () => {
    vi.mocked(listLanguages).mockResolvedValue(languagesResponse([{ id: "en", name: "English" }]));
    vi.mocked(listVoices).mockResolvedValue(
      voicesResponse([{ id: "alloy", name: "Alloy", sample: null }]),
    );

    renderHarness(
      "pipeline",
      baseValues("pipeline", {
        "__VoiceConfig__PipelineVoice.language": "en",
        "__VoiceConfig__PipelineVoice.voice": "missing",
      }),
    );
    await waitFor(() =>
      Boolean(container.textContent?.includes("The voice is no longer offered for this language.")),
    );

    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.language")).toBe("en");
    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.voice")).toBe("");
  });

  it("shows distinct empty language and empty voice states", async () => {
    vi.mocked(listLanguages).mockResolvedValueOnce(languagesResponse([]));
    renderHarness("pipeline", baseValues("pipeline"));
    await waitFor(() =>
      Boolean(container.textContent?.includes("No languages are offered for this model.")),
    );
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(listVoices).not.toHaveBeenCalled();

    act(() => {
      root.unmount();
    });
    root = createRoot(container);
    client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
    vi.mocked(listLanguages).mockResolvedValue(languagesResponse([{ id: "en", name: "English" }]));
    vi.mocked(listVoices).mockResolvedValue(voicesResponse([]));

    renderHarness(
      "pipeline",
      baseValues("pipeline", { "__VoiceConfig__PipelineVoice.language": "en" }),
    );
    await waitFor(() =>
      Boolean(container.textContent?.includes("No voices are offered for this language.")),
    );
    expect(container.querySelector('[role="alert"]')).toBeNull();
  });

  it("keeps saved values and shows an error with Retry when voices fail, then loads on retry", async () => {
    vi.mocked(listLanguages).mockResolvedValue(languagesResponse([{ id: "en", name: "English" }]));
    vi.mocked(listVoices)
      .mockRejectedValueOnce(
        axiosFailure(502, "The OpenAI voice catalog is unavailable. Try again later."),
      )
      .mockResolvedValueOnce(voicesResponse([{ id: "alloy", name: "Alloy", sample: null }]));

    renderHarness(
      "pipeline",
      baseValues("pipeline", {
        "__VoiceConfig__PipelineVoice.language": "en",
        "__VoiceConfig__PipelineVoice.voice": "alloy",
      }),
    );
    await waitFor(() =>
      Boolean(container.querySelector('[role="alert"]')?.textContent?.includes("Retry")),
    );

    expect(container.querySelector('[role="alert"]')?.textContent).toContain(
      "Catalog unavailable:",
    );
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(
      "The OpenAI voice catalog is unavailable. Try again later.",
    );
    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.language")).toBe("en");
    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.voice")).toBe("alloy");
    expect(container.querySelector('select[aria-label="Voice"]')?.hasAttribute("disabled")).toBe(
      true,
    );
    expect(container.textContent).not.toContain("The voice is no longer offered");

    await act(async () => {
      buttonByText("Retry")?.click();
    });
    await waitFor(() =>
      Boolean(
        !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
          ?.disabled,
      ),
    );

    expect(listVoices).toHaveBeenCalledTimes(2);
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.voice")).toBe("alloy");
  });

  it("shows credential errors with their own label and retries languages", async () => {
    vi.mocked(listLanguages)
      .mockRejectedValueOnce(axiosFailure(400, "No valid credentials found."))
      .mockResolvedValueOnce(languagesResponse([{ id: "en", name: "English" }]));
    vi.mocked(listVoices).mockResolvedValue(voicesResponse([]));

    renderHarness("pipeline", baseValues("pipeline"));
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
    await waitFor(() => Boolean(container.querySelector('select[aria-label="Voice language"]')));

    expect(listLanguages).toHaveBeenCalledTimes(2);
    expect(container.querySelector('[role="alert"]')).toBeNull();
  });

  it("shows a provider outage error without requesting voices for an invalid language", async () => {
    vi.mocked(listLanguages).mockRejectedValue(
      axiosFailure(429, "The Gemini voice catalog rate limit was reached. Try again later."),
    );

    renderHarness(
      "pipeline",
      baseValues("pipeline", {
        "__ModelConfig__TextToSpeech.provider": "googlegemini",
        "__ModelConfig__TextToSpeech.model": "gemini-2.5-flash-preview-tts",
        "__VoiceConfig__PipelineVoice.language": "en",
        "__VoiceConfig__PipelineVoice.voice": "puck",
      }),
    );
    await waitFor(() =>
      Boolean(container.querySelector('[role="alert"]')?.textContent?.includes("Rate limit:")),
    );

    expect(container.querySelector('[role="alert"]')?.textContent).toContain(
      "The Gemini voice catalog rate limit was reached. Try again later.",
    );
    expect(listVoices).not.toHaveBeenCalled();
    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.language")).toBe("en");
    expect(formRef?.getValues("__VoiceConfig__PipelineVoice.voice")).toBe("puck");
  });
});

describe.each<Mode>(["pipeline", "realtime"])(
  "VoiceOutputFields shared reset rules in %s",
  (mode) => {
    it("clears language and voice with the shared notes for provider, credential, and language changes", async () => {
      const paths = PATHS[mode];
      vi.mocked(listLanguages).mockImplementation(async () =>
        languagesResponse([
          { id: "en-US", name: "English (US)" },
          { id: "fr-FR", name: "French (FR)" },
        ]),
      );
      vi.mocked(listVoices).mockImplementation(async (query) =>
        voicesResponse(
          query.language === "fr-FR"
            ? [{ id: "Amelie", name: "Amelie", sample: null }]
            : [{ id: "alloy", name: "Alloy", sample: null }],
          mode === "pipeline" ? "tts" : "realtime",
        ),
      );

      renderHarness(
        mode,
        baseValues(mode, {
          [paths.language]: "en-US",
          [paths.voice]: "alloy",
        }),
      );
      await waitFor(
        () =>
          !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
            ?.disabled,
      );

      setField(paths.provider, "elevenlabs");
      await waitFor(() =>
        Boolean(
          container.textContent?.includes(
            "The language and voice were cleared because the provider changed.",
          ),
        ),
      );
      expect(formRef?.getValues(paths.language)).toBe("");
      expect(formRef?.getValues(paths.voice)).toBe("");

      setField(paths.provider, "openai");
      await waitFor(() => Boolean(container.querySelector('select[aria-label="Voice language"]')));
      setField(paths.language, "en-US");
      await waitFor(
        () =>
          !container.textContent?.includes(
            "The language and voice were cleared because the provider changed.",
          ),
      );
      await waitFor(
        () =>
          !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
            ?.disabled,
      );
      setField(paths.voice, "alloy");

      setField(paths.credential, "second-key");
      await waitFor(() =>
        Boolean(
          container.textContent?.includes(
            "The language and voice were cleared because the credential changed.",
          ),
        ),
      );
      expect(formRef?.getValues(paths.language)).toBe("");
      expect(formRef?.getValues(paths.voice)).toBe("");

      await waitFor(() => Boolean(container.querySelector('select[aria-label="Voice language"]')));
      setField(paths.language, "en-US");
      await waitFor(
        () =>
          !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
            ?.disabled,
      );
      setField(paths.voice, "alloy");

      setField(paths.language, "fr-FR");
      await waitFor(() =>
        Boolean(
          container.textContent?.includes("The voice was cleared because the language changed."),
        ),
      );
      expect(formRef?.getValues(paths.language)).toBe("fr-FR");
      expect(formRef?.getValues(paths.voice)).toBe("");
      await waitFor(() =>
        Boolean(
          Array.from(
            (container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement).options,
          ).some((option) => option.value === "Amelie"),
        ),
      );

      setField(paths.voice, "Amelie");
      await waitFor(() => !container.textContent?.includes("The voice was cleared"));
      expect(formRef?.getValues(paths.voice)).toBe("Amelie");
    });

    it("keeps a valid saved selection across a model change and clears an invalid voice with the model note", async () => {
      const paths = PATHS[mode];
      vi.mocked(listLanguages).mockResolvedValue(
        languagesResponse([{ id: "en", name: "English" }]),
      );
      vi.mocked(listVoices).mockImplementation(async (query) =>
        voicesResponse(
          query.model === "new-model"
            ? [{ id: "marin", name: "Marin", sample: null }]
            : [{ id: "alloy", name: "Alloy", sample: null }],
          mode === "pipeline" ? "tts" : "realtime",
        ),
      );

      renderHarness(
        mode,
        baseValues(mode, {
          [paths.language]: "en",
          [paths.voice]: "alloy",
        }),
      );
      await waitFor(
        () =>
          !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
            ?.disabled,
      );

      setField(paths.model, "new-model");
      await waitFor(() =>
        Boolean(
          container.textContent?.includes("The voice was cleared because the model changed."),
        ),
      );
      expect(formRef?.getValues(paths.language)).toBe("en");
      expect(formRef?.getValues(paths.voice)).toBe("");

      setField(paths.voice, "marin");
      setField(paths.model, "same-model");
      await waitFor(() => {
        const voiceSelect = container.querySelector(
          'select[aria-label="Voice"]',
        ) as HTMLSelectElement | null;
        return Boolean(
          voiceSelect && Array.from(voiceSelect.options).some((option) => option.value === "alloy"),
        );
      });
      // The new model does not offer marin, so validation clears it with the model note.
      await waitFor(() =>
        Boolean(
          container.textContent?.includes("The voice was cleared because the model changed."),
        ),
      );
      expect(formRef?.getValues(paths.language)).toBe("en");
      expect(formRef?.getValues(paths.voice)).toBe("");
    });

    it("keeps a saved static Gemini language and lowercase voice unchanged", async () => {
      const paths = PATHS[mode];
      const capability = mode === "pipeline" ? "tts" : "realtime";
      vi.mocked(listLanguages).mockResolvedValue(
        languagesResponse([{ id: "en", name: "English" }]),
      );
      vi.mocked(listVoices).mockResolvedValue(
        voicesResponse([{ id: "puck", name: "Puck", sample: null }], capability),
      );

      renderHarness(
        mode,
        baseValues(mode, {
          [paths.provider]: "googlegemini",
          [paths.model]:
            mode === "pipeline"
              ? "gemini-2.5-flash-preview-tts"
              : "gemini-live-2.5-flash-native-audio",
          [paths.language]: "en",
          [paths.voice]: "puck",
        }),
      );

      await waitFor(
        () =>
          formRef?.getValues(paths.language) === "en" && formRef?.getValues(paths.voice) === "puck",
      );
      await waitFor(
        () =>
          !(container.querySelector('select[aria-label="Voice"]') as HTMLSelectElement | null)
            ?.disabled,
      );
      expect(listVoices).toHaveBeenCalledWith(
        expect.objectContaining({
          provider: "googlegemini",
          capability,
          language: "en",
        }),
      );
      expect(container.textContent).not.toContain("no longer offered");
      expect(container.textContent).not.toContain("cleared");
    });
  },
);
