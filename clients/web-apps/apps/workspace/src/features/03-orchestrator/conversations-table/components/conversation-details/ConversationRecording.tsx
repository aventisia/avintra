import { type RefObject, useState } from "react";

import type { useFetchConversationRecording } from "../../hooks/useFetchConversationRecording.hook";

const RecordingReload = ({ onReload }: { onReload: () => void }) => (
  <button
    type="button"
    onClick={onReload}
    className="text-xs text-muted-foreground underline underline-offset-2"
  >
    Reload
  </button>
);

/** Plays the voice recording when one exists, else shows the redaction status; nothing renders otherwise. */
export default function ConversationRecording({
  audioRef,
  query: { recording, isLoading, isError, refetch },
  recordingStatus,
}: {
  audioRef: RefObject<HTMLAudioElement>;
  query: ReturnType<typeof useFetchConversationRecording>;
  recordingStatus?: string | null;
}) {
  const [mediaFailed, setMediaFailed] = useState(false);

  if (
    !isLoading &&
    !isError &&
    recording?.kind !== "playable" &&
    recording?.kind !== "pending" &&
    !recordingStatus
  )
    return null;

  return (
    <div className="shrink-0 space-y-2 border-b border-line px-6 py-3 text-sm">
      <p className="text-xs text-muted-foreground">Recording</p>
      {isLoading ? (
        <p className="text-xs text-muted-foreground">Loading recording…</p>
      ) : isError ? (
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs text-muted-foreground">The recording could not be loaded.</p>
          <RecordingReload onReload={() => refetch()} />
        </div>
      ) : recording?.kind === "pending" ? (
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs text-muted-foreground">The recording is being processed…</p>
          <RecordingReload onReload={() => refetch()} />
        </div>
      ) : mediaFailed ? (
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs text-muted-foreground">The recording could not be played.</p>
          <RecordingReload
            onReload={() => {
              setMediaFailed(false);
              refetch();
            }}
          />
        </div>
      ) : recording?.kind === "playable" ? (
        <audio
          ref={audioRef}
          aria-label="Call recording"
          className="h-9 w-full"
          controls
          preload="metadata"
          src={recording.url}
          onError={() => setMediaFailed(true)}
        />
      ) : recordingStatus ? (
        <p className="font-medium capitalize">{recordingStatus.replace(/_/g, " ")}</p>
      ) : null}
    </div>
  );
}
