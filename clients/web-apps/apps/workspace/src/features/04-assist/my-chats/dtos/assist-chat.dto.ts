import { FlowTypesEnum } from "@avplatform/ui/enums/flow-types-enum";

import { ConversationSummaryDto } from "./conversation-summary-dto";

export interface AssistChatDto {
  /** Unique identifier of the associated flow version */
  id: string; // Guid → string

  /** Name of the flow */
  name: string;

  /** Description of the block or template */
  description?: string | null;

  /** Indicates whether the flow version is archived */
  isArchived: boolean;

  /** Version number of the flow version */
  versionNumber: number;

  /** Type of the parent flow */
  flowType: FlowTypesEnum;

  defaultActions?: string[];

  /** Who speaks first in a VoiceAgent conversation: "human" or "ai". */
  firstSpeaker?: string;

  /** VoiceAgent introduction played once per conversation. */
  voiceIntroduction?: string;

  /** Model a VoiceAgent uses to answer the caller; empty when none is configured. */
  languageModel?: string;

  /** Whether the VoiceAgent records its calls. */
  callRecording?: boolean;

  /** Whether the caller must consent before a call is recorded. */
  callRecordingConsentRequired?: boolean;

  /** List of conversations (ordered by most recent first) */
  conversations: ConversationSummaryDto[];

  /** Username of the modifier */
  lastModifiedByUsername?: string | null;

  /** Username of the user who last modified the record */
  lastModifiedBy?: string | null;

  /** Date and time when the record was last modified */
  lastModifiedOn?: Date | string | null; // DateTimeOffset → ISO string
}
