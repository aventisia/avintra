import { TABLE_CN_ACTIONS_COLUMN_ID } from "@avplatform/ui/table-cn";
import { DialogCrudAction } from "@avplatform/ui/types";
import { BooksIcon } from "@phosphor-icons/react";
import { InitialTableState } from "@tanstack/react-table";

import { QueryTabItem } from "@/components/QueryTab";

import { columnVisibilityState } from "./column-visibility-state.constant";
import { columnVisibilityState as skillFilesColumnVisibilityState } from "./skill-files-column-visibility-state.constant";

/**
 * The unique key for the skill query to be used in the query client. ["skill"]
 */
const DATA_QUERY_KEY = ["skill"];
const DETAIL_DATA_QUERY_KEY = ["skill-details"];

/**
 * The heading for the skill table.
 */
const TABLE_HEADING = "Skills";

/**
 * The heading for the tenant skills library table.
 */
const TENANT_TABLE_HEADING = "Tenant skills library";

/**
 * The heading for the platform skills library table.
 */
const PLATFORM_TABLE_HEADING = "Platform skills library";

const SCOPE_HEADINGS = {
  space: TABLE_HEADING,
  tenant: TENANT_TABLE_HEADING,
  platform: PLATFORM_TABLE_HEADING,
} as const;

/**
 * Detail-page base paths per skill scope, used for row navigation.
 */
const SKILL_SCOPE_BASE_PATHS = {
  space: "/configure/skill-registry",
  tenant: "/tenant/skills-library",
  platform: "/sa/skills-library",
} as const;

const TABLE_KEY = "skill";
const DETAIL_TABLE_KEY = "skill-details";

/** Page sizes offered by the skill table, unchanged from the legacy table. */
const SKILL_PAGE_SIZE_OPTIONS = [10, 20, 50, 100, 200, 500, 1000];

const SKILL_INITIAL_STATE: InitialTableState = {
  pagination: { pageIndex: 0, pageSize: 50 },
  columnVisibility: columnVisibilityState,
};

/** Page sizes offered by the table, unchanged from the legacy table. */
const SKILL_FILES_PAGE_SIZE_OPTIONS = [10, 20, 50, 100, 200, 500, 1000];

const SKILL_FILES_ROW_LABELS = { singular: "file", plural: "files" };

const SKILL_FILES_INITIAL_STATE: InitialTableState = {
  pagination: { pageIndex: 0, pageSize: 50 },
  columnVisibility: skillFilesColumnVisibilityState,
  columnPinning: { right: [TABLE_CN_ACTIONS_COLUMN_ID] },
};

/**
 * Dialog entity keys per skill scope. The global CRUD dialog renders outside
 * the page's scope provider, so each scope registers its own entity whose
 * content wrapper provides the scope locally (mirrors vault credentials).
 */
const SKILL_DIALOG_ENTITIES = {
  space: "skill",
  tenant: "tenantSkill",
  platform: "platformSkill",
} as const;

/**
 * Key used for the query param in tables tab.
 */
const TABLE_TAB_QUERY_PARAM = "tab";

/**
 * Select value for the optional "No folder" choice in the create-skill folder picker.
 */
const NO_SKILL_FOLDER_VALUE = "none";

/**
 * Tabs to be used in tables tab.
 */
const TABLE_VIEW_TABS = [
  { label: "All", value: "all" },
  { label: "Library", value: "platform", icon: BooksIcon },
] as QueryTabItem[];

/**
 * Tabs for the tenant skills library: the tenant admin's own skills versus
 * the platform-provided skills, so the two sources stay distinguishable.
 */
const TENANT_VIEW_TABS = [
  { label: "Tenant", value: "tenant" },
  { label: "Platform", value: "platform", icon: BooksIcon },
] as QueryTabItem[];

const getDialogHeadingDescription = (crudAction: DialogCrudAction) => {
  switch (crudAction) {
    case "create":
      return { heading: "Create skill", description: "" };
    case "read":
      return { heading: "Skill", description: "" };
    case "update":
      return { heading: "Edit skill", description: "" };
    default:
      return { heading: "", description: "" };
  }
};

export {
  DATA_QUERY_KEY,
  DETAIL_DATA_QUERY_KEY,
  getDialogHeadingDescription,
  NO_SKILL_FOLDER_VALUE,
  PLATFORM_TABLE_HEADING,
  SCOPE_HEADINGS,
  SKILL_DIALOG_ENTITIES,
  SKILL_FILES_INITIAL_STATE,
  SKILL_FILES_PAGE_SIZE_OPTIONS,
  SKILL_FILES_ROW_LABELS,
  SKILL_INITIAL_STATE,
  SKILL_PAGE_SIZE_OPTIONS,
  SKILL_SCOPE_BASE_PATHS,
  TABLE_HEADING,
  TABLE_KEY,
  DETAIL_TABLE_KEY,
  TABLE_TAB_QUERY_PARAM,
  TABLE_VIEW_TABS,
  TENANT_TABLE_HEADING,
  TENANT_VIEW_TABS,
};
