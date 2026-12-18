import { axiosInstance } from "@avplatform/ui/lib";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { createWorkspaceChatSessionHost } from "../chat-session-host.util";

vi.mock("@avplatform/ui/lib", () => ({
  axiosInstance: { get: vi.fn(), post: vi.fn(), put: vi.fn() },
}));

describe("createWorkspaceChatSessionHost", () => {
  beforeEach(() => vi.clearAllMocks());

  it("creates a conversation for the agent with the app's headers", async () => {
    vi.mocked(axiosInstance.post).mockResolvedValue({ data: { data: { id: "c1" } } });
    const host = createWorkspaceChatSessionHost("/api", () => ({ "x-space": "s1" }));

    await expect(host.createConversation("v1")).resolves.toEqual({ id: "c1" });
    expect(axiosInstance.post).toHaveBeenCalledWith(
      "/api/assist/conversations",
      { flowVersionId: "v1" },
      { headers: { "x-space": "s1" } },
    );
  });

  it("lists stored files as an empty list when the server returns none", async () => {
    vi.mocked(axiosInstance.get).mockResolvedValue({ data: { data: null } });
    const host = createWorkspaceChatSessionHost("/api", () => ({}));

    await expect(host.artifacts.list("c1")).resolves.toEqual([]);
    expect(axiosInstance.get).toHaveBeenCalledWith("/api/assist/chat-artifacts/list/c1", {
      headers: {},
    });
  });
});
