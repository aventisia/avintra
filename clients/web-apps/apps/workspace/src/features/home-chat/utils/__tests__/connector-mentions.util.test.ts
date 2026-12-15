import { describe, expect, it } from "vitest";

import { getMentionedConnectorIds } from "../connector-mentions.util";

const mailbox = { id: "mailbox", name: "Mailbox" };
const mail = { id: "mail", name: "Mail" };
const mailPro = { id: "mail-pro", name: "Mail Pro" };
const gmail = { id: "gmail", name: "Gmail" };

describe("connector mentions", () => {
  it("matches connector names case-insensitively", () => {
    expect(getMentionedConnectorIds("summarise @gmail and @MAIL", [gmail, mail])).toEqual([
      "gmail",
      "mail",
    ]);
  });

  it("requires a token boundary around the mention", () => {
    expect(getMentionedConnectorIds("@Mailbox please", [mail, mailbox])).toEqual(["mailbox"]);
    expect(getMentionedConnectorIds("mail me at foo@Mail", [mail])).toEqual([]);
    expect(getMentionedConnectorIds("@Mail, then @Gmail!", [mail, gmail])).toEqual([
      "mail",
      "gmail",
    ]);
  });

  it("prefers the longest connector name for one mention", () => {
    expect(getMentionedConnectorIds("@Mail Pro summarise", [mail, mailPro])).toEqual(["mail-pro"]);
    expect(getMentionedConnectorIds("@mail and @mail pro", [mailPro, mail])).toEqual([
      "mail-pro",
      "mail",
    ]);
  });
});
