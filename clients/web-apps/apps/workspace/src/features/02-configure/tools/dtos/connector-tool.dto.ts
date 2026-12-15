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
  actions: ConnectorActionDto[];
}

export interface AddConnectorDto {
  platformToolId?: string;
  toolId?: string;
}

export interface PersonalCredentialDto {
  id?: string;
  name: string;
  type: string;
  data?: Record<string, unknown>;
  /** Returned when an OAuth credential was created and consent should start. */
  oauthConnectUrl?: string;
}
