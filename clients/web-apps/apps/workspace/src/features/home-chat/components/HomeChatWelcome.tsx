import { Skeleton } from "@avplatform/ui";
import { useUserSessionStore } from "@avplatform/ui/stores";

const greetingFor = (hour: number) => {
  if (hour >= 5 && hour < 12) return "Good morning";
  if (hour >= 12 && hour < 18) return "Good afternoon";
  return "Good evening";
};

type HomeChatWelcomeProps = {
  isSavedChat?: boolean;
  isTemporary?: boolean;
  agentName?: string | null;
  agentDescription?: string | null;
  isAgentPending?: boolean;
  isAgentUnavailable?: boolean;
};

/** Home's empty-state greeting: time of day, the user's first name, and what Home can do. A saved or temporary chat says what it is instead. An agent chat keeps the greeting and shows the agent's description. */
export const HomeChatWelcome = ({
  isSavedChat = false,
  isTemporary = false,
  agentName,
  agentDescription,
  isAgentPending = false,
  isAgentUnavailable = false,
}: HomeChatWelcomeProps) => {
  const firstName = useUserSessionStore((state) => state.userSession?.firstName?.trim());
  const greeting = greetingFor(new Date().getHours());
  if (isTemporary)
    return (
      <div className="text-center">
        <h2 className="text-xl font-semibold tracking-tight text-ink">Temporary chat</h2>
        <p className="mt-2 text-base text-ink-2">
          This chat won't appear in your history, and its files aren't saved.
        </p>
      </div>
    );
  if (isAgentPending)
    return (
      <div
        className="flex flex-col items-center text-center"
        role="status"
        aria-label="Loading agent"
      >
        <Skeleton className="h-9 w-56 rounded-lg" />
        <Skeleton className="mt-2 h-5 w-80 max-w-full rounded" />
      </div>
    );
  if (isAgentUnavailable)
    return (
      <div className="text-center">
        <h2 className="text-[1.75rem] font-semibold leading-tight tracking-tight text-ink sm:text-[2rem]">
          {firstName ? `${greeting}, ${firstName}` : greeting}
        </h2>
        <p className="mt-2 text-base text-ink-2">
          This agent is unavailable, so this chat can't send right now.
        </p>
      </div>
    );
  if (agentName)
    return (
      <div className="text-center">
        <h2 className="text-[1.75rem] font-semibold leading-tight tracking-tight text-ink sm:text-[2rem]">
          {firstName ? `${greeting}, ${firstName}` : greeting}
        </h2>
        <p className="mx-auto mt-2 max-w-xl text-balance text-base text-ink-2">
          {agentDescription?.trim()
            ? agentDescription.trim()
            : "Ask anything, or describe what you need help with."}
        </p>
      </div>
    );
  if (isSavedChat)
    return (
      <div className="text-center">
        <h2 className="text-xl font-semibold tracking-tight text-ink">This chat has no messages</h2>
        <p className="mt-2 text-base text-ink-2">Send a message to continue it.</p>
      </div>
    );
  return (
    <div className="text-center">
      <h2 className="text-[1.75rem] font-semibold leading-tight tracking-tight text-ink sm:text-[2rem]">
        {firstName ? `${greeting}, ${firstName}` : greeting}
      </h2>
      <p className="mt-2 text-base text-ink-2">
        Ask a question, or describe an interface, document or spreadsheet to create.
      </p>
    </div>
  );
};
