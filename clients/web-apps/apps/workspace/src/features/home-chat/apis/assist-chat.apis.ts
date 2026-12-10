import { type IHttpResponse } from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";

import { getSpaceHeaders } from "@/utils/space-headers";

import { type AssistChatAgentDto } from "../dtos/assist-chat-agent.dto";

const baseAPIURL = `${import.meta.env.VITE_WORKSPACE_API_PATH}/assist-chat`;

/** Gets a published chat agent's name, description, configured model and default actions for a Home chat. */
export const getChatAgent = (flowVersionId: string) =>
  axiosInstance
    .get<IHttpResponse<AssistChatAgentDto>>(`${baseAPIURL}/${flowVersionId}`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
