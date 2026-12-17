import { type ChatPdfPagesProps } from "@avplatform/chat";
import { Skeleton } from "@avplatform/ui";
import { Suspense, lazy } from "react";

const HomeChatPdfDocument = lazy(() => import("./HomeChatPdfDocument"));

/** Loads the PDF page view only when a PDF is opened, so the PDF library stays out of the chat's first load. */
export const HomeChatPdfPages = (props: ChatPdfPagesProps) => (
  <Suspense fallback={<Skeleton className="m-4 h-96 rounded-lg" />}>
    <HomeChatPdfDocument {...props} />
  </Suspense>
);
