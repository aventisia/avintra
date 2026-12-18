import { createWorkspaceChatSessionHost } from "@avplatform/chat";

import { getStudioSpaceHeaders } from "@/utils/space-headers";

export const studioChatSessionHost = createWorkspaceChatSessionHost(
  import.meta.env.VITE_WORKSPACE_API_PATH,
  getStudioSpaceHeaders,
);
