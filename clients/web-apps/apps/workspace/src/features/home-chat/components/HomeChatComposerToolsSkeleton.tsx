import { Skeleton } from "@avplatform/ui";

/** Placeholder for the model, effort and web search controls while a chat's saved settings load. */
export const HomeChatComposerToolsSkeleton = () => (
  <div
    role="status"
    aria-label="Loading chat settings"
    className="flex min-w-0 items-center gap-1.5"
  >
    <Skeleton className="h-7 w-32 rounded-md" />
    <Skeleton className="h-7 w-16 rounded-md" />
    <Skeleton className="size-7 rounded-md" />
  </div>
);
