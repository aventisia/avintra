import { type APIRequestContext, type Page, expect, request, test } from "@playwright/test";

import {
  ACCOUNTS_API,
  type Session,
  WEB_ORIGIN,
  connectPage,
  loginAsAdmin,
} from "./support/session";

const ROLE_CLAIM = "http://schemas.microsoft.com/ws/2008/06/identity/claims/role";

// The dev server compiles the app on the first request, which can outlast the default timeout.
test.setTimeout(120_000);

let api: APIRequestContext;
let session: Session;

const withClaims = (accessToken: string, claims: Record<string, unknown>) => {
  const [header, payload, signature] = accessToken.split(".");
  const current = JSON.parse(Buffer.from(payload, "base64url").toString());
  const rewritten = Buffer.from(JSON.stringify({ ...current, ...claims })).toString("base64url");

  return [header, rewritten, signature].join(".");
};

/** Signs in as a user whose token claims place the app in the given edition. */
const signInWithEdition = async (
  page: Page,
  deploymentType: "Commercial" | "Enterprise" | "Community",
  roles: string[],
) => {
  await connectPage(page, session);
  await page.route("**/accounts/api/me/refresh-session", async (route) => {
    const response = await route.fetch({
      url: route
        .request()
        .url()
        .replace(/^.*?\/accounts\/api\//, `${ACCOUNTS_API}/api/`),
    });
    const body = await response.json();

    await route.fulfill({
      response,
      json: {
        ...body,
        data: {
          ...body.data,
          accessToken: withClaims(body.data.accessToken, {
            [ROLE_CLAIM]: roles,
            type: deploymentType,
          }),
        },
      },
    });
  });
};

const openAdminConsole = async (page: Page) => {
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("button", { name: "Admin console" }).click();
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

for (const edition of ["Enterprise", "Community"] as const) {
  test(`${edition} deployment hides Library and Tenant Approvals from the menu and direct URLs`, async ({
    page,
  }) => {
    await signInWithEdition(page, edition, ["TD", "TA"]);
    await page.goto(`${WEB_ORIGIN}/workspace/agents`);

    await expect(page.getByRole("button", { name: "Account menu" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Library" })).toHaveCount(0);

    await openAdminConsole(page);
    await expect(page.getByRole("navigation", { name: "Admin console" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Approvals" })).toHaveCount(0);

    await page.goto(`${WEB_ORIGIN}/workspace/library`);
    await expect(page).not.toHaveURL(/\/library(?:\/|\?|#|$)/);
    await expect(page.getByRole("heading", { name: "Library" })).toHaveCount(0);

    await page.goto(`${WEB_ORIGIN}/workspace/tenant/approvals`);
    await expect(page).not.toHaveURL(/\/tenant\/approvals(?:\/|\?|#|$)/);
    await expect(page.getByRole("heading", { name: "Template Approvals" })).toHaveCount(0);
  });
}

test("A Commercial deployment keeps Library and Tenant Approvals", async ({ page }) => {
  await signInWithEdition(page, "Commercial", ["TD", "TA"]);
  await page.goto(`${WEB_ORIGIN}/workspace/agents`);

  await expect(page.getByRole("link", { name: "Library" })).toBeVisible();

  await openAdminConsole(page);
  await expect(page.getByRole("navigation", { name: "Admin console" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Approvals" })).toBeVisible();

  await page.goto(`${WEB_ORIGIN}/workspace/library`);
  await expect(page.getByRole("heading", { name: "Library" })).toBeVisible();

  await page.goto(`${WEB_ORIGIN}/workspace/tenant/approvals`);
  await expect(page.getByRole("heading", { name: "Template Approvals" })).toBeVisible();
});
