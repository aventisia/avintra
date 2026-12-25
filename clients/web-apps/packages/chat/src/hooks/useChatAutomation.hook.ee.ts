import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { CHAT_FILES_QUERY_KEY } from "../constants/chat-query-keys.constant";
import { type ChatSessionHost } from "../types/chat-session-host.type";

type OpenArtifact = { id: string; conversationId: string; name: string };

/**
 * The automation that rebuilds the open file, if it has one: running it, and showing its
 * Latest run beside the saved file.
 */
export const useChatAutomation = (host: ChatSessionHost, artifact: OpenArtifact | undefined) => {
  const queryClient = useQueryClient();
  const [shownRunFor, setShownRunFor] = useState<string | null>(null);
  const queryKey = [...CHAT_FILES_QUERY_KEY, "automations", artifact?.conversationId, artifact?.id];
  const { data: automations = [] } = useQuery({
    queryKey,
    queryFn: () => host.automations.list(artifact!.conversationId),
    enabled: !!artifact,
  });

  const covers = (name: string) => name.toLowerCase() === artifact?.name.toLowerCase();
  const automation = automations.find((item) => item.files.some((file) => covers(file.name)));
  const outputName = automation?.files.find((file) => covers(file.name))?.outputName;
  const latestRun = automation?.latestRun ?? null;
  const hasRunFile = !!latestRun?.files.some((file) => file.outputName === outputName);
  const isShowingRun = hasRunFile && shownRunFor === artifact?.id;

  const run = useMutation({
    mutationFn: (id: string) => host.automations.run(id),
    onSuccess: (result) => {
      if (result.status === "succeeded") setShownRunFor(artifact?.id ?? null);
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey }),
  });
  const isThisRun = run.variables === automation?.id;

  const runFile = useQuery({
    queryKey: [...CHAT_FILES_QUERY_KEY, "run-file", automation?.id, latestRun?.ranAt, outputName],
    queryFn: () => host.automations.runFile(automation!.id, outputName!),
    enabled: isShowingRun,
  });

  return {
    isShowingRun,
    runFile: runFile.data && { ...runFile.data, url: runFile.data.blobPath },
    isLoadingRunFile: isShowingRun && runFile.isLoading,
    bar: automation && {
      sources: automation.sources,
      latestRun,
      hasRunFile,
      isShowingRun,
      onShowRun: (show: boolean) => setShownRunFor(show ? artifact!.id : null),
      onRun: () => run.mutate(automation.id),
      isRunning: isThisRun && run.isPending,
      result: isThisRun ? run.data : undefined,
      requestError: isThisRun && run.isError ? getMutationErrorMessage(run.error) : undefined,
    },
  };
};
