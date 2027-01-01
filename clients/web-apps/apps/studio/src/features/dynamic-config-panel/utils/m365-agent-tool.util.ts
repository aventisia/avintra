const isMailboxAddress = (value: string): boolean => /^[^\s/\\?#%{}]+@[^\s/\\?#%{}]+$/.test(value);

const isSiteAddress = (value: string): boolean => {
  if (/[{}\s?#]/.test(value)) return false;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password;
  } catch {
    return false;
  }
};

const M365_AGENT_TOOLS = {
  avintra_m365_outlook: {
    credentialConnector: "M365/Outlook",
    addressLabel: "Mailboxes",
    addressNoun: "mailbox address",
    addressPlaceholder: "name@company.com",
    isAddress: isMailboxAddress,
  },
  avintra_m365_sharepoint: {
    credentialConnector: "M365/SharePoint",
    addressLabel: "Sites",
    addressNoun: "site address",
    addressPlaceholder: "https://company.sharepoint.com/sites/team",
    isAddress: isSiteAddress,
  },
} as const;

/** Returns how a built-in Microsoft 365 tool is configured, or undefined for any other tool. */
export const getM365AgentTool = (tool: string | undefined) =>
  M365_AGENT_TOOLS[tool as keyof typeof M365_AGENT_TOOLS];
