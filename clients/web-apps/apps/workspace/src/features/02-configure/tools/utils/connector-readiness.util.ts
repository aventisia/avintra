import { type ConnectorConnectionDto, type ConnectorToolDto } from "../dtos/connector-tool.dto";
import { ToolAuthenticationTypeEnum } from "../enums/tool-authentication-type-enum";

type ConnectorAuth = Pick<ConnectorToolDto, "authenticationType" | "credentialType">;

/** True when the connector needs an attached credential before it can be used. */
export const connectorNeedsCredential = (connector: ConnectorAuth) =>
  connector.authenticationType !== ToolAuthenticationTypeEnum.None &&
  Boolean(connector.credentialType);

/** True when an added connector has everything it needs to run in Home chat. */
export const isConnectorReady = (
  connector?: Pick<ConnectorToolDto, "isAdded" | "connectionState" | "credentialId"> | null,
) => Boolean(connector?.isAdded) && connector?.connectionState === "Connected";

/** True when the stored connection uses a replaceable API key or bot token. */
export const isKeyAuthMethod = (method?: string | null) =>
  method === "api_key" || method === "bot_token";

/** True when a connected connector's credential is a key the user can replace or remove. */
export const isKeyConnector = (
  connector?: Pick<ConnectorToolDto, "authMethod" | "connectionState"> | null,
) => connector?.connectionState === "Connected" && isKeyAuthMethod(connector.authMethod);

/** Returns a user-facing problem when a connection response is not fully connected. */
export const connectorConnectionIssue = (
  connection?: Pick<ConnectorConnectionDto, "state" | "errorCode"> | null,
): string | null => {
  if (!connection) return "The connector status could not be read.";
  if (connection.errorCode === "cleanup_pending") {
    return "The previous credential cleanup is still pending. Retry or disconnect the connector.";
  }
  if (connection.errorCode) return connection.errorCode.replaceAll("_", " ");
  return connection.state.toLowerCase() === "connected"
    ? null
    : "The connector did not reach the connected state.";
};
