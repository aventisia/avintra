import { Dialog, DialogContent, DialogTitle, DialogTrigger } from "@avplatform/ui/dialog";
import { type ReactNode, useState } from "react";

import { useAttachmentPreview } from "../hooks/useAttachmentPreview.hook";
import { type PreviewableAttachment } from "../utils/attachment-preview.util";
import { ChatFilePreview } from "./ChatFilePreview";

type ChatAttachmentPreviewProps = {
  attachment: PreviewableAttachment;
  /** The element that opens the preview; it gets focus back when the preview closes. */
  children: ReactNode;
};

const AttachmentPreviewBody = ({
  attachment,
  onClose,
}: {
  attachment: PreviewableAttachment;
  onClose: () => void;
}) => {
  const { preview, isLoading } = useAttachmentPreview(attachment);
  return (
    <ChatFilePreview
      file={preview?.file ?? null}
      isLoading={isLoading}
      notice={preview?.notice}
      onClose={onClose}
    />
  );
};

/** Opens an attached file in the file viewer, in a dialog over the chat. */
export const ChatAttachmentPreview = ({ attachment, children }: ChatAttachmentPreviewProps) => {
  const [isOpen, setIsOpen] = useState(false);

  return (
    <Dialog open={isOpen} onOpenChange={setIsOpen}>
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent
        aria-describedby={undefined}
        className="h-[min(85dvh,56rem)] max-w-[calc(100vw-1.5rem)] overflow-hidden p-0 sm:max-w-4xl"
      >
        <DialogTitle className="sr-only">{`Preview of ${attachment.name}`}</DialogTitle>
        <AttachmentPreviewBody attachment={attachment} onClose={() => setIsOpen(false)} />
      </DialogContent>
    </Dialog>
  );
};
