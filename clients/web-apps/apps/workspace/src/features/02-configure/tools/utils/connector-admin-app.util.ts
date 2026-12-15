import { type ConnectorToolDto } from "../dtos/connector-tool.dto";

/** True when the tool can only be connected through a tenant OAuth app. */
export const needsAdminOAuthApp = (connector: ConnectorToolDto) =>
  connector.supportsOAuth && !connector.supportsApiKey && !connector.tenantOAuthAppConfigured;
