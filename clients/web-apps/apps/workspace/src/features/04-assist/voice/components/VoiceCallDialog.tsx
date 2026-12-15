import { VoiceCallView } from "@avplatform/assistant-chat";
import { Badge } from "@avplatform/ui/badge";
import { buttonVariants } from "@avplatform/ui/buttons";
import { Dialog, DialogContent, DialogPrimitive } from "@avplatform/ui/dialog";
import { cn } from "@avplatform/ui/lib";
import { PhoneIcon, XIcon } from "@phosphor-icons/react";

import { useAssistVoiceCall } from "../hooks/useAssistVoiceCall";

type VoiceCallDialogProps = {
  flowVersionId: string;
  agentName: string;
  versionNumber: number;
  languageModel?: string;
  onClose: () => void;
};

/**
 * Call dialog for a published VoiceAgent: start the call, talk, end it, then close the dialog.
 * Mount it only while open; closing it hangs up an active call.
 */
export const VoiceCallDialog = ({
  flowVersionId,
  agentName,
  versionNumber,
  languageModel,
  onClose,
}: VoiceCallDialogProps) => {
  const call = useAssistVoiceCall(flowVersionId);

  const close = () => {
    if (call.isActive) call.end();
    onClose();
  };

  return (
    <Dialog open onOpenChange={(open) => !open && close()}>
      <DialogContent
        aria-describedby={undefined}
        className="inset-2 h-auto w-auto max-w-none translate-x-0 translate-y-0 overflow-hidden rounded-2xl p-0 ring-1 ring-line sm:inset-4"
      >
        <DialogPrimitive.Close
          aria-label="Close"
          className={cn(
            buttonVariants({ variant: "ghost", size: "icon8" }),
            "absolute right-3 top-3 z-10",
          )}
        >
          <XIcon aria-hidden="true" className="size-4" />
        </DialogPrimitive.Close>
        <VoiceCallView
          call={call}
          agentName={agentName}
          variant="stage"
          idleTitle={`Talk to ${agentName}`}
          idleDescription="Start the call and speak when it connects."
          header={
            <header className="flex shrink-0 flex-col items-center gap-3 px-6 pt-7 text-center">
              <span className="inline-flex items-center gap-1.5 font-mono text-[12px] uppercase text-muted-foreground">
                <PhoneIcon aria-hidden="true" weight="bold" className="size-3" />
                Voice call
              </span>
              <DialogPrimitive.Title
                className="max-w-full truncate text-[22px] font-semibold leading-7 tracking-[-0.035em] text-ink"
                title={agentName}
              >
                {agentName}
              </DialogPrimitive.Title>
              <div className="flex max-w-full flex-wrap items-center justify-center gap-1.5">
                <Badge variant="outline" className="tabular-nums">
                  v{versionNumber}
                </Badge>
                {languageModel && (
                  <Badge variant="secondary" className="max-w-full" title={languageModel}>
                    <span className="truncate">{languageModel}</span>
                  </Badge>
                )}
              </div>
            </header>
          }
        />
      </DialogContent>
    </Dialog>
  );
};
