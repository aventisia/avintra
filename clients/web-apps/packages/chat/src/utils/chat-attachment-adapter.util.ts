import {
  type AttachmentAdapter,
  CompositeAttachmentAdapter,
  type PendingAttachment,
  SimpleImageAttachmentAdapter,
  SimpleTextAttachmentAdapter,
} from "@assistant-ui/react";

import { extractOfficeText } from "./office-text.util";

/** Most files one message may carry; the composer blocks sending above it. */
export const CHAT_ATTACHMENT_LIMIT = 3;

const MAX_FILE_BYTES = 10 * 1024 * 1024;

class ChatImageAdapter extends SimpleImageAttachmentAdapter {
  override accept = "image/png,image/jpeg,image/gif,image/webp";
}

class ChatPdfAdapter extends SimpleImageAttachmentAdapter {
  override accept = "application/pdf,.pdf";

  override async add(state: { file: File }) {
    return { ...(await super.add(state)), type: "document" } satisfies PendingAttachment;
  }

  override async send(attachment: PendingAttachment, options?: { signal?: AbortSignal }) {
    const sent = await super.send(attachment, options);
    return {
      ...sent,
      content: sent.content.map((part) =>
        part.type === "image"
          ? {
              type: "file" as const,
              data: part.image,
              mimeType: "application/pdf",
              filename: sent.name,
            }
          : part,
      ),
    };
  }
}

class ChatTextAdapter extends SimpleTextAttachmentAdapter {
  override accept =
    "text/plain,text/markdown,text/csv,text/tab-separated-values,text/xml,application/xml,application/json,.txt,.md,.csv,.tsv,.xml,.json";
}

class ChatOfficeAdapter extends SimpleTextAttachmentAdapter {
  override accept =
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel,application/vnd.oasis.opendocument.spreadsheet,.docx,.xlsx,.xls,.ods";

  override async send(attachment: PendingAttachment, options?: { signal?: AbortSignal }) {
    const text = await extractOfficeText(attachment.file);
    return super.send(
      { ...attachment, file: new File([text], attachment.name, { type: "text/plain" }) },
      options,
    );
  }
}

const BASE64_CHUNK = 0x8000;

const TYPE_BY_EXTENSION: Record<string, string> = {
  txt: "text/plain",
  md: "text/markdown",
  csv: "text/csv",
  tsv: "text/tab-separated-values",
  xml: "application/xml",
  json: "application/json",
  pdf: "application/pdf",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  xls: "application/vnd.ms-excel",
  ods: "application/vnd.oasis.opendocument.spreadsheet",
};

const contentTypeOf = (file: File) =>
  file.type ||
  TYPE_BY_EXTENSION[file.name.split(".").pop()?.toLowerCase() ?? ""] ||
  "application/octet-stream";

const readAsDataUrl = async (file: File, contentType: string) => {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += BASE64_CHUNK) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + BASE64_CHUNK));
  }
  return `data:${contentType};base64,${btoa(binary)}`;
};

export type SaveOriginalAttachment = (file: {
  name: string;
  contentType: string;
  sizeBytes: number;
  dataUrl: string;
}) => Promise<void>;

/**
 * Accepts images and PDFs (sent to the model as files), and text files, Word
 * documents and spreadsheets (inlined into the message as text), up to 10 MB each.
 * `saveOriginal` keeps the untouched file for the chat; a failed save never blocks the send.
 */
export const createChatAttachmentAdapter = (options?: {
  saveOriginal?: SaveOriginalAttachment;
  onSaveFailed?: (name: string) => void;
}) => {
  const adapter = new CompositeAttachmentAdapter([
    new ChatImageAdapter(),
    new ChatPdfAdapter(),
    new ChatTextAdapter(),
    new ChatOfficeAdapter(),
  ]);
  const trayIds = new Set<string>();
  let addsInFlight = 0;
  let saves: Promise<unknown> = Promise.resolve();

  return {
    accept: adapter.accept,
    add: (state) => {
      if (state.file.size > MAX_FILE_BYTES) {
        throw new Error(`${state.file.name} is larger than 10 MB.`);
      }
      if (trayIds.size + addsInFlight >= CHAT_ATTACHMENT_LIMIT) {
        throw new Error(`Attach up to ${CHAT_ATTACHMENT_LIMIT} files per message.`);
      }
      addsInFlight += 1;
      return (adapter.add(state) as Promise<PendingAttachment>)
        .then((attachment) => {
          trayIds.add(attachment.id);
          return attachment;
        })
        .finally(() => {
          addsInFlight -= 1;
        });
    },
    send: async (attachment, sendOptions?: { signal?: AbortSignal }) => {
      trayIds.delete(attachment.id);
      if (options?.saveOriginal) {
        const save = async () => {
          try {
            const contentType = contentTypeOf(attachment.file);
            await options.saveOriginal?.({
              name: attachment.file.name,
              contentType,
              sizeBytes: attachment.file.size,
              dataUrl: await readAsDataUrl(attachment.file, contentType),
            });
          } catch {
            options.onSaveFailed?.(attachment.name);
          }
        };
        // IMPORTANT NOTE: saves run one at a time so two attachments with the same name get consecutive versions.
        saves = saves.then(save);
        await saves;
      }
      return adapter.send(attachment, sendOptions);
    },
    remove: (attachment) => {
      trayIds.delete(attachment.id);
      return adapter.remove(attachment);
    },
  } satisfies AttachmentAdapter;
};
