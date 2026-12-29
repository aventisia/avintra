/**
 * Usage:
 *   npm run test:chat
 */
import assert from "node:assert/strict";
import { ApiError } from "corsair/http";
import { composeChatMessages } from "./chat-messages.js";
import { testConnection } from "./connection-test.js";
import { corsairSchemaToDcpFields } from "./dcp-generator/schema-to-fields.js";

const schema = {
  kind: "object",
  fields: {
    messages: {
      kind: "array",
      items: { kind: "object", fields: { role: { kind: "string", enum: ["system", "user"] }, content: { kind: "unknown" } } },
    },
    n: { kind: "number", optional: true },
    store: { kind: "boolean", optional: true },
    effort: { kind: "string", optional: true, enum: ["minimal", "low"] },
  },
};

const fields = corsairSchemaToDcpFields(schema, "Input");
assert.deepEqual(
  fields.map((f) => [f.name, f.defaultValue]),
  [["systemPrompt", ""], ["userPrompt", ""], ["messages", []], ["n", ""], ["store", ""], ["effort", ""]],
);

assert.deepEqual(composeChatMessages(schema, { systemPrompt: "s", userPrompt: "u", n: 1 }), {
  n: 1,
  messages: [{ role: "system", content: "s" }, { role: "user", content: "u" }],
});
assert.deepEqual(composeChatMessages(schema, { userPrompt: "u", messages: ["earlier"] }).messages, [
  "earlier",
  { role: "user", content: "u" },
]);
assert.deepEqual(composeChatMessages(schema, {}), {});

const rejected = () => {
  throw new ApiError({ url: "u", method: "GET" } as any, { url: "u", status: 401, statusText: "", body: {}, ok: false }, "no");
};
assert.equal((await testConnection({ state: "connected", isOAuth: false })).status, "NotTestable");
assert.equal((await testConnection({ state: "connected", isOAuth: false, checkKey: async () => rejected() })).status, "Failed");
assert.equal((await testConnection({ state: "connected", isOAuth: false, checkKey: async () => [] })).status, "Connected");

console.log("chat-messages + connection-test tests passed");
