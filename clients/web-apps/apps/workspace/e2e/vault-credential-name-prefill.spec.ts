import {
  type APIRequestContext,
  type BrowserContext,
  type Page,
  type Route,
  expect,
  request,
  test,
} from "@playwright/test";
import { randomUUID } from "node:crypto";

import {
  ACCOUNTS_API,
  type Session,
  WEB_ORIGIN,
  WORKSPACE_API,
  loginAsAdmin,
} from "./support/session";

const RUN_ID = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;

let api: APIRequestContext;
let session: Session;

const respond = (data: unknown, message = "") => ({
  json: { data, message, statusCode: 200 },
});

const forward = (sourcePrefix: string, targetPrefix: string) => async (route: Route) => {
  const response = await route.fetch({
    url: route.request().url().replace(sourcePrefix, targetPrefix),
  });
  await route.fulfill({ response });
};

const connectContext = async (context: BrowserContext) => {
  await context.addCookies(session.cookies);
  await context.route(
    "**/workspace/api/**",
    forward(`${WEB_ORIGIN}/workspace/api/`, `${WORKSPACE_API}/api/`),
  );
  await context.route(
    "**/accounts/api/**",
    forward(`${WEB_ORIGIN}/accounts/api/`, `${ACCOUNTS_API}/api/`),
  );
  await context.route("**/accounts/api/me/refresh-session", (route) =>
    route.fulfill({ json: { data: session.userSession, message: "", statusCode: 200 } }),
  );
};

type AvailabilityTracker = {
  calls: Array<{ body: Record<string, unknown> }>;
  failed: Array<{ url: string; status: number }>;
};

const trackAvailability = (context: BrowserContext): AvailabilityTracker => {
  const tracker: AvailabilityTracker = { calls: [], failed: [] };
  context.on("request", (request) => {
    if (!request.url().includes("is-available")) return;
    let body: Record<string, unknown> = {};
    try {
      body = (request.postDataJSON() as Record<string, unknown>) ?? {};
    } catch {
      body = {};
    }
    tracker.calls.push({ body });
  });
  context.on("response", (response) => {
    if (response.url().includes("is-available") && response.status() >= 400) {
      tracker.failed.push({ url: response.url(), status: response.status() });
    }
  });
  return tracker;
};

const expectNoToast = async (page: Page) => {
  await expect(page.locator("[data-sonner-toast]")).toHaveCount(0);
};

const expectNoFailedAvailabilityChecks = (tracker: AvailabilityTracker) => {
  expect(tracker.failed).toEqual([]);
  for (const call of tracker.calls) {
    expect(typeof call.body.userInput, JSON.stringify(call.body)).toBe("string");
    expect(String(call.body.userInput).trim().length).toBeGreaterThan(0);
  }
};

const createLink = (scope: "space" | "tenant" | "platform", app?: string) => {
  const target = {
    space: { path: "configure/vault", entity: "vault" },
    tenant: { path: "tenant/credentials", entity: "tenantVaultCredential" },
    platform: { path: "sa/credentials", entity: "platformVaultCredential" },
  }[scope];
  const params = new URLSearchParams({
    e: target.entity,
    ca: "create",
    rid: randomUUID(),
  });
  if (app) params.set("app", app);
  return `${target.path}?${params.toString()}`;
};

const openPopup = async (context: BrowserContext, trigger: () => Promise<void>) => {
  const popupPromise = context.waitForEvent("page");
  await trigger();
  const popup = await popupPromise;
  await popup.waitForLoadState("domcontentloaded");
  await expect(popup.getByRole("dialog")).toBeVisible({ timeout: 30_000 });
  return popup;
};

const expectPrefilledName = async (page: Page, expectedName: string, expectedAppLabel?: string) => {
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible({ timeout: 30_000 });
  if (expectedAppLabel) {
    await expect(dialog.getByRole("combobox").first()).toContainText(expectedAppLabel);
  }
  await expect(dialog.locator('input[name="name"]')).toHaveValue(expectedName);
  await expect(
    dialog.getByText(new RegExp(`^${expectedName} is (available|already taken)$`)),
  ).toBeVisible({ timeout: 20_000 });
  await expectNoToast(page);
};

const openDirect = async (
  page: Page,
  scope: "space" | "tenant" | "platform",
  app: string,
  expectedName: string,
  expectedAppLabel: string,
) => {
  await page.goto(createLink(scope, app));
  await expectPrefilledName(page, expectedName, expectedAppLabel);
};

const openFromButton = async (page: Page, path: string, appLabel: string) => {
  await page.goto(path);
  await page.getByRole("button", { name: "Add credential" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible({ timeout: 30_000 });
  await dialog.getByRole("option", { name: appLabel, exact: true }).click();
  return dialog;
};

test.beforeAll(async () => {
  api = await request.newContext();
  session = await loginAsAdmin(api);
});

test.afterAll(async () => {
  await api?.dispose();
});

test.beforeEach(async ({ context }) => {
  await connectContext(context);
});

test("AC1: the ElevenLabs model provider shortcut prefills eleven_labs without an error toast", async ({
  context,
  page,
}) => {
  test.setTimeout(120_000);
  const tracker = trackAvailability(context);

  await page.goto("tenant/model-providers/ElevenLabs");
  await page.getByRole("combobox", { name: "Credential" }).click();
  const popup = await openPopup(context, () =>
    page.getByText("Create credential", { exact: true }).click(),
  );

  await expectPrefilledName(popup, "eleven_labs", "ElevenLabs");
  expect(tracker.calls.some((call) => call.body.userInput === "eleven_labs")).toBe(true);
  expectNoFailedAvailabilityChecks(tracker);
});

test("AC2 and AC3: model provider types prefill curated defaults without error toasts", async ({
  context,
  page,
}) => {
  test.setTimeout(180_000);
  const tracker = trackAvailability(context);

  const providers: Array<[string, string, string]> = [
    ["Groq", "groq_api_key", "Groq"],
    ["Bedrock", "bedrock_aws_access_key", "Bedrock"],
    ["Mistral", "mistral_api_key", "Mistral"],
    ["OllamaCloud", "ollama_cloud_api_key", "Ollama Cloud"],
    ["Deepgram", "deepgram_credentials", "Deepgram"],
    ["OpenAI", "openai_api_key", "OpenAI"],
    ["Anthropic", "anthropic_api_key", "Anthropic"],
    ["GoogleGemini", "google_gemini", "Google Gemini"],
    ["OpenRouter", "open_router", "OpenRouter"],
  ];

  for (const [app, expectedName, expectedLabel] of providers) {
    await openDirect(page, "tenant", app, expectedName, expectedLabel);
    await page.goto("about:blank");
  }

  expectNoFailedAvailabilityChecks(tracker);
});

test("AC4 and AC5: space types and catalog-only integrations prefill defaults without error toasts", async ({
  context,
  page,
}) => {
  test.setTimeout(240_000);
  const tracker = trackAvailability(context);

  const providers: Array<[string, string, string]> = [
    ["AWS", "aws_access_key", "AWS"],
    ["GeneralCredentials", "general_credentials", "General credentials"],
    ["AzureStorage", "azure_storage", "Azure Storage"],
    ["ConnectionString", "connection_string", "Connection string"],
    ["CustomApiTool", "custom_api_tool", "Custom API tool"],
    ["Ably", "ably_credentials", "Ably"],
    ["Slack", "slack_credentials", "Slack"],
  ];

  for (const [app, expectedName, expectedLabel] of providers) {
    await openDirect(page, "space", app, expectedName, expectedLabel);
    await page.goto("about:blank");
  }

  expectNoFailedAvailabilityChecks(tracker);
});

test("AC6: a taken prefilled name stays taken when retyped and an available name saves", async ({
  context,
  page,
}) => {
  test.setTimeout(120_000);
  const TAKEN_NAME = "openai_api_key";
  const NEW_NAME = `e2e-1071-${RUN_ID}`;
  const tracker = trackAvailability(context);
  let createPayload: Record<string, unknown> | undefined;

  await context.route("**/workspace/api/tenant-vault-credential/is-available", async (route) => {
    const body = route.request().postDataJSON() as { userInput?: string };
    await route.fulfill(respond({ result: body.userInput !== TAKEN_NAME }));
  });
  await context.route("**/workspace/api/tenant-vault-credential", async (route) => {
    if (route.request().method() !== "POST") {
      await route.continue();
      return;
    }
    createPayload = route.request().postDataJSON() as Record<string, unknown>;
    await route.fulfill(respond({ id: "e2e-1071-created", ...createPayload }));
  });

  await page.goto(createLink("tenant", "OpenAI"));
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible({ timeout: 30_000 });
  const nameInput = dialog.locator('input[name="name"]');
  await expect(nameInput).toHaveValue(TAKEN_NAME);
  await expect(dialog.getByText(`${TAKEN_NAME} is already taken`)).toBeVisible({
    timeout: 20_000,
  });
  await expectNoToast(page);
  const submit = dialog.getByRole("button", { name: "Create credential" });
  await expect(submit).toBeDisabled();

  await nameInput.fill(NEW_NAME);
  await expect(dialog.getByText(`${NEW_NAME} is available`)).toBeVisible({ timeout: 20_000 });

  await nameInput.fill(TAKEN_NAME);
  await expect(dialog.getByText(`${TAKEN_NAME} is already taken`)).toBeVisible({
    timeout: 20_000,
  });
  await expect(submit).toBeDisabled();

  await nameInput.fill(NEW_NAME);
  await expect(dialog.getByText(`${NEW_NAME} is available`)).toBeVisible({ timeout: 20_000 });
  await dialog.getByLabel("API Key").fill("sk-e2e-test");
  await expect(submit).toBeEnabled();
  await submit.click();

  await expect(dialog).toHaveCount(0, { timeout: 15_000 });
  expect(createPayload?.name).toBe(NEW_NAME);
  expect(createPayload?.type).toBe("OpenAI");
  expectNoFailedAvailabilityChecks(tracker);
});

test("AC7: direct create entries, the credential picker and voice telephony prefill defaults", async ({
  context,
  page,
}) => {
  test.setTimeout(180_000);
  const tracker = trackAvailability(context);

  const vaultDialog = await openFromButton(page, "configure/vault", "OpenAI");
  await expectPrefilledName(page, "openai_api_key", "OpenAI");
  await expect(vaultDialog).toBeVisible();

  const tenantDialog = await openFromButton(page, "tenant/credentials", "Anthropic");
  await expectPrefilledName(page, "anthropic_api_key", "Anthropic");
  await expect(tenantDialog).toBeVisible();

  const platformDialog = await openFromButton(page, "sa/credentials", "OpenRouter");
  await expectPrefilledName(page, "open_router", "OpenRouter");
  await expect(platformDialog).toBeVisible();

  await page.goto("configure/queues");
  await page.getByRole("button", { name: "Create" }).click();
  const queueDialog = page.getByRole("dialog");
  await expect(queueDialog).toBeVisible({ timeout: 30_000 });
  await queueDialog.getByRole("combobox", { name: "Credential" }).click();
  const pickerPopup = await openPopup(context, () =>
    page.getByText("Create credential", { exact: true }).click(),
  );
  await expectPrefilledName(pickerPopup, "outlook_credentials", "Outlook");
  await pickerPopup.close();

  await page.goto("tenant/telephony/twilio");
  const voicePopup = await openPopup(context, () =>
    page.getByRole("button", { name: "Add a Twilio credential" }).click(),
  );
  await expectPrefilledName(voicePopup, "twilio_auth_token", "Twilio");
  await voicePopup.close();

  expectNoFailedAvailabilityChecks(tracker);
});

test("AC7: the tool wizard create shortcut prefills custom_api_tool", async ({ context, page }) => {
  test.setTimeout(120_000);
  const tracker = trackAvailability(context);
  const toolName = `e2e-1071-tool-${RUN_ID}`;

  await page.goto("configure/tools");
  await page.getByRole("button", { name: "Create tool" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible({ timeout: 30_000 });

  await dialog.getByLabel("Name").first().fill(toolName);
  await dialog.getByLabel("Base URL").fill("https://api.example.com");
  await dialog.getByRole("button", { name: "Create method" }).click();
  await dialog.getByLabel("Name").last().fill("list_items");
  await dialog.getByLabel("Endpoint").fill("/items");
  await dialog.getByRole("button", { name: "Create method" }).last().click();
  await expect(dialog.getByText(`${toolName} is available`)).toBeVisible({
    timeout: 20_000,
  });
  await dialog.getByRole("button", { name: "Next" }).click();

  await dialog.getByRole("combobox", { name: "Credential" }).click();
  const popup = await openPopup(context, () =>
    page.getByText("Create credential", { exact: true }).click(),
  );
  await expectPrefilledName(popup, "custom_api_tool", "Custom API tool");
  expectNoFailedAvailabilityChecks(tracker);
});
