import { type BrowserContext, type Page, expect, request, test } from "@playwright/test";

import {
  ACCOUNTS_API,
  type Session,
  WEB_ORIGIN,
  WORKSPACE_API,
  loginAsAdmin,
} from "./support/session";

const APP_ACCESS_LABEL = "Microsoft 365 (application access)";
const FIELDS: Array<[RegExp, string]> = [
  [/^Client Id/, "11111111-1111-1111-1111-111111111111"],
  [/^Client Secret/, "e2e-fake-secret"],
  [/^Directory \(tenant\) ID/, "22222222-2222-2222-2222-222222222222"],
];

let session: Session;
let createPayloads: Array<{ type?: string; data?: Record<string, string> }>;

const respond = (data: unknown) => ({ json: { data, message: "", statusCode: 200 } });

const connectContext = async (context: BrowserContext) => {
  await context.addCookies(session.cookies);
  for (const [app, api] of [
    ["workspace", WORKSPACE_API],
    ["accounts", ACCOUNTS_API],
  ]) {
    await context.route(`**/${app}/api/**`, async (route) => {
      const url = route.request().url().replace(`${WEB_ORIGIN}/${app}/api/`, `${api}/api/`);
      await route.fulfill({ response: await route.fetch({ url }) });
    });
  }
  await context.route("**/accounts/api/me/refresh-session", (route) =>
    route.fulfill(respond(session.userSession)),
  );
  await context.route("**/workspace/api/vault-credential/is-available", (route) =>
    route.fulfill(respond({ result: true })),
  );
  await context.route("**/workspace/api/vault-credential", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    createPayloads.push(route.request().postDataJSON());
    await route.fulfill(respond({ id: "00000000-0000-0000-0000-000000001138" }));
  });
};

const openCreateForm = async (page: Page, appLabel: string) => {
  await page.goto("configure/vault");
  await page.getByRole("button", { name: "Add credential" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("option", { name: appLabel, exact: true }).first().click();
  return dialog;
};

test.beforeAll(async () => {
  const api = await request.newContext();
  session = await loginAsAdmin(api);
  await api.dispose();
});

test.beforeEach(async ({ context }) => {
  createPayloads = [];
  await connectContext(context);
});

test("AC1 and AC2: the application access form needs all three values and opens no sign-in", async ({
  context,
  page,
}, testInfo) => {
  test.setTimeout(120_000);
  let openedWindows = 0;
  const dialog = await openCreateForm(page, APP_ACCESS_LABEL);
  context.on("page", () => openedWindows++);

  for (const [label] of FIELDS) await expect(dialog.getByLabel(label)).toBeVisible();
  await expect(dialog.getByText(/No one signs in/)).toBeVisible();
  await expect(dialog.getByText("OAuth redirect URL")).toHaveCount(0);
  await dialog.locator('input[name="name"]').fill("e2e-1138-app-access");
  await expect(dialog.getByText("e2e-1138-app-access is available")).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("ac1-application-access-form.png") });

  const submit = dialog.getByRole("button", { name: "Create credential" });
  for (const [empty] of FIELDS) {
    for (const [label, value] of FIELDS) {
      await dialog.getByLabel(label).fill(label === empty ? "" : value);
    }
    await submit.click();
    await expect(dialog.getByLabel(empty)).toHaveAttribute("aria-invalid", "true");
  }
  expect(createPayloads).toHaveLength(0);
  await page.screenshot({ path: testInfo.outputPath("ac1-empty-value-refused.png") });

  for (const [label, value] of FIELDS) await dialog.getByLabel(label).fill(value);
  await submit.click();

  await expect(dialog).toHaveCount(0);
  expect(createPayloads.map((payload) => payload.type)).toEqual(["Microsoft365Application"]);
  expect(openedWindows).toBe(0);
});

test("AC8: the delegated Outlook form says a person signs in", async ({ page }, testInfo) => {
  test.setTimeout(120_000);
  const dialog = await openCreateForm(page, "Microsoft Outlook");

  await expect(dialog.getByText("OAuth redirect URL")).toBeVisible();
  await expect(dialog.getByText(/Avintra then acts as you/)).toBeVisible();
  await expect(dialog.getByLabel("Directory (tenant) ID")).toHaveCount(0);
  await dialog.getByText(/Avintra then acts as you/).scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath("ac8-outlook-form.png") });
});
