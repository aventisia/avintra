import { type ComponentType, createContext } from "react";

export const PDF_UNAVAILABLE_MESSAGE =
  "This PDF can't be shown here. Use Download or Open in new tab to read it.";

export type ChatPdfPagesProps = {
  url: string;
  name: string;
};

/** The app's page-by-page PDF view; without one the preview uses the browser's PDF frame. */
export const ChatPdfPagesContext = createContext<ComponentType<ChatPdfPagesProps> | null>(null);
