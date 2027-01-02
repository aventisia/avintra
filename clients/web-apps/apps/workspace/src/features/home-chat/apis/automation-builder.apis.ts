import { type ChatSetupItem } from "@avplatform/chat";
import { type IHttpResponse } from "@avplatform/ui/dtos";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";
import { getConfigHeaders as getSpaceHeaders } from "@/utils/space-headers";

const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/automation-builder`;

export type AutomationBuildAvailability = {
  canCreate: boolean;
  reason?: string | null;
  models: { provider: string; model: string; name: string }[];
};

export type AutomationSetup = {
  automationId: string;
  versionId: string;
  versionNumber: number;
  name: string;
  revision: string;
  stillToSetUp: ChatSetupItem[];
};

/** Whether the signed-in user may create automations from chat, and with which models. */
export const getAutomationBuildAvailability = () =>
  axiosInstance
    .get<IHttpResponse<AutomationBuildAvailability>>(`${baseAPIURL}/availability`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data.data);

export const getAutomationSetup = (automationId: string) =>
  axiosInstance
    .get<IHttpResponse<AutomationSetup>>(`${baseAPIURL}/${automationId}/setup`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data.data);

/** Fills one setting of one step, refused when the automation changed since `revision`. */
export const setAutomationSetting = (
  automationId: string,
  revision: string,
  stepId: string,
  key: string,
  value: string,
) =>
  axiosInstance.post(
    `${baseAPIURL}/${automationId}/edit`,
    { revision, operations: [{ op: "change", stepId, settings: { [key]: value } }] },
    { headers: getSpaceHeaders() },
  );
