import { type ConnectorToolDto } from "../dtos/connector-tool.dto";
import { ToolAuthenticationTypeEnum } from "../enums/tool-authentication-type-enum";

type ConnectorAuth = Pick<ConnectorToolDto, "authenticationType" | "credentialType">;

/** True when the connector needs an attached credential before it can be used. */
export const connectorNeedsCredential = (connector: ConnectorAuth) =>
  connector.authenticationType !== ToolAuthenticationTypeEnum.None &&
  Boolean(connector.credentialType);

/** True when an added connector has everything it needs to run in Home chat. */
export const isConnectorReady = (
  connector?: (ConnectorAuth & Pick<ConnectorToolDto, "isAdded" | "credentialId">) | null,
) =>
  Boolean(connector?.isAdded) &&
  (Boolean(connector?.credentialId) || !connectorNeedsCredential(connector!));
