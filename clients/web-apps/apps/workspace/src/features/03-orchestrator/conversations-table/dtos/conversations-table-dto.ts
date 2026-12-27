import type { VoiceHistoryAnalysis, VoiceHistoryEnd } from "@avplatform/assistant-chat";

import { ConversationChannelEnum } from "../enums/conversation-channel.enum";
import { ConversationStatusEnum } from "../enums/conversation-status-enum";
import { ConversationMessageDto } from "./conversation-message-dto";

/** Aggregated transcript redaction counts for one conversation. */
export type RedactionAudit = {
  categories: Record<string, number>;
  total: number;
};

/**
 * Represents a data transfer object (DTO) for admin conversations.
 */
export interface AdminConversationDto {
  /**
   * Gets or sets the unique identifier for the conversation.
   */
  id: string;

  /**
   * Gets or sets the title of the conversation.
   */
  title: string;

  /**
   * Gets or sets the timestamp representing the last activity of the conversation.
   */
  timestamp: Date;

  /**
   * Gets or sets the current status of the conversation.
   */
  status: ConversationStatusEnum;

  /**
   * Gets or sets the channel that created the conversation.
   */
  channel: ConversationChannelEnum;

  /**
   * Gets or sets the total number of exchange.
   */
  totalExchange?: number;

  /**
   * Gets or sets the unique identifier of the user.
   */
  userId: string;

  /**
   * Gets or sets the first name of the user.
   */
  firstName: string;

  /**
   * Gets or sets the last name of the user.
   */
  lastName: string;
  /**
   * Gets or sets the the username of the user
   */
  username?: string;

  /**
   * Gets or sets the identifier of the associated flow version.
   */
  flowVersionId: string;

  /**
   * Gets or sets the name of the associated flow.
   */
  flowName?: string;

  /**
   * Gets or sets the version number of the associated flow.
   */
  versionNumber: number;

  /** When the conversation started; returned by the detail read. */
  createdOn?: string;

  /** When the conversation last changed; returned by the detail read. */
  lastModifiedOn?: string;

  /** Public channel that started a voice conversation; returned by the detail read. */
  voiceSource?: string;

  /** How a voice call ended; null when it was not recorded. */
  voiceEnd?: VoiceHistoryEnd | null;

  /** What the AI reported about a voice call; null when it was not analyzed. */
  voiceAnalysis?: VoiceHistoryAnalysis | null;

  /** Voice recording redaction status: not_required, processing, redacted, failed, or null. */
  recordingStatus?: string | null;

  /** Aggregated transcript redaction audit. */
  redactionAudit?: RedactionAudit | null;

  /** Voice-history session envelope for test or legacy voice rows. */
  voiceHistory?: AdminVoiceHistorySessionDto | null;

  /**
   *  Gets or sets the collection of messages that belong to the conversation.
   */
  messages?: ConversationMessageDto[];
}

/** Sanitized voice-history session envelope. */
export interface AdminVoiceHistorySessionDto {
  schemaVersion: number;
  recorded: boolean;
  mode: string;
  config?: Record<string, unknown> | null;
}
