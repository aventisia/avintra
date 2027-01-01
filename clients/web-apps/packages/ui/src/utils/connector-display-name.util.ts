const CONNECTOR_DISPLAY_NAMES = new Map([
  ["excel", "Microsoft Excel"],
  ["outlook", "Microsoft Outlook"],
  ["sharepoint", "Microsoft SharePoint"],
  ["onedrive", "Microsoft OneDrive"],
  ["avintra_queues", "Avintra Queues"],
  ["avintra_m365_outlook", "Microsoft Outlook (application access)"],
  ["avintra_m365_sharepoint", "Microsoft SharePoint (application access)"],
]);

/**
 * Returns the name the UI shows for a library connector; custom tools keep the name their author gave them.
 */
export function getConnectorDisplayName(name: string, type?: string): string {
  if (type === "Custom") return name;
  return CONNECTOR_DISPLAY_NAMES.get(name.toLowerCase()) ?? name;
}
