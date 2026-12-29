import type { ConversationDto } from "../dtos/conversation.dto";

export type ChatConversationSummary = {
  id: string;
  title: string;
  startedAt: string;
  lastModifiedOn: string;
};

export type ChatConversationDay = {
  date: string;
  startedAt: number;
  entries: ChatConversationSummary[];
};

export const toChatConversationSummary = (dto: ConversationDto): ChatConversationSummary => ({
  id: dto.id,
  title: dto.title,
  startedAt: dto.createdOn,
  lastModifiedOn: dto.lastModifiedOn,
});

/** Groups chat conversations into days, newest day and newest conversation first. */
export const groupChatConversationsByDay = (
  conversations: ChatConversationSummary[],
): ChatConversationDay[] => {
  const days = new Map<string, ChatConversationDay>();
  const timed = conversations
    .map((conversation) => ({
      conversation,
      startedAt: new Date(conversation.startedAt).getTime(),
    }))
    .filter(({ startedAt }) => !Number.isNaN(startedAt))
    .sort((a, b) => b.startedAt - a.startedAt);

  timed.forEach(({ conversation, startedAt }) => {
    const date = new Date(startedAt).toDateString();
    const day = days.get(date) ?? { date, startedAt, entries: [] };
    day.entries.push(conversation);
    days.set(date, day);
  });

  return Array.from(days.values());
};
