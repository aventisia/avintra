import { ComponentTypeEnum } from "../enums/component-type-enum";
import { ToolAuthenticationTypeEnum } from "../enums/tool-authentication-type-enum";

export type ConnectorApproval = "auto" | "human" | "blocked";

export interface ConnectorActionDto {
  action: string;
  approval: ConnectorApproval;
  method?: string | null;
  summary?: string | null;
  isReadOnly: boolean;
}

export interface ConnectorCredentialFieldDto {
  name: string;
  label: string;
  type: "text" | "password" | "textarea";
  required: boolean;
  description?: string | null;
  defaultValue?: string | null;
}

export interface ConnectorToolDto {
  userToolId?: string | null;
  toolId: string;
  type: ComponentTypeEnum;
  name: string;
  description?: string | null;
  icon?: string | null;
  iconUrl?: string | null;
  authenticationType?: ToolAuthenticationTypeEnum | null;
  credentialType?: string | null;
  supportsApiKey: boolean;
  supportsOAuth: boolean;
  tenantOAuthAppConfigured: boolean;
  isAdded: boolean;
  credentialId?: string | null;
  credentialName?: string | null;
  isPersonalCredential: boolean;
  authMethod?: string | null;
  credentialFields: ConnectorCredentialFieldDto[];
  connectionState:
    "Unsupported" | "NotConnected" | "Pending" | "Connected" | "ReconnectNeeded" | "OAuthAppNeeded";
  connectionErrorCode?: string | null;
  actions: ConnectorActionDto[];
}

export interface AddConnectorDto {
  platformToolId?: string;
  toolId?: string;
}

export interface ConnectConnectorDto {
  platformToolId?: string;
  toolId?: string;
  method: "oauth_2" | "api_key" | "bot_token" | "none";
  data?: Record<string, unknown>;
}

export interface ConnectorConnectionDto {
  userToolId: string;
  state: string;
  connectUrl?: string | null;
  errorCode?: string | null;
}
