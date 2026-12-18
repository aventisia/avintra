import { createWorkspaceChatSessionHost } from "@avplatform/chat";

import { getSpaceHeaders } from "@/utils/space-headers";

export const workspaceChatSessionHost = createWorkspaceChatSessionHost(
  import.meta.env.VITE_WORKSPACE_API_PATH,
  getSpaceHeaders,
);
