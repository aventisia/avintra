import { Button } from "@avplatform/ui/buttons";
import { ArrowClockwiseIcon } from "@phosphor-icons/react";
import { type ReactNode, type RefObject, useEffect, useState } from "react";

import type { VoiceRecordingState } from "../hooks/useVoiceConversationRecording.hook";

type VoiceConversationRecordingProps = {
  audioRef: RefObject<HTMLAudioElement>;
  recording: VoiceRecordingState | undefined;
  isLoading: boolean;
  isError: boolean;
  isFetching: boolean;
  onReload: () => void;
  onTimeUpdate: (seconds: number) => void;
};

const ReloadButton = ({ isFetching, onReload }: { isFetching: boolean; onReload: () => void }) => (
  <Button size="sm" variant="outline" onClick={onReload} disabled={isFetching}>
    <ArrowClockwiseIcon aria-hidden="true" className="size-3.5" />
    Reload
  </Button>
);

const RecordingNotice = ({ children }: { children: ReactNode }) => (
  <div className="border-b border-line px-6 py-3">
    <p className="text-body-sm text-muted-foreground">{children}</p>
  </div>
);

/** Plays the selected call's redacted recording; nothing renders when the call has none. */
export const VoiceConversationRecording = ({
  audioRef,
  recording,
  isLoading,
  isError,
  isFetching,
  onReload,
  onTimeUpdate,
}: VoiceConversationRecordingProps) => {
  const [mediaFailed, setMediaFailed] = useState(false);
  const playableUrl = recording?.kind === "playable" ? recording.url : undefined;
  useEffect(() => setMediaFailed(false), [playableUrl]);

  if (isLoading) return <RecordingNotice>Loading recording…</RecordingNotice>;

  if (isError) {
    return (
      <div className="flex items-center justify-between gap-3 border-b border-line px-6 py-3">
        <p className="text-body-sm text-muted-foreground">The recording could not be loaded.</p>
        <ReloadButton isFetching={isFetching} onReload={onReload} />
      </div>
    );
  }

  if (recording?.kind === "pending") {
    return <RecordingNotice>The recording is being processed…</RecordingNotice>;
  }

  if (recording?.kind !== "playable") return null;

  if (mediaFailed) {
    return (
      <div className="flex items-center justify-between gap-3 border-b border-line px-6 py-3">
        <p className="text-body-sm text-muted-foreground">The recording could not be played.</p>
        <ReloadButton
          isFetching={isFetching}
          onReload={() => {
            setMediaFailed(false);
            onReload();
          }}
        />
      </div>
    );
  }

  return (
    <div className="border-b border-line px-6 py-3">
      <audio
        ref={audioRef}
        aria-label="Call recording"
        className="h-9 w-full"
        controls
        preload="metadata"
        src={recording.url}
        onTimeUpdate={(event) => onTimeUpdate(event.currentTarget.currentTime)}
        onError={() => setMediaFailed(true)}
      />
    </div>
  );
};
