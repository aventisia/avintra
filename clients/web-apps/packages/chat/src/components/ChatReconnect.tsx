import { Button } from "@avplatform/ui/buttons";
import { PlugIcon } from "@phosphor-icons/react";
import { useContext } from "react";

import { ChatReconnectContext } from "../constants/chat-reconnect.constant";

type ChatReconnectProps = {
  /** Vault credential whose provider access expired or was revoked. */
  credentialId: string;
  /** Only a personal credential can be renewed by the person in chat. */
  canReconnect?: boolean;
};

/**
 * Shown in place of a raw tool error when a connected account needs consent
 * again. Reconnecting opens the provider in a popup and refreshes the catalog;
 * shared credentials direct the user to their owner or admin instead.
 */
export const ChatReconnect = ({ credentialId, canReconnect = true }: ChatReconnectProps) => {
  const onReconnect = useContext(ChatReconnectContext);

  return (
    <div
      role="group"
      aria-label="Connection expired"
      className="my-3 flex items-start gap-3 rounded-xl border border-warn/40 bg-warn/5 px-4 py-3.5"
    >
      <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-warn/10 text-warn">
        <PlugIcon weight="bold" className="size-4" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-[0.9375rem] font-medium leading-6 text-ink">Connection expired</p>
        <p className="text-sm leading-5 text-muted-foreground">
          {canReconnect
            ? "The provider no longer accepts this connection. Reconnect it to keep using the tool."
            : "The shared connection expired or was revoked. Ask the credential owner or an admin to reconnect it."}
        </p>
      </div>
      {canReconnect && onReconnect && (
        <Button variant="outline" onClick={() => void onReconnect(credentialId)}>
          Reconnect
        </Button>
      )}
    </div>
  );
};
