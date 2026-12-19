import {
  type APIRequestContext,
  type APIResponse,
  type Page,
  expect,
  request,
  test,
} from "@playwright/test";

import {
  ACCOUNTS_API,
  type Session,
  WEB_ORIGIN,
  connectPage,
  loginAsAdmin,
} from "./support/session";

const ROLE_CLAIM = "http://schemas.microsoft.com/ws/2008/06/identity/claims/role";

const STT_MODELS = [
  { providerType: "OpenAI", modelId: "gpt-4o-mini-transcribe", capability: "Stt" },
  { providerType: "ElevenLabs", modelId: "scribe_v2", capability: "Stt" },
  { providerType: "OpenAI", modelId: "custom-stt-model", capability: "Stt" },
];

const TTS_MODELS = [
  { providerType: "OpenAI", modelId: "gpt-4o-mini-tts", capability: "Tts" },
  { providerType: "ElevenLabs", modelId: "eleven_multilingual_v2", capability: "Tts" },
];

type VoiceSettings = {
  dictation: {
    enabled: boolean;
    providerType: string;
    provider: string;
    modelId: string;
    credentialName: string | null;
    usesPlatformCredits: boolean;
    savedProviderType: string | null;
    savedModelId: string | null;
    savedUsesPlatformCredits: boolean | null;
    savedChoiceInEffect: boolean | null;
    warning: string | null;
  };
  readAloud: {
    enabled: boolean;
    providerType: string | null;
    provider: string | null;
    modelId: string | null;
    credentialName: string | null;
    voiceId: string | null;
    savedProviderType: string | null;
    savedModelId: string | null;
    savedVoiceId: string | null;
    savedChoiceInEffect: boolean | null;
    warning: string | null;
  };
};

type UpdatePayload = {
  dictation: {
    enabled: boolean;
    usesPlatformCredits: boolean;
    providerType?: string | null;
    modelId?: string | null;
  };
  readAloud: {
    enabled: boolean;
    providerType?: string | null;
    modelId?: string | null;
    voiceId?: string | null;
  };
};

const BROWSER_READ_ALOUD = {
  enabled: true,
  providerType: null,
  provider: null,
  modelId: null,
  credentialName: null,
  voiceId: null,
  savedProviderType: null,
  savedModelId: null,
  savedVoiceId: null,
  savedChoiceInEffect: null,
  warning: null,
};

const openAiDictation = {
  enabled: true,
  providerType: "OpenAI",
  provider: "openai",
  modelId: "gpt-4o-mini-transcribe",
  credentialName: "Voice test credential",
  usesPlatformCredits: false,
  savedProviderType: "OpenAI",
  savedModelId: "gpt-4o-mini-transcribe",
  savedUsesPlatformCredits: false,
  savedChoiceInEffect: true,
  warning: null,
};

const platformDictation = {
  enabled: true,
  providerType: "ElevenLabs",
  provider: "elevenlabs",
  modelId: "scribe_v2",
  credentialName: null,
  usesPlatformCredits: true,
  savedProviderType: null,
  savedModelId: null,
  savedUsesPlatformCredits: null,
  savedChoiceInEffect: null,
  warning: null,
};

const settingsResponse = (data: VoiceSettings) => ({
  data,
  statusCode: 200,
  message: "Voice settings retrieved successfully.",
});

const modelsResponse = (data: unknown[]) => ({
  data,
  statusCode: 200,
  message: "Enabled models retrieved successfully.",
});

let api: APIRequestContext;
let session: Session;

const withRolesClaim = (accessToken: string, roles: string[]) => {
  const [header, payload, signature] = accessToken.split(".");
  const claims = JSON.parse(Buffer.from(payload, "base64url").toString());
  const rewritten = Buffer.from(JSON.stringify({ ...claims, [ROLE_CLAIM]: roles })).toString(
    "base64url",
  );
  return [header, rewritten, signature].join(".");
};

const updateSessionCookies = (response: APIResponse) => {
  for (const header of response.headersArray()) {
    if (header.name.toLowerCase() !== "set-cookie") continue;
    const [pair] = header.value.split(";");
    const separator = pair.indexOf("=");
    if (separator <= 0) continue;
    const name = pair.slice(0, separator);
    const value = pair.slice(separator + 1);
    const existing = session.cookies.find((cookie) => cookie.name === name);
    if (existing) {
      existing.value = value;
    } else {
      session.cookies.push({
        name,
        value,
        domain: new URL(WEB_ORIGIN).hostname,
        path: "/",
        sameSite: "Lax",
      });
    }
  }
};

/** Makes the app see the signed-in admin as holding only these roles. */
const signInWithRoles = async (page: Page, roles: string[]) => {
  await connectPage(page, session);
  await page.route("**/accounts/api/me/refresh-session", async (route) => {
    const response = await route.fetch({
      url: route
        .request()
        .url()
        .replace(/^.*?\/accounts\/api\//, `${ACCOUNTS_API}/api/`),
    });
    const body = await response.json();
    updateSessionCookies(response);
    await route.fulfill({
      response,
      json: {
        ...body,
        data: { ...body.data, accessToken: withRolesClaim(body.data.accessToken, roles) },
      },
    });
  });
};

const routeEnabledModels = async (page: Page, stt: unknown[], tts: unknown[]) => {
  await page.route("**/workspace/api/tenant-model-provider/enabled-models**", (route) => {
    const capability = new URL(route.request().url()).searchParams.get("capability");
    const data = capability === "Stt" ? stt : capability === "Tts" ? tts : [];
    return route.fulfill({ json: modelsResponse(data) });
  });
};

const toSavedSettings = (payload: UpdatePayload): VoiceSettings => {
  const dictationProvider = payload.dictation.usesPlatformCredits
    ? "ElevenLabs"
    : (payload.dictation.providerType ?? "OpenAI");
  const dictationProviderName = dictationProvider.toLowerCase();
  const readAloudProvider = payload.readAloud.providerType ?? null;
  const readAloudModel = payload.readAloud.modelId ?? null;

  const dictationModel = payload.dictation.usesPlatformCredits
    ? "scribe_v2"
    : (payload.dictation.modelId ?? "");

  return {
    dictation: {
      enabled: payload.dictation.enabled,
      providerType: dictationProvider,
      provider: dictationProviderName,
      modelId: dictationModel,
      credentialName: payload.dictation.usesPlatformCredits ? null : "Voice test credential",
      usesPlatformCredits: payload.dictation.usesPlatformCredits,
      savedProviderType: dictationProvider,
      savedModelId: dictationModel,
      savedUsesPlatformCredits: payload.dictation.usesPlatformCredits,
      savedChoiceInEffect: true,
      warning: null,
    },
    readAloud:
      readAloudProvider && readAloudModel
        ? {
            enabled: payload.readAloud.enabled,
            providerType: readAloudProvider,
            provider: readAloudProvider.toLowerCase(),
            modelId: readAloudModel,
            credentialName: "Voice test credential",
            voiceId: payload.readAloud.voiceId ?? null,
            savedProviderType: readAloudProvider,
            savedModelId: readAloudModel,
            savedVoiceId: payload.readAloud.voiceId ?? null,
            savedChoiceInEffect: true,
            warning: null,
          }
        : {
            ...BROWSER_READ_ALOUD,
            enabled: payload.readAloud.enabled,
            savedChoiceInEffect: null,
          },
  };
};

const openAdminVoicePage = async (page: Page) => {
  await page.goto("agents", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("button", { name: "Admin console" }).click();
  const adminNav = page.getByRole("navigation", { name: "Admin console" });
  await expect(adminNav).toBeVisible();
  await adminNav.getByRole("link", { name: "Voice", exact: true }).click();
  await expect(page).toHaveURL(/\/tenant\/voice$/);
  await expect(page.getByRole("heading", { name: "Voice", level: 2 })).toBeVisible();
};

test.beforeAll(async () => {
  api = await request.newContext();
  session = await loginAsAdmin(api);
});

test.afterAll(async () => {
  await api?.dispose();
});

test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: "ignoreErrors" });
});

test("A tenant admin opens Voice, sees Recommended models, and saves choices", async ({ page }) => {
  await signInWithRoles(page, ["TA"]);
  let saved: VoiceSettings = {
    dictation: openAiDictation,
    readAloud: BROWSER_READ_ALOUD,
  };
  let savedPayload: UpdatePayload | undefined;

  await page.route("**/workspace/api/tenant-voice-settings", async (route) => {
    if (route.request().method() === "GET") {
      return route.fulfill({ json: settingsResponse(saved) });
    }
    if (route.request().method() === "PUT") {
      savedPayload = route.request().postDataJSON() as UpdatePayload;
      saved = toSavedSettings(savedPayload);
      return route.fulfill({ json: settingsResponse(saved) });
    }
    return route.fallback();
  });
  await routeEnabledModels(page, STT_MODELS, TTS_MODELS);

  await openAdminVoicePage(page);

  await expect(page.getByRole("heading", { name: "Dictation", level: 3 })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Read aloud", level: 3 })).toBeVisible();
  await expect(page.getByRole("switch", { name: "Dictation enabled" })).toBeChecked();
  await expect(page.getByRole("switch", { name: "Read aloud enabled" })).toBeChecked();

  const saveButton = page.getByRole("button", { name: "Save changes" });
  await expect(saveButton).toBeDisabled();
  await expect(page.getByText("Unsaved changes")).toHaveCount(0);

  const dictationModel = page.getByRole("combobox", { name: "Speech-to-text model" });
  await expect(dictationModel).toContainText("OpenAI · gpt-4o-mini-transcribe");
  await expect(dictationModel.getByText("Recommended")).toBeVisible();

  await dictationModel.click();
  const dictationList = page.getByRole("listbox");
  await expect(dictationList.getByRole("option", { name: /Platform model/ })).toBeVisible();
  await expect(dictationList.getByRole("option", { name: /gpt-4o-mini-transcribe/ })).toBeVisible();
  await expect(dictationList.getByRole("option", { name: /scribe_v2/ })).toBeVisible();
  await expect(dictationList.getByRole("option", { name: /custom-stt-model/ })).toBeVisible();
  await expect(dictationList.getByText("Recommended")).toHaveCount(2);
  await dictationList.getByRole("option", { name: /scribe_v2/ }).click();

  await expect(dictationModel).toContainText("ElevenLabs · scribe_v2");
  await expect(dictationModel.getByText("Recommended")).toBeVisible();

  const readAloudModel = page.getByRole("combobox", { name: "Text-to-speech model" });
  await expect(readAloudModel).toContainText("Browser voice");
  await readAloudModel.click();
  const readAloudList = page.getByRole("listbox");
  await expect(readAloudList.getByRole("option", { name: /Browser voice/ })).toBeVisible();
  await expect(readAloudList.getByRole("option", { name: /gpt-4o-mini-tts/ })).toBeVisible();
  await expect(readAloudList.getByRole("option", { name: /eleven_multilingual_v2/ })).toBeVisible();
  await expect(readAloudList.getByText("Recommended")).toHaveCount(2);
  await readAloudList.getByRole("option", { name: /eleven_multilingual_v2/ }).click();

  await expect(page.getByText("Unsaved changes")).toBeVisible();
  await expect(saveButton).toBeEnabled();

  const putRequest = page.waitForRequest(
    (req) => req.method() === "PUT" && req.url().endsWith("/workspace/api/tenant-voice-settings"),
  );
  await saveButton.click();
  await putRequest;

  expect(savedPayload).toEqual({
    dictation: {
      enabled: true,
      usesPlatformCredits: false,
      providerType: "ElevenLabs",
      modelId: "scribe_v2",
    },
    readAloud: {
      enabled: true,
      providerType: "ElevenLabs",
      modelId: "eleven_multilingual_v2",
      voiceId: null,
    },
  });

  await expect(page.getByText("Voice settings saved.")).toBeVisible();
  await expect(page.getByText("Unsaved changes")).toHaveCount(0);
  await expect(saveButton).toBeDisabled();
});

test("Leaving Voice with unsaved changes asks for confirmation before discarding", async ({
  page,
}) => {
  await signInWithRoles(page, ["TA"]);
  await page.route("**/workspace/api/tenant-voice-settings", (route) =>
    route.fulfill({
      json: settingsResponse({ dictation: openAiDictation, readAloud: BROWSER_READ_ALOUD }),
    }),
  );
  await routeEnabledModels(page, STT_MODELS, TTS_MODELS);
  await page.route("**/workspace/api/tenant-model-provider/list", (route) =>
    route.fulfill({ json: { data: [], statusCode: 200, message: "" } }),
  );

  await page.goto("tenant/voice");
  await expect(page.getByRole("heading", { name: "Voice", level: 2 })).toBeVisible();

  const readAloudSwitch = page.getByRole("switch", { name: "Read aloud enabled" });
  await readAloudSwitch.click();
  await expect(readAloudSwitch).not.toBeChecked();
  await expect(page.getByText("Unsaved changes")).toBeVisible();

  const adminNav = page.getByRole("navigation", { name: "Admin console" });
  await adminNav.getByRole("link", { name: "Models", exact: true }).click();

  await expect(page.getByRole("alertdialog")).toBeVisible();
  await expect(page.getByText("Discard changes?")).toBeVisible();
  await expect(page).toHaveURL(/\/tenant\/voice$/);

  await page.getByRole("button", { name: "Yes, discard changes" }).click();
  await expect(page).toHaveURL(/\/tenant\/model-providers$/);
});

test("When no speech models are enabled the sections link to Models and keep fallbacks", async ({
  page,
}) => {
  await signInWithRoles(page, ["TA"]);
  await page.route("**/workspace/api/tenant-voice-settings", (route) =>
    route.fulfill({
      json: settingsResponse({
        dictation: platformDictation,
        readAloud: BROWSER_READ_ALOUD,
      }),
    }),
  );
  await routeEnabledModels(page, [], []);

  await page.goto("tenant/voice");
  await expect(page.getByRole("heading", { name: "Voice", level: 2 })).toBeVisible();

  const dictationSection = page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: "Dictation", level: 3 }) });
  const readAloudSection = page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: "Read aloud", level: 3 }) });

  await expect(dictationSection.getByText(/No speech-to-text models are enabled on/)).toBeVisible();
  const dictationModelsLink = dictationSection.getByRole("link", { name: "Models" });
  await expect(dictationModelsLink).toBeVisible();
  await expect(dictationModelsLink).toHaveAttribute("href", /\/tenant\/model-providers$/);

  await expect(readAloudSection.getByText(/No text-to-speech models are enabled on/)).toBeVisible();
  const readAloudModelsLink = readAloudSection.getByRole("link", { name: "Models" });
  await expect(readAloudModelsLink).toBeVisible();
  await expect(readAloudModelsLink).toHaveAttribute("href", /\/tenant\/model-providers$/);

  const dictationModel = page.getByRole("combobox", { name: "Speech-to-text model" });
  await expect(dictationModel).toContainText("Platform model");
  await dictationModel.click();
  await expect(page.getByRole("listbox").getByRole("option")).toHaveCount(1);
  await page.getByRole("option", { name: /Platform model/ }).click();

  const readAloudModel = page.getByRole("combobox", { name: "Text-to-speech model" });
  await expect(readAloudModel).toContainText("Browser voice");
  await readAloudModel.click();
  await expect(page.getByRole("listbox").getByRole("option")).toHaveCount(1);
  await page.getByRole("option", { name: /Browser voice/ }).click();
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Save changes" })).toBeDisabled();
});

test("Saved choices that fell back show warnings on the Voice page", async ({ page }) => {
  await signInWithRoles(page, ["TA"]);
  const dictationWarning =
    'Saved Dictation model "gpt-4o-mini-transcribe" is not in effect because its provider is disabled or removed on Models. Home is using the default.';
  const readAloudWarning =
    'Saved Read aloud model "gpt-4o-mini-tts" is not in effect because its provider is disabled or removed on Models. Home is using the browser voice.';

  await page.route("**/workspace/api/tenant-voice-settings", (route) =>
    route.fulfill({
      json: settingsResponse({
        dictation: {
          ...platformDictation,
          savedProviderType: "OpenAI",
          savedModelId: "gpt-4o-mini-transcribe",
          savedUsesPlatformCredits: false,
          savedChoiceInEffect: false,
          warning: dictationWarning,
        },
        readAloud: {
          ...BROWSER_READ_ALOUD,
          savedProviderType: "OpenAI",
          savedModelId: "gpt-4o-mini-tts",
          savedVoiceId: "alloy",
          savedChoiceInEffect: false,
          warning: readAloudWarning,
        },
      }),
    }),
  );
  await routeEnabledModels(page, STT_MODELS, TTS_MODELS);

  await page.goto("tenant/voice");
  await expect(page.getByText("Saved Dictation model is not in effect")).toBeVisible();
  await expect(page.getByText(dictationWarning)).toBeVisible();
  await expect(page.getByText("Saved Read aloud model is not in effect")).toBeVisible();
  await expect(page.getByText(readAloudWarning)).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Speech-to-text model" })).toContainText(
    "Platform model",
  );
  await expect(page.getByRole("combobox", { name: "Text-to-speech model" })).toContainText(
    "Browser voice",
  );
});

test("Changing one section while the other warns preserves the hidden saved choice", async ({
  page,
}) => {
  await signInWithRoles(page, ["TA"]);
  const dictationWarning =
    'Saved Dictation model "gpt-4o-mini-transcribe" is not in effect because its provider is disabled or removed on Models. Home is using the default.';
  let savedPayload: UpdatePayload | undefined;

  await page.route("**/workspace/api/tenant-voice-settings", (route) => {
    if (route.request().method() === "PUT") {
      savedPayload = route.request().postDataJSON() as UpdatePayload;
      return route.fulfill({ json: settingsResponse(toSavedSettings(savedPayload)) });
    }
    return route.fulfill({
      json: settingsResponse({
        dictation: {
          ...platformDictation,
          savedProviderType: "OpenAI",
          savedModelId: "gpt-4o-mini-transcribe",
          savedUsesPlatformCredits: false,
          savedChoiceInEffect: false,
          warning: dictationWarning,
        },
        readAloud: BROWSER_READ_ALOUD,
      }),
    });
  });
  await routeEnabledModels(page, STT_MODELS, TTS_MODELS);

  await page.goto("tenant/voice");
  await expect(page.getByText(dictationWarning)).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Speech-to-text model" })).toContainText(
    "Platform model",
  );

  const readAloudModel = page.getByRole("combobox", { name: "Text-to-speech model" });
  await readAloudModel.click();
  await page
    .getByRole("listbox")
    .getByRole("option", { name: /gpt-4o-mini-tts/ })
    .click();

  const putRequest = page.waitForRequest(
    (req) => req.method() === "PUT" && req.url().endsWith("/workspace/api/tenant-voice-settings"),
  );
  await page.getByRole("button", { name: "Save changes" }).click();
  await putRequest;

  expect(savedPayload).toEqual({
    dictation: {
      enabled: true,
      usesPlatformCredits: false,
      providerType: "OpenAI",
      modelId: "gpt-4o-mini-transcribe",
    },
    readAloud: {
      enabled: true,
      providerType: "OpenAI",
      modelId: "gpt-4o-mini-tts",
      voiceId: null,
    },
  });
});

test("Enabled model list failure keeps the Voice page usable and shows inline errors", async ({
  page,
}) => {
  await signInWithRoles(page, ["TA"]);
  await page.route("**/workspace/api/tenant-voice-settings", (route) =>
    route.fulfill({
      json: settingsResponse({
        dictation: platformDictation,
        readAloud: BROWSER_READ_ALOUD,
      }),
    }),
  );
  await page.route("**/workspace/api/tenant-model-provider/enabled-models**", (route) =>
    route.fulfill({
      status: 500,
      json: { detail: "Enabled models are temporarily unavailable." },
    }),
  );

  await page.goto("tenant/voice");
  await expect(page.getByRole("heading", { name: "Voice", level: 2 })).toBeVisible();
  await expect(
    page.getByRole("alert").filter({ hasText: "Couldn't load speech-to-text models." }),
  ).toBeVisible();
  await expect(
    page.getByRole("alert").filter({ hasText: "Couldn't load text-to-speech models." }),
  ).toBeVisible();
  await expect(page.getByText("Couldn't load voice settings")).toHaveCount(0);

  const dictationSwitch = page.getByRole("switch", { name: "Dictation enabled" });
  const readAloudSwitch = page.getByRole("switch", { name: "Read aloud enabled" });
  await expect(dictationSwitch).toBeEnabled();
  await expect(readAloudSwitch).toBeEnabled();
  await readAloudSwitch.click();
  await expect(readAloudSwitch).not.toBeChecked();
  await expect(page.getByText("Unsaved changes")).toBeVisible();

  const dictationModel = page.getByRole("combobox", { name: "Speech-to-text model" });
  await expect(dictationModel).toBeEnabled();
  await expect(dictationModel).toContainText("Platform model");
  await dictationModel.click();
  const dictationOptions = page.getByRole("listbox").getByRole("option");
  await expect(dictationOptions).toHaveCount(1);
  await expect(dictationOptions.first()).toContainText("Platform model");
  await expect(dictationOptions.first()).toBeEnabled();
  await page.keyboard.press("Escape");

  const readAloudModel = page.getByRole("combobox", { name: "Text-to-speech model" });
  await expect(readAloudModel).toBeEnabled();
  await expect(readAloudModel).toContainText("Browser voice");
  await readAloudModel.click();
  const readAloudOptions = page.getByRole("listbox").getByRole("option");
  await expect(readAloudOptions).toHaveCount(1);
  await expect(readAloudOptions.first()).toContainText("Browser voice");
  await expect(readAloudOptions.first()).toBeEnabled();
});

test("Home chat hides Dictate when Dictation is disabled for a member", async ({ page }) => {
  await signInWithRoles(page, ["TU"]);
  let dictationEnabled = true;
  let settingsRequests = 0;

  await page.route("**/workspace/api/tenant-voice-settings", (route) => {
    settingsRequests += 1;
    return route.fulfill({
      json: settingsResponse({
        dictation: { ...platformDictation, enabled: dictationEnabled, savedChoiceInEffect: true },
        readAloud: BROWSER_READ_ALOUD,
      }),
    });
  });
  await page.route("**/workspace/api/assist/chats/models**", (route) =>
    route.fulfill({
      json: {
        data: [{ providerType: "OpenAI", modelId: "gpt-4o-mini", usesPlatformCredits: false }],
        statusCode: 200,
        message: "",
      },
    }),
  );

  await page.goto("./");
  const composer = page.getByRole("textbox", { name: "Message" });
  await expect(composer).toBeVisible();
  await expect.poll(() => settingsRequests).toBeGreaterThan(0);
  await expect(page.getByRole("button", { name: "Dictate" })).toBeVisible();

  dictationEnabled = false;
  const requestsBeforeReload = settingsRequests;
  await page.reload();
  await expect(composer).toBeVisible();
  await expect.poll(() => settingsRequests).toBeGreaterThan(requestsBeforeReload);
  await expect(page.getByRole("button", { name: "Dictate" })).toHaveCount(0);
});

test("A non-admin member cannot open the Voice admin page", async ({ page }) => {
  await signInWithRoles(page, ["TU"]);
  await page.route("**/workspace/api/tenant-voice-settings", (route) =>
    route.fulfill({
      json: settingsResponse({ dictation: platformDictation, readAloud: BROWSER_READ_ALOUD }),
    }),
  );
  await routeEnabledModels(page, STT_MODELS, TTS_MODELS);

  await page.goto("tenant/voice");
  await expect(page).not.toHaveURL(/\/tenant\/voice(?:\/|\?|#|$)/);
  await expect(page.getByRole("heading", { name: "Voice", level: 2 })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Voice", exact: true })).toHaveCount(0);
});
