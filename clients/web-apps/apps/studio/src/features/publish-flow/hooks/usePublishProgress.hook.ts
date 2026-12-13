import { HubConnectionBuilder, LogLevel } from "@microsoft/signalr";
import { useCallback, useEffect, useState } from "react";

import type { PublishProgressDto } from "../dtos/publish-progress.dto";
import { getPublishStepKey } from "../utils/publish-step-key.util";

type UsePublishProgressParams = {
  flowVersionId?: string;
  enabled: boolean;
};

type UsePublishProgressReturn = {
  events: Record<string, PublishProgressDto>;
  isUnavailable: boolean;
  reset: () => void;
};

/**
 * Subscribes to the publish phases for one flow version while the publish dialog is open. Events
 * are informational; the publish request remains the only source of truth.
 */
export const usePublishProgress = ({
  flowVersionId,
  enabled,
}: UsePublishProgressParams): UsePublishProgressReturn => {
  const [events, setEvents] = useState<Record<string, PublishProgressDto>>({});
  const [isUnavailable, setIsUnavailable] = useState(false);

  const reset = useCallback(() => {
    setEvents({});
    setIsUnavailable(false);
  }, []);

  useEffect(() => {
    if (!enabled || !flowVersionId) return;

    let isMounted = true;
    setEvents({});
    setIsUnavailable(false);

    const connection = new HubConnectionBuilder()
      .withUrl(`${import.meta.env.VITE_WORKSPACE_API_PATH}/hubs/flow-execution`, {
        withCredentials: true,
      })
      .withAutomaticReconnect({
        nextRetryDelayInMilliseconds: () => 2000,
      })
      .configureLogging(LogLevel.Warning)
      .build();

    connection.on("PublishProgress", (event: PublishProgressDto) => {
      if (!isMounted || event.flowVersionId?.toLowerCase() !== flowVersionId.toLowerCase()) {
        return;
      }
      setEvents((current) => ({
        ...current,
        [getPublishStepKey(event.phase, event.group)]: event,
      }));
    });

    connection.onreconnecting(() => {
      if (isMounted) {
        setIsUnavailable(true);
      }
    });

    connection.onreconnected(() => {
      if (isMounted) {
        setIsUnavailable(false);
      }
    });

    connection.onclose(() => {
      if (isMounted) {
        setIsUnavailable(true);
      }
    });

    const startConnection = async () => {
      try {
        await connection.start();
        if (isMounted) {
          setIsUnavailable(false);
        }
      } catch {
        if (isMounted) {
          setIsUnavailable(true);
        }
      }
    };

    void startConnection();

    return () => {
      isMounted = false;
      void connection.stop();
    };
  }, [enabled, flowVersionId]);

  return {
    events,
    isUnavailable,
    reset,
  };
};
