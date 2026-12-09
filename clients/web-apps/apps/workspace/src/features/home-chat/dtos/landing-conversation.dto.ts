/** A Home conversation as listed in the chat history. */
export interface LandingConversationDto {
  /** Unique identifier of the conversation. */
  id: string;

  /** The agent's flow version for an agent chat, or null for an agent-less chat. */
  flowVersionId: string | null;

  /** Title taken from the first message, or the name the user gave it; agent chats carry the agent-name prefix. */
  title: string;

  /** ISO timestamp of the conversation's last change; orders the history. */
  lastModifiedOn: string;

  /** Whether the chat is pinned above the rest of the history. */
  isPinned: boolean;

  /** The project the chat is filed under, or null when ungrouped. */
  projectId: string | null;

  /** Whether the chat has a live read-only share link. */
  isShared: boolean;
}
