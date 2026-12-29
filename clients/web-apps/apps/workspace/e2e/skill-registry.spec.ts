import { type APIRequestContext, type Page, expect, request, test } from "@playwright/test";

import {
  EMAIL,
  type Session,
  WORKSPACE_API,
  connectPage,
  getApiHeaders,
  loginAsAdmin,
} from "./support/session";

const RUN_ID = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
const PERSONAL_NAME = `e2e-personal-${RUN_ID}`;
const PERSONAL_RENAMED = `${PERSONAL_NAME}-renamed`;
const PERSONAL_DESCRIPTION = "E2E personal description";
const METADATA_DESCRIPTION = "E2E metadata description";
const AC4_DESCRIPTION = "E2E edited list description";
const DELETE_NAME = `e2e-delete-${RUN_ID}`;
const ENV_STORAGE_KEY = `configure-env:${EMAIL}`;

type MockSkill = {
  id: string;
  name: string;
  description: string;
  type: "Platform" | "Custom";
  accessLevel: "View" | "Personal";
  isTenantWideAccess: boolean;
  isResourceAccessRestricted: boolean;
  isDisabled: boolean;
  createdBy: string;
  createdOn: string;
  fileCount: number;
  isGlobal: boolean;
  isActive: boolean;
  isTenantDisabled: boolean;
};

const mockSkill = (overrides: Partial<MockSkill> & Pick<MockSkill, "id" | "name">): MockSkill => ({
  description: "Library skill description",
  type: "Platform",
  accessLevel: "View",
  isTenantWideAccess: false,
  isResourceAccessRestricted: false,
  isDisabled: false,
  createdBy: "Platform",
  createdOn: new Date().toISOString(),
  fileCount: 0,
  isGlobal: true,
  isActive: true,
  isTenantDisabled: false,
  ...overrides,
});

const READONLY_SKILL = mockSkill({
  id: "11111111-1111-4111-8111-111111111111",
  name: "E2E Read-only Library",
  isGlobal: true,
});

const PROD_SKILL = mockSkill({
  id: "22222222-2222-4222-8222-222222222222",
  name: "E2E Prod Custom Skill",
  type: "Custom",
  accessLevel: "Personal",
  isGlobal: false,
});

const TENANT_LIBRARY_SKILL = mockSkill({
  id: "33333333-3333-4333-8333-333333333333",
  name: "E2E Tenant Library",
  isGlobal: false,
});

const GLOBAL_LIBRARY_SKILL = mockSkill({
  id: "44444444-4444-4444-8444-444444444444",
  name: "E2E Global Library",
});

const DISABLED_LIBRARY_SKILL = mockSkill({
  id: "55555555-5555-4555-8555-555555555555",
  name: "E2E Disabled Library",
  isActive: false,
  isTenantDisabled: true,
});

const MOCK_FILES = [
  { id: "a0000000-0000-4000-8000-000000000001", fileName: "SKILL.md", fileType: "markdown" },
  { id: "a0000000-0000-4000-8000-000000000002", fileName: "scripts/run.py", fileType: "python" },
];

const MOCK_CONTENTS: Record<string, string> = {
  [MOCK_FILES[0].id]:
    `---\nname: ${READONLY_SKILL.name}\ndescription: Mock skill\n---\n# Read-only preview body`,
  [MOCK_FILES[1].id]: 'print("mock")\n',
};

const respond = (data: unknown) => ({
  json: { data, message: "", statusCode: 200 },
});

let api: APIRequestContext;
let session: Session;
let personalSkillId = "";
let deleteSkillId = "";
let scriptFileId = "";

const apiHeaders = () => getApiHeaders(session);

const createSkill = async (name: string, description: string) => {
  const response = await api.post(`${WORKSPACE_API}/api/skill-registry`, {
    data: {
      name,
      description,
      isGlobal: false,
      isTenantWideAccess: false,
      isActive: true,
      isDisabled: false,
    },
    headers: apiHeaders(),
  });
  expect(response.ok()).toBeTruthy();

  return (await response.json()).data.id as string;
};

const createFile = async (skillId: string, fileName: string, content: string, fileType: string) => {
  const response = await api.post(`${WORKSPACE_API}/api/skill-registry/${skillId}/files`, {
    data: { fileName, content, fileType },
    headers: apiHeaders(),
  });
  expect(response.ok()).toBeTruthy();

  return (await response.json()).data.id as string;
};

const deleteSkillThroughApi = async (skillId: string) => {
  if (!skillId) return;
  const listResponse = await api.get(`${WORKSPACE_API}/api/skill-registry/list`, {
    headers: apiHeaders(),
  });
  expect(listResponse.ok()).toBeTruthy();
  const exists = ((await listResponse.json()).data as { id?: string }[]).some(
    (skill) => skill.id === skillId,
  );
  if (!exists) return;
  const response = await api.delete(`${WORKSPACE_API}/api/skill-registry/${skillId}`, {
    headers: apiHeaders(),
  });
  expect(response.ok()).toBeTruthy();
};

/** Keeps the page signed in across full reloads without rotating the shared refresh token. */
const connectStablePage = async (page: Page) => {
  await connectPage(page, session);
  await page.route("**/accounts/api/me/refresh-session", (route) =>
    route.fulfill({
      json: { data: session.userSession, message: "", statusCode: 200 },
    }),
  );
};

const mockSkillDetails = async (page: Page, skill: MockSkill) => {
  await page.route(`**/workspace/api/skill-registry/${skill.id}**`, (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith(`/skill-registry/${skill.id}`)) {
      return route.fulfill(respond(skill));
    }
    if (path.endsWith(`/skill-registry/${skill.id}/files`)) {
      return route.fulfill(respond(MOCK_FILES));
    }
    const fileId = path.split("/").pop() ?? "";
    if (path.includes(`/skill-registry/${skill.id}/files/`) && MOCK_CONTENTS[fileId]) {
      const file = MOCK_FILES.find((candidate) => candidate.id === fileId);
      if (file) {
        return route.fulfill(
          respond({ ...file, content: MOCK_CONTENTS[fileId], isRunnable: false }),
        );
      }
    }
    return route.fulfill({ status: 404 });
  });
};

const mockPlatformCatalog = async (page: Page) => {
  await page.route("**/workspace/api/skill-registry/platform**", (route) => {
    const includeDisabled =
      new URL(route.request().url()).searchParams.get("includeDisabled") === "true";
    const catalog = [
      TENANT_LIBRARY_SKILL,
      GLOBAL_LIBRARY_SKILL,
      ...(includeDisabled ? [DISABLED_LIBRARY_SKILL] : []),
    ];
    return route.fulfill(respond(catalog));
  });
};

const personalCard = (page: Page) =>
  page.locator(`a[href*="/configure/skill-registry/${personalSkillId}"]`);

const trackSkillListRequests = (page: Page) => {
  const requests = { list: 0, platform: 0 };
  page.on("request", (request) => {
    const url = request.url();
    if (url.includes("/api/skill-registry/list")) requests.list += 1;
    if (url.includes("/api/skill-registry/platform")) requests.platform += 1;
  });
  return requests;
};

test.beforeAll(async () => {
  api = await request.newContext();
  session = await loginAsAdmin(api);

  personalSkillId = await createSkill(PERSONAL_NAME, PERSONAL_DESCRIPTION);
  await createFile(
    personalSkillId,
    "SKILL.md",
    `---\nname: ${PERSONAL_NAME}\ndescription: ${PERSONAL_DESCRIPTION}\n---\n# Fixture heading\n\nPreview body.`,
    "markdown",
  );
  await createFile(personalSkillId, "notes.md", "# Notes\n\nReference notes.", "markdown");
  scriptFileId = await createFile(personalSkillId, "scripts/run.py", 'print("hello")\n', "python");

  deleteSkillId = await createSkill(DELETE_NAME, "E2E delete fixture");
});

test.afterAll(async () => {
  if (!api) return;

  try {
    await deleteSkillThroughApi(personalSkillId);
    await deleteSkillThroughApi(deleteSkillId);
  } finally {
    await api.dispose();
  }
});

test("AC1-AC3: details open in preview, managers edit and save, and no Edit skill action remains", async ({
  page,
}) => {
  test.setTimeout(120_000);
  await connectStablePage(page);
  await page.goto(`configure/skill-registry/${personalSkillId}?skill=${PERSONAL_NAME}`);

  await expect(page.getByRole("heading", { name: "Fixture heading" })).toBeVisible();
  await expect(page.getByText(`name: ${PERSONAL_NAME}`)).toBeVisible();
  const headerActions = page.getByRole("button", { name: "Download" }).locator("..");
  await expect(headerActions.getByRole("button", { name: "Add file" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add file" })).toHaveCount(1);
  await expect(page.getByRole("button", { name: "Open skill actions" })).toHaveCount(0);
  await expect(page.getByRole("tab", { name: "Preview" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("button", { name: "Edit skill" })).toHaveCount(0);

  await page.getByRole("treeitem", { name: /run\.py/ }).click();
  await expect(page.getByText("scripts/run.py", { exact: true })).toBeVisible();
  const editor = page.locator(".cm-content");
  await expect(editor).toHaveAttribute("contenteditable", "false");
  await expect(page.getByRole("tab", { name: "Preview" })).toHaveAttribute("aria-selected", "true");

  await page.getByRole("tab", { name: "Edit" }).click();
  await expect(editor).toHaveAttribute("contenteditable", "true");
  await editor.click();
  await page.keyboard.press("Control+End");
  await page.keyboard.type("\n# edited through UI");
  await expect(page.getByText("Unsaved changes", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Unsaved changes", { exact: true })).toHaveCount(0);

  const savedFile = await api.get(
    `${WORKSPACE_API}/api/skill-registry/${personalSkillId}/files/${scriptFileId}`,
    { headers: apiHeaders() },
  );
  expect((await savedFile.json()).data.content).toContain("edited through UI");

  await editor.click();
  await page.keyboard.type("\n# discarded edit");
  await expect(page.getByText("Unsaved changes", { exact: true })).toBeVisible();
  await page.getByRole("treeitem", { name: /SKILL\.md/ }).click();
  await expect(page.getByText("Discard changes?")).toBeVisible();
  await page.getByRole("button", { name: "Yes, discard changes" }).click();
  await expect(page.getByRole("heading", { name: "Fixture heading" })).toBeVisible();
  await expect(page.getByText("Unsaved changes", { exact: true })).toHaveCount(0);

  await page.getByRole("tab", { name: "Edit" }).click();
  await page.locator(".cm-content").click();
  await page.keyboard.press("Control+A");
  await page.keyboard.insertText(
    `---\nname: ${PERSONAL_RENAMED}\ndescription: ${METADATA_DESCRIPTION}\n---\n# Fixture heading\n\nPreview body.`,
  );
  await expect(page.getByText("Unsaved changes", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("heading", { name: PERSONAL_RENAMED })).toBeVisible();
  await expect(page).toHaveTitle(new RegExp(PERSONAL_RENAMED));

  await page.goto("configure/skill-registry");
  await expect(personalCard(page)).toContainText(PERSONAL_RENAMED);
  await expect(personalCard(page)).toContainText(METADATA_DESCRIPTION);
});

test("AC2: read-only viewers get preview only and no edit controls", async ({ page }) => {
  test.setTimeout(120_000);
  await connectStablePage(page);
  await mockSkillDetails(page, READONLY_SKILL);
  await page.goto(`configure/skill-registry/${READONLY_SKILL.id}?skill=${READONLY_SKILL.name}`);

  await expect(page.getByRole("heading", { name: "Read-only preview body" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Edit" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Save changes" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Add file" })).toHaveCount(0);

  await page.getByRole("treeitem", { name: /run\.py/ }).click();
  await expect(page.locator(".cm-content")).toHaveAttribute("contenteditable", "false");
  await expect(page.getByRole("tab", { name: "Edit" })).toHaveCount(0);
});

test("AC2: Prod-locked managers get preview only and cannot edit or save", async ({ page }) => {
  test.setTimeout(120_000);
  await page.addInitScript((key) => {
    localStorage.setItem(key, JSON.stringify({ state: { env: "prod" }, version: 0 }));
  }, ENV_STORAGE_KEY);
  await connectStablePage(page);
  await mockSkillDetails(page, PROD_SKILL);
  await page.goto(`configure/skill-registry/${PROD_SKILL.id}?skill=${PROD_SKILL.name}`);

  await expect(page.getByRole("heading", { name: "Read-only preview body" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Edit" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Save changes" })).toBeDisabled();
  const headerActions = page.getByRole("button", { name: "Download" }).locator("..");
  await expect(headerActions.getByRole("button", { name: "Add file" })).toBeDisabled();

  await page.getByRole("treeitem", { name: /run\.py/ }).click();
  await expect(page.locator(".cm-content")).toHaveAttribute("contenteditable", "false");
  await expect(page.getByRole("tab", { name: "Edit" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Save changes" })).toBeDisabled();
});

test("AC4-AC5: All stays on personal skills after CRUD while Library pages load the catalog", async ({
  page,
}) => {
  test.setTimeout(120_000);
  const requests = trackSkillListRequests(page);
  await connectStablePage(page);
  await mockPlatformCatalog(page);

  await page.goto("configure/skill-registry");
  await expect(personalCard(page)).toBeVisible();
  await expect(page.getByText(GLOBAL_LIBRARY_SKILL.name, { exact: true })).toHaveCount(0);

  await personalCard(page).getByRole("button", { name: "Open skill actions" }).click();
  await page.getByRole("menuitem", { name: "Edit" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Description").fill(AC4_DESCRIPTION);
  const listRequestsBeforeEdit = requests.list;
  const platformRequestsBeforeEdit = requests.platform;
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(dialog).toBeHidden();
  await expect(personalCard(page)).toContainText(AC4_DESCRIPTION);
  await expect.poll(() => requests.list).toBeGreaterThan(listRequestsBeforeEdit);
  expect(requests.platform).toBe(platformRequestsBeforeEdit);
  await expect(page.getByText(GLOBAL_LIBRARY_SKILL.name, { exact: true })).toHaveCount(0);

  await page.getByRole("tab", { name: "Library" }).click();
  await expect(page.getByText(GLOBAL_LIBRARY_SKILL.name, { exact: true })).toBeVisible();
  await expect(page.getByText(TENANT_LIBRARY_SKILL.name, { exact: true })).toBeVisible();
  await expect(page.getByText(DISABLED_LIBRARY_SKILL.name, { exact: true })).toHaveCount(0);
  await expect(personalCard(page)).toHaveCount(0);

  await page.getByRole("tab", { name: "All" }).click();
  await expect(personalCard(page)).toBeVisible();
  await expect(page.getByText(GLOBAL_LIBRARY_SKILL.name, { exact: true })).toHaveCount(0);

  await page.reload();
  await expect(personalCard(page)).toBeVisible();
  await expect(page.getByText(GLOBAL_LIBRARY_SKILL.name, { exact: true })).toHaveCount(0);

  await page.goto("tenant/skills-library?tab=tenant");
  await expect(page.getByText(TENANT_LIBRARY_SKILL.name, { exact: true })).toBeVisible();
  await expect(page.getByText(GLOBAL_LIBRARY_SKILL.name, { exact: true })).toHaveCount(0);

  await page.getByRole("tab", { name: "Platform" }).click();
  await expect(page.getByText(GLOBAL_LIBRARY_SKILL.name, { exact: true })).toBeVisible();
  const tenantDisabledCard = page
    .getByText(DISABLED_LIBRARY_SKILL.name, { exact: true })
    .locator("xpath=ancestor::a");
  await expect(tenantDisabledCard).toBeVisible();
  await expect(tenantDisabledCard).toContainText("Disabled");

  await page.goto("sa/skills-library");
  await expect(page.getByText(GLOBAL_LIBRARY_SKILL.name, { exact: true })).toBeVisible();
  const platformDisabledCard = page
    .getByText(DISABLED_LIBRARY_SKILL.name, { exact: true })
    .locator("xpath=ancestor::a");
  await expect(platformDisabledCard).toBeVisible();
  await expect(platformDisabledCard).toContainText("Disabled");
  await expect(page.getByText(TENANT_LIBRARY_SKILL.name, { exact: true })).toHaveCount(0);
});

test("AC4: deleting a skill keeps the All tab on personal skills", async ({ page }) => {
  test.setTimeout(120_000);
  const requests = trackSkillListRequests(page);
  await connectStablePage(page);
  await mockPlatformCatalog(page);
  await page.goto("configure/skill-registry");

  const card = page.locator(`a[href*="/configure/skill-registry/${deleteSkillId}"]`);
  await expect(card).toBeVisible();
  await card.getByRole("button", { name: "Open skill actions" }).click();
  await page.getByRole("menuitem", { name: "Delete" }).click();
  const alert = page.getByRole("alertdialog");
  await expect(alert).toBeVisible();
  const listRequestsBeforeDelete = requests.list;
  const platformRequestsBeforeDelete = requests.platform;
  await alert.getByRole("button", { name: "Yes, delete" }).click();
  await expect(card).toHaveCount(0);
  await expect.poll(() => requests.list).toBeGreaterThan(listRequestsBeforeDelete);
  expect(requests.platform).toBe(platformRequestsBeforeDelete);
  await expect(page.getByText(GLOBAL_LIBRARY_SKILL.name, { exact: true })).toHaveCount(0);
});
