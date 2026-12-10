import { type IHttpResponse } from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";

import { getSpaceHeaders } from "@/utils/space-headers";

import { type HomeChatModelDto } from "../dtos/home-chat-model.dto";

const baseAPIURL = `${import.meta.env.VITE_WORKSPACE_API_PATH}/assist/chats/models`;

/** Retrieves the text models Home chat may offer to the current workspace member. */
export const getHomeChatModels = () =>
  axiosInstance
    .get<IHttpResponse<HomeChatModelDto[]>>(baseAPIURL, { headers: getSpaceHeaders() })
    .then((res) => res.data);
