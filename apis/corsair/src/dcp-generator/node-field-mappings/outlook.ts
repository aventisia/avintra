/**
 * Outlook node field label/description mapping.
 *
 * Authored once (AI-assisted) and consumed by the Corsair config generator.
 * Only the two Outlook nodes whose `attachment` input is silently dropped by the
 * installed plugin runtime are overridden, so they point at the in-house
 * Microsoft 365 Outlook node that sends files. `messages.addAttachment` accepts
 * the same leaf name and must keep its Corsair text, so no shared field
 * definition is declared here.
 *
 * Descriptions are rendered as Markdown (see FieldHelpPopover).
 */
import type { PluginNodeFieldMapping } from "./types.js";

const attachmentNotSentDescription = `This node accepts an attachment but does not send it: Outlook's Messages Send and Messages Create Draft endpoints ignore the file.

To email a file, use the in-house **Microsoft 365 Outlook → Send Email** node instead. Its **Attachments** input takes one item per file:

~~~json
{ "fileName": "invoice.pdf", "contentSource": "Base64", "content": "<Base64 or URL>", "contentType": "application/pdf" }
~~~

\`contentSource\` is \`Base64\` or \`Url\` (an ordinary http/https address the service downloads), and the files together must stay under 3 MB once encoded. The older workaround still works: Messages Create Draft → Messages Add Attachment → Messages Send Draft.`;

const draftAttachmentNotSentDescription = `This node accepts an attachment but does not add it: Outlook's Messages Create Draft endpoint ignores the file.

To create a draft with a file, use the in-house **Microsoft 365 Outlook → Create Draft Email** node instead. Its **Attachments** input takes one item per file:

~~~json
{ "fileName": "invoice.pdf", "contentSource": "Base64", "content": "<Base64 or URL>", "contentType": "application/pdf" }
~~~

The older workaround still works: create the draft, add each file with Messages Add Attachment, then send it with Messages Send Draft.`;

export const outlookNodeFieldMapping: PluginNodeFieldMapping = {
  fields: {},

  nodeOverrides: {
    "Corsair/Outlook/MessagesSendConnector": {
      fields: {
        attachment: {
          label: "Attachment (not sent by this node)",
          description: attachmentNotSentDescription,
        },
      },
    },
    "Corsair/Outlook/MessagesCreateDraftConnector": {
      fields: {
        attachment: {
          label: "Attachment (not added by this node)",
          description: draftAttachmentNotSentDescription,
        },
      },
    },
  },
};
