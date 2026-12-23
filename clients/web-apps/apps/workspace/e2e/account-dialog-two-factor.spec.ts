import {
  type APIRequestContext,
  type Page,
  type Route,
  expect,
  request,
  test,
} from "@playwright/test";

import { type Session, connectPage, loginAsAdmin } from "./support/session";

const STATUS_ROUTE = "**/accounts/api/me/2fa-status";
const SETUP_EMAIL_CODE_ROUTE = "**/accounts/api/me/two-factor/setup/email-code";
const SETUP_ROUTE = "**/accounts/api/me/two-factor/setup";
const REPLACE_ROUTE = "**/accounts/api/me/two-factor/replace";
const CONFIRM_ROUTE = "**/accounts/api/me/two-factor/confirm";
const EMAIL_CODE_ROUTE = "**/accounts/api/me/two-factor/email-code";
const TURN_OFF_ROUTE = "**/accounts/api/me/two-factor/turn-off";

const SETUP_KEY = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP";
const NEW_SETUP_KEY = "NEWSECRETKEYNEWSECRETKEYNEWSECRET";
const ACCOUNT_LABEL = "admin@aventisia.com";
const EMAIL_CODE_ID = "11111111-1111-1111-1111-111111111111";

const OFF_STATUS = {
  twoFactorEnabled: false,
  workspaceRequiresTwoFactor: false,
  authenticatorEnrolled: false,
};
const ENROLLED_STATUS = {
  twoFactorEnabled: true,
  workspaceRequiresTwoFactor: false,
  authenticatorEnrolled: true,
};
const EMAIL_STATUS = {
  twoFactorEnabled: true,
  workspaceRequiresTwoFactor: false,
  authenticatorEnrolled: false,
};

const setupDto = (secretKey: string) => ({
  secretKey,
  otpauthUri: `otpauth://totp/Avintra:${encodeURIComponent(ACCOUNT_LABEL)}?secret=${secretKey}&issuer=Avintra`,
  accountLabel: ACCOUNT_LABEL,
});

const respondStatus = (status: unknown) => ({
  json: { data: status, message: "", statusCode: 200 },
});

const respondInvalidCode = (route: Route) =>
  route.fulfill({
    status: 400,
    contentType: "text/plain",
    body: "Failed to verify code. Please try again",
  });

let api: APIRequestContext;
let session: Session;

const accountDialogOf = (page: Page) =>
  page.getByRole("dialog").filter({ has: page.getByRole("tab", { name: "Profile" }) });

const openTwoFactorTab = async (page: Page) => {
  await page.goto("agents");
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("button", { name: "My account" }).click();
  const dialog = accountDialogOf(page);
  await expect(dialog).toBeVisible();
  await dialog.getByRole("tab", { name: "Two-factor" }).click();
  await expect(page).toHaveURL(/[?&]account=two-factor/);
  return dialog;
};

test.beforeEach(async ({ page }) => {
  api = await request.newContext();
  session = await loginAsAdmin(api);
  await connectPage(page, session);
});

test.afterEach(async () => {
  await api?.dispose();
});

test("Sets up an authenticator after confirming an email code, retries an invalid code and hides setup material after success", async ({
  page,
}) => {
  let currentStatus = OFF_STATUS;
  let confirmAttempt = 0;
  let setupEmailRequests = 0;
  const setupRequests: unknown[] = [];
  const confirmRequests: unknown[] = [];

  await page.route(STATUS_ROUTE, (route) => route.fulfill(respondStatus(currentStatus)));
  await page.route(SETUP_EMAIL_CODE_ROUTE, async (route) => {
    setupEmailRequests += 1;
    await route.fulfill({
      json: {
        data: {
          verificationCodeId: EMAIL_CODE_ID,
          email: ACCOUNT_LABEL,
          requestType: "TwoFactorSetup",
        },
        message: "Verification code has been sent to your email",
        statusCode: 200,
      },
    });
  });
  await page.route(SETUP_ROUTE, async (route) => {
    setupRequests.push(route.request().postDataJSON());
    await route.fulfill({
      json: { data: setupDto(SETUP_KEY), message: "Authenticator setup started", statusCode: 200 },
    });
  });
  await page.route(CONFIRM_ROUTE, async (route) => {
    confirmRequests.push(route.request().postDataJSON());
    confirmAttempt += 1;
    if (confirmAttempt === 1) {
      await respondInvalidCode(route);
      return;
    }
    currentStatus = ENROLLED_STATUS;
    await route.fulfill({
      json: { data: true, message: "Authenticator enrolled", statusCode: 200 },
    });
  });

  const dialog = await openTwoFactorTab(page);
  await expect(dialog.getByText("Off", { exact: true })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Turn off two-factor" })).toHaveCount(0);

  const setupEmailRequest = page.waitForRequest(SETUP_EMAIL_CODE_ROUTE);
  await dialog.getByRole("button", { name: "Set up authenticator" }).click();
  await setupEmailRequest;

  const panel = dialog.getByRole("tabpanel", { name: "Two-factor" });
  await expect(panel.getByText("Email code", { exact: true })).toBeVisible();
  await expect(
    panel.getByText(
      `Enter the 6-digit code we sent to ${ACCOUNT_LABEL} to start setting up your authenticator app.`,
    ),
  ).toBeVisible();

  const setupRequest = page.waitForRequest(SETUP_ROUTE);
  await dialog.getByLabel("6-digit code").fill("123456");
  await setupRequest;
  expect(setupRequests).toEqual([{ verificationCodeId: EMAIL_CODE_ID, secretCode: "123456" }]);

  await expect(panel.getByRole("img", { name: "Authenticator setup QR code" })).toBeVisible();
  await expect(panel.getByText(SETUP_KEY)).toBeVisible();
  await expect(panel.getByText(ACCOUNT_LABEL)).toBeVisible();

  const codeInput = dialog.getByLabel("6-digit code");
  await codeInput.fill("000000");
  await expect(panel.getByText("Failed to verify code. Please try again")).toBeVisible();
  await expect(panel.getByText(SETUP_KEY)).toBeVisible();

  await codeInput.fill("123456");

  await expect(dialog.getByText("Authenticator app", { exact: true })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Change authenticator" })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Turn off two-factor" })).toBeVisible();
  await expect(panel.getByText(SETUP_KEY)).toHaveCount(0);
  expect(setupEmailRequests).toBe(1);
  expect(confirmRequests).toEqual([{ secretCode: "000000" }, { secretCode: "123456" }]);
});

test("Changes the authenticator only after the current code and confirmation of the new code", async ({
  page,
}) => {
  let currentStatus = ENROLLED_STATUS;
  let replaceAttempt = 0;
  const replaceRequests: unknown[] = [];

  await page.route(STATUS_ROUTE, (route) => route.fulfill(respondStatus(currentStatus)));
  await page.route(REPLACE_ROUTE, async (route) => {
    replaceRequests.push(route.request().postDataJSON());
    replaceAttempt += 1;
    if (replaceAttempt === 1) {
      await respondInvalidCode(route);
      return;
    }
    await route.fulfill({
      json: {
        data: setupDto(NEW_SETUP_KEY),
        message: "Authenticator setup started",
        statusCode: 200,
      },
    });
  });
  await page.route(CONFIRM_ROUTE, async (route) => {
    expect(route.request().postDataJSON()).toEqual({ secretCode: "654321" });
    currentStatus = ENROLLED_STATUS;
    await route.fulfill({
      json: { data: true, message: "Authenticator enrolled", statusCode: 200 },
    });
  });

  const dialog = await openTwoFactorTab(page);
  await expect(dialog.getByText("Authenticator app", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "Change authenticator" }).click();
  await expect(dialog.getByText("Current authenticator code")).toBeVisible();

  const codeInput = dialog.getByLabel("6-digit code");
  await codeInput.fill("111111");
  await expect(dialog.getByText("Failed to verify code. Please try again")).toBeVisible();
  await expect(dialog.getByText(NEW_SETUP_KEY)).toHaveCount(0);

  await codeInput.fill("222222");
  const panel = dialog.getByRole("tabpanel", { name: "Two-factor" });
  await expect(panel.getByRole("img", { name: "Authenticator setup QR code" })).toBeVisible();
  await expect(panel.getByText(NEW_SETUP_KEY)).toBeVisible();

  await codeInput.fill("654321");

  await expect(dialog.getByText("Authenticator app", { exact: true })).toBeVisible();
  expect(replaceRequests).toEqual([{ secretCode: "111111" }, { secretCode: "222222" }]);
});

test("Workspace requirement labels the status and hides turn off", async ({ page }) => {
  const requiredEmailStatus = {
    twoFactorEnabled: true,
    workspaceRequiresTwoFactor: true,
    authenticatorEnrolled: false,
  };

  await page.route(STATUS_ROUTE, (route) => route.fulfill(respondStatus(requiredEmailStatus)));

  const dialog = await openTwoFactorTab(page);
  await expect(dialog.getByText("Required by workspace", { exact: true })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Set up authenticator" })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Turn off two-factor" })).toHaveCount(0);
});

test("Workspace requirement with an enrolled authenticator allows change but not turn off", async ({
  page,
}) => {
  const requiredEnrolledStatus = {
    twoFactorEnabled: true,
    workspaceRequiresTwoFactor: true,
    authenticatorEnrolled: true,
  };

  await page.route(STATUS_ROUTE, (route) => route.fulfill(respondStatus(requiredEnrolledStatus)));

  const dialog = await openTwoFactorTab(page);
  await expect(dialog.getByText("Required by workspace", { exact: true })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Change authenticator" })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Turn off two-factor" })).toHaveCount(0);
});

test("Turns off email-code two-factor with an emailed code", async ({ page }) => {
  let currentStatus = EMAIL_STATUS;
  let emailCodeRequests = 0;
  const turnOffRequests: unknown[] = [];

  await page.route(STATUS_ROUTE, (route) => route.fulfill(respondStatus(currentStatus)));
  await page.route(EMAIL_CODE_ROUTE, async (route) => {
    emailCodeRequests += 1;
    await route.fulfill({
      json: {
        data: { verificationCodeId: EMAIL_CODE_ID, email: ACCOUNT_LABEL, requestType: "TwoFA" },
        message: "Verification code sent",
        statusCode: 200,
      },
    });
  });
  await page.route(TURN_OFF_ROUTE, async (route) => {
    turnOffRequests.push(route.request().postDataJSON());
    currentStatus = OFF_STATUS;
    await route.fulfill({
      json: { data: true, message: "Two-factor authentication turned off", statusCode: 200 },
    });
  });

  const dialog = await openTwoFactorTab(page);
  await expect(dialog.getByText("Email codes", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "Turn off two-factor" }).click();

  await expect(dialog.getByText("Email code", { exact: true })).toBeVisible();
  expect(emailCodeRequests).toBe(1);

  await dialog.getByLabel("6-digit code").fill("222222");
  await expect(dialog.getByText("Off", { exact: true })).toBeVisible();
  expect(turnOffRequests).toEqual([{ secretCode: "222222", verificationCodeId: EMAIL_CODE_ID }]);
});

test("Turns off an enrolled authenticator with its current code and sends no email", async ({
  page,
}) => {
  let currentStatus = ENROLLED_STATUS;
  let emailCodeRequests = 0;
  const turnOffRequests: unknown[] = [];

  await page.route(STATUS_ROUTE, (route) => route.fulfill(respondStatus(currentStatus)));
  await page.route(EMAIL_CODE_ROUTE, async (route) => {
    emailCodeRequests += 1;
    await route.fulfill({
      status: 400,
      contentType: "text/plain",
      body: "Use your authenticator app code",
    });
  });
  await page.route(TURN_OFF_ROUTE, async (route) => {
    turnOffRequests.push(route.request().postDataJSON());
    currentStatus = OFF_STATUS;
    await route.fulfill({
      json: { data: true, message: "Two-factor authentication turned off", statusCode: 200 },
    });
  });

  const dialog = await openTwoFactorTab(page);
  await expect(dialog.getByText("Authenticator app", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "Turn off two-factor" }).click();

  await expect(dialog.getByText("Authenticator code", { exact: true })).toBeVisible();
  expect(emailCodeRequests).toBe(0);

  await dialog.getByLabel("6-digit code").fill("333333");
  await expect(dialog.getByText("Off", { exact: true })).toBeVisible();
  expect(turnOffRequests).toEqual([{ secretCode: "333333", verificationCodeId: null }]);
});
