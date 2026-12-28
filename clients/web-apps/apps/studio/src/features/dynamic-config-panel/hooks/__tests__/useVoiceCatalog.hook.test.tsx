// @vitest-environment jsdom
import { useUserSessionStore } from "@avplatform/ui/stores";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AxiosError, AxiosHeaders } from "axios";
import { act } from "react";
import { Root, createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { listLanguages, listVoices } from "../../apis/voice-catalog.apis";
import {
  type LanguageInfoDto,
  type VoiceCatalogCapability,
  type VoiceInfoDto,
} from "../../dtos/voice-catalog.dto";
import { useVoiceCatalog } from "../useVoiceCatalog.hook";

vi.mock("../../apis/voice-catalog.apis", () => ({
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

const voicesResponse = (voices: VoiceInfoDto[], capability: VoiceCatalogCapability = "tts") => ({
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
  });
};

let container: HTMLDivElement;
let root: Root;
let client: QueryClient;
let latest: ReturnType<typeof useVoiceCatalog> | undefined;

const Probe = (props: Parameters<typeof useVoiceCatalog>[0]) => {
  latest = useVoiceCatalog(props);
  return null;
};

const renderProbe = (props: Parameters<typeof useVoiceCatalog>[0]) => {
  act(() => {
    root.render(
      <QueryClientProvider client={client}>
        <Probe {...props} />
      </QueryClientProvider>,
    );
  });
};

const waitFor = async (predicate: () => boolean) => {
  for (let attempt = 0; attempt < 30; attempt += 1) {
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    if (predicate()) return;
  }
  throw new Error("Timed out waiting for the voice catalog hook.");
};

const baseProps = {
  provider: "openai",
  model: "gpt-4o-mini-tts",
  capability: "tts" as const,
};

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  latest = undefined;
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

describe("useVoiceCatalog", () => {
  it("loads languages from the selected provider, model, and credential, then loads voices only after a language is selected", async () => {
    vi.mocked(listLanguages).mockResolvedValue(
      languagesResponse([
        { id: "en", name: "English" },
        { id: "fr", name: "French" },
      ]),
    );
    vi.mocked(listVoices).mockResolvedValue(
      voicesResponse([{ id: "puck", name: "Puck", sample: "https://cdn.example/puck.mp3" }]),
    );

    const props = {
      ...baseProps,
      provider: "googlegemini",
      model: "gemini-2.5-flash-preview-tts",
      credentialName: "  byok-key  ",
    };
    renderProbe(props);
    await waitFor(() => Boolean(latest?.languagesReady));

    expect(listLanguages).toHaveBeenCalledWith({
      provider: "googlegemini",
      model: "gemini-2.5-flash-preview-tts",
      capability: "tts",
      credential_name: "byok-key",
    });
    expect(latest?.languages).toEqual([
      { label: "English", value: "en" },
      { label: "French", value: "fr" },
    ]);
    expect(listVoices).not.toHaveBeenCalled();
    expect(latest?.voices).toEqual([]);
    expect(latest?.voicesReady).toBe(false);

    renderProbe({ ...props, language: "fr" });
    await waitFor(() => Boolean(latest?.voicesReady));

    expect(listVoices).toHaveBeenCalledWith({
      provider: "googlegemini",
      model: "gemini-2.5-flash-preview-tts",
      capability: "tts",
      credential_name: "byok-key",
      language: "fr",
    });
    expect(latest?.voices).toEqual([
      { label: "Puck", value: "puck", sample: "https://cdn.example/puck.mp3" },
    ]);
  });

  it("never requests voices for a language the loaded catalog does not offer", async () => {
    vi.mocked(listLanguages).mockResolvedValue(languagesResponse([{ id: "en", name: "English" }]));
    vi.mocked(listVoices).mockResolvedValue(
      voicesResponse([{ id: "puck", name: "Puck", sample: null }]),
    );

    renderProbe({ ...baseProps, provider: "gemini", language: "fr" });
    await waitFor(() => Boolean(latest?.languagesReady));

    expect(latest?.isLanguageOffered).toBe(false);
    expect(listVoices).not.toHaveBeenCalled();
    expect(latest?.voices).toEqual([]);

    renderProbe({ ...baseProps, provider: "gemini", language: "en" });
    await waitFor(() => Boolean(latest?.voicesReady));

    expect(listVoices).toHaveBeenCalledWith(expect.objectContaining({ language: "en" }));
    expect(latest?.voices).toEqual([{ label: "Puck", value: "puck", sample: null }]);
  });

  it("requires a credential for realtime before loading either catalog", async () => {
    vi.mocked(listLanguages).mockResolvedValue(languagesResponse([{ id: "en", name: "English" }]));
    vi.mocked(listVoices).mockResolvedValue(
      voicesResponse([{ id: "marin", name: "Marin", sample: null }], "realtime"),
    );

    const realtimeProps = {
      provider: "openai",
      model: "gpt-realtime",
      capability: "realtime" as const,
      language: "en",
    };
    renderProbe(realtimeProps);

    expect(latest?.needsCredential).toBe(true);
    expect(latest?.isEnabled).toBe(false);
    expect(latest?.isLanguagesLoading).toBe(false);
    expect(listLanguages).not.toHaveBeenCalled();
    expect(listVoices).not.toHaveBeenCalled();

    renderProbe({ ...realtimeProps, credentialName: "realtime-key" });
    await waitFor(() => Boolean(latest?.voicesReady));

    expect(listLanguages).toHaveBeenCalledWith({
      provider: "openai",
      model: "gpt-realtime",
      capability: "realtime",
      credential_name: "realtime-key",
    });
    expect(listVoices).toHaveBeenCalledWith({
      provider: "openai",
      model: "gpt-realtime",
      capability: "realtime",
      credential_name: "realtime-key",
      language: "en",
    });
    expect(latest?.needsCredential).toBe(false);
    expect(latest?.voices).toEqual([{ label: "Marin", value: "marin", sample: null }]);
  });

  it("keeps cached catalogs separated by credential, space, environment, and tenant", async () => {
    vi.mocked(listLanguages).mockImplementation(async () =>
      languagesResponse([{ id: "en", name: "English" }]),
    );
    vi.mocked(listVoices).mockImplementation(async (query) =>
      voicesResponse([
        {
          id: `voice-${query.credential_name ?? "platform"}`,
          name: `Voice ${query.credential_name ?? "platform"}`,
          sample: null,
        },
      ]),
    );

    const props = {
      ...baseProps,
      provider: "openai",
      model: "gpt-realtime",
      capability: "realtime" as const,
      credentialName: "key-a",
      language: "en",
    };
    renderProbe(props);
    await waitFor(() => latest?.voicesReady === true && latest.voices[0]?.value === "voice-key-a");
    expect(listLanguages).toHaveBeenCalledTimes(1);
    expect(listVoices).toHaveBeenCalledTimes(1);

    renderProbe({ ...props });
    await waitFor(() => vi.mocked(listLanguages).mock.calls.length === 1);
    expect(listLanguages).toHaveBeenCalledTimes(1);
    expect(listVoices).toHaveBeenCalledTimes(1);

    renderProbe({ ...props, credentialName: "key-b" });
    await waitFor(() => latest?.voicesReady === true && latest.voices[0]?.value === "voice-key-b");
    expect(listLanguages).toHaveBeenCalledTimes(2);
    expect(listLanguages).toHaveBeenLastCalledWith(
      expect.objectContaining({ credential_name: "key-b" }),
    );
    expect(listVoices).toHaveBeenCalledTimes(2);
    expect(listVoices).toHaveBeenLastCalledWith(
      expect.objectContaining({ credential_name: "key-b", language: "en" }),
    );

    act(() => {
      useCurrentFlowStore.setState({
        currentFlow: { spaceId: "space-2", isPublished: false } as never,
      });
    });
    await waitFor(() => vi.mocked(listLanguages).mock.calls.length === 3);
    expect(listLanguages).toHaveBeenLastCalledWith(
      expect.objectContaining({ credential_name: "key-b" }),
    );

    act(() => {
      useCurrentFlowStore.setState({
        currentFlow: { spaceId: "space-2", isPublished: true } as never,
      });
    });
    await waitFor(() => vi.mocked(listLanguages).mock.calls.length === 4);

    act(() => {
      useUserSessionStore.setState({ userSession: { tenantId: "tenant-2" } as never });
    });
    await waitFor(() => vi.mocked(listLanguages).mock.calls.length === 5);
  });

  it("returns distinct errors for each stage and retries only the failed stage", async () => {
    vi.mocked(listLanguages)
      .mockRejectedValueOnce(axiosFailure(400, "No valid credentials found."))
      .mockResolvedValueOnce(languagesResponse([{ id: "en", name: "English" }]));
    vi.mocked(listVoices)
      .mockRejectedValueOnce(
        axiosFailure(429, "The OpenAI voice catalog rate limit was reached. Try again later."),
      )
      .mockResolvedValueOnce(voicesResponse([{ id: "alloy", name: "Alloy", sample: null }]));

    renderProbe({ ...baseProps, language: "en" });
    await waitFor(() => Boolean(latest?.languagesError));

    expect(latest?.languagesError).toEqual({
      kind: "credentials",
      message: "No valid credentials found.",
    });
    expect(latest?.languages).toEqual([]);
    expect(listVoices).not.toHaveBeenCalled();

    act(() => {
      latest?.retryLanguages();
    });
    await waitFor(() => Boolean(latest?.voicesError));

    expect(listLanguages).toHaveBeenCalledTimes(2);
    expect(latest?.languagesError).toBeNull();
    expect(latest?.languages).toEqual([{ label: "English", value: "en" }]);
    expect(latest?.voicesError).toEqual({
      kind: "rate_limit",
      message: "The OpenAI voice catalog rate limit was reached. Try again later.",
    });
    expect(latest?.voices).toEqual([]);
    expect(latest?.voicesReady).toBe(false);

    act(() => {
      latest?.retryVoices();
    });
    await waitFor(() => latest?.voicesReady === true && latest.voices[0]?.value === "alloy");

    expect(listVoices).toHaveBeenCalledTimes(2);
    expect(latest?.voicesError).toBeNull();
    expect(latest?.voices).toEqual([{ label: "Alloy", value: "alloy", sample: null }]);
  });

  it("treats a successful empty language catalog as ready without requesting voices", async () => {
    vi.mocked(listLanguages).mockResolvedValue(languagesResponse([]));

    renderProbe({ ...baseProps, language: "en" });
    await waitFor(() => Boolean(latest?.languagesReady));

    expect(latest?.languages).toEqual([]);
    expect(latest?.languagesError).toBeNull();
    expect(latest?.voices).toEqual([]);
    expect(listVoices).not.toHaveBeenCalled();
  });

  it("returns an empty ready voice list for an ElevenLabs language with no voices", async () => {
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

    renderProbe({
      ...baseProps,
      provider: "elevenlabs",
      model: "eleven_v3",
      language: "ja",
    });
    await waitFor(() => latest?.voicesReady === true);

    expect(latest?.voices).toEqual([]);
    expect(latest?.voicesError).toBeNull();
    expect(listVoices).toHaveBeenCalledWith(
      expect.objectContaining({
        provider: "elevenlabs",
        model: "eleven_v3",
        capability: "tts",
        language: "ja",
      }),
    );
  });

  it("reports missing tenant context without requesting catalogs", async () => {
    useUserSessionStore.setState({ userSession: undefined });
    vi.mocked(listLanguages).mockResolvedValue(languagesResponse([{ id: "en", name: "English" }]));
    vi.mocked(listVoices).mockResolvedValue(voicesResponse([]));

    renderProbe({
      provider: "openai",
      model: "gpt-4o-mini-tts",
      capability: "tts",
    });
    await waitFor(() => latest !== null);

    expect(latest?.needsCredential).toBe(false);
    expect(latest?.tenantMissing).toBe(true);
    expect(latest?.isEnabled).toBe(false);
    expect(latest?.isLanguagesLoading).toBe(false);
    expect(latest?.languagesReady).toBe(false);
    expect(listLanguages).not.toHaveBeenCalled();
    expect(listVoices).not.toHaveBeenCalled();
  });
});
