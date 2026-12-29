import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  getMyAgentQueues,
  getMyQueues,
  getNextQueuesWorkItem,
  getQueueByName,
  getQueueWorkItemById,
  getQueues,
  getQueuesWorkItemsList,
  routeQueuesWorkItem,
  updateQueuesWorkItem,
} from "../queues-table-apis";

const { get, put, getSpaceHeaders } = vi.hoisted(() => ({
  get: vi.fn(),
  put: vi.fn(),
  getSpaceHeaders: vi.fn<() => Record<string, string>>(() => ({})),
}));

vi.mock("@/react-toolkit/lib/axios-instance", () => ({
  axiosInstance: { get, put },
}));

vi.mock("@/utils/space-headers", () => ({
  getSpaceHeaders,
}));

describe("my-queues API prod headers", () => {
  beforeEach(() => {
    get.mockReset().mockResolvedValue({ data: { data: null, statusCode: 200, message: "" } });
    put.mockReset().mockResolvedValue({ data: { data: null, statusCode: 200, message: "" } });
    getSpaceHeaders.mockReset().mockReturnValue({ "X-Space-Id": "space-1" });
  });

  it("sends X-Env-Type: prod alongside space headers on Get Next Item", async () => {
    await getNextQueuesWorkItem("queue-1");

    expect(put).toHaveBeenCalledWith(
      expect.stringMatching(/\/queue\/workitem\/next$/),
      { queueId: "queue-1" },
      { headers: { "X-Space-Id": "space-1", "X-Env-Type": "prod" } },
    );
  });

  it("sends X-Env-Type: prod on queue lookups, work item updates, and routing", async () => {
    const expectedConfig = { headers: { "X-Space-Id": "space-1", "X-Env-Type": "prod" } };

    await getQueues();
    await getMyQueues();
    await getMyAgentQueues();
    await getQueueByName("invoice queue");
    await getQueuesWorkItemsList("queue-1");
    await getQueueWorkItemById("item-1");
    await updateQueuesWorkItem({ id: "item-1", queueId: "queue-1" });
    await routeQueuesWorkItem({ id: "item-1", queueName: "dest-queue" });

    expect(get).toHaveBeenCalledTimes(6);
    for (const call of get.mock.calls) {
      expect(call[1]).toEqual(expectedConfig);
    }

    expect(put).toHaveBeenCalledTimes(2);
    for (const call of put.mock.calls) {
      expect(call[2]).toEqual(expectedConfig);
    }
  });
});
