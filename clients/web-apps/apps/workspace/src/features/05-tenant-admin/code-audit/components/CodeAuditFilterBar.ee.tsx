import { Input } from "@avplatform/ui";
import { AsyncSingleSelect } from "@avplatform/ui/async-select";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@avplatform/ui/select";
import type { SearchedUser } from "@avplatform/ui/types/searched-user";

import { searchCodeAuditConversations, searchCodeAuditUsers } from "../apis/code-audit.apis.ee";
import { CODE_AUDIT_OUTCOME_OPTIONS } from "../constants/code-audit.constant.ee";
import type { CodeAuditConversationOptionDto } from "../dtos/code-audit.dto.ee";
import { getPersonName } from "../utils/code-audit.util.ee";

const fetchUsers = (query: string) => searchCodeAuditUsers(query);
const fetchConversations = (query: string) => searchCodeAuditConversations(query);

type CodeAuditFilterBarProps = {
  person: SearchedUser | null;
  conversation: CodeAuditConversationOptionDto | null;
  fromDate: string;
  toDate: string;
  outcome: string;
  onPersonChange: (person: SearchedUser | null) => void;
  onConversationChange: (conversation: CodeAuditConversationOptionDto | null) => void;
  onFromDateChange: (value: string) => void;
  onToDateChange: (value: string) => void;
  onOutcomeChange: (value: string) => void;
};

export const CodeAuditFilterBar = ({
  person,
  conversation,
  fromDate,
  toDate,
  outcome,
  onPersonChange,
  onConversationChange,
  onFromDateChange,
  onToDateChange,
  onOutcomeChange,
}: CodeAuditFilterBarProps) => (
  <div className="grid gap-3 rounded-lg border border-line bg-surface p-3 md:grid-cols-2 xl:grid-cols-5">
    <div className="space-y-1.5">
      <span className="text-body-sm text-muted-foreground">Person</span>
      <AsyncSingleSelect<SearchedUser, undefined>
        queryKeyBase="code-audit-users"
        fetcher={fetchUsers}
        filters={undefined}
        placeholder="Search people..."
        selectedItem={person}
        onSelect={onPersonChange}
        getItemId={(user) => user.id}
        getItemLabel={(user) =>
          getPersonName({
            firstName: user.firstName,
            lastName: user.lastName,
            userName: user.userName,
            userId: user.id,
          })
        }
      />
    </div>
    <div className="space-y-1.5">
      <span className="text-body-sm text-muted-foreground">Conversation</span>
      <AsyncSingleSelect<CodeAuditConversationOptionDto, undefined>
        queryKeyBase="code-audit-conversations"
        fetcher={fetchConversations}
        filters={undefined}
        placeholder="Search conversations..."
        selectedItem={conversation}
        onSelect={onConversationChange}
        getItemId={(item) => item.conversationId}
        getItemLabel={(item) => item.title || item.conversationId}
      />
    </div>
    <div className="space-y-1.5">
      <label className="text-body-sm text-muted-foreground" htmlFor="code-audit-from">
        From date
      </label>
      <Input
        id="code-audit-from"
        type="date"
        value={fromDate}
        onChange={(event) => onFromDateChange(event.target.value)}
      />
    </div>
    <div className="space-y-1.5">
      <label className="text-body-sm text-muted-foreground" htmlFor="code-audit-to">
        To date
      </label>
      <Input
        id="code-audit-to"
        type="date"
        value={toDate}
        onChange={(event) => onToDateChange(event.target.value)}
      />
    </div>
    <div className="space-y-1.5">
      <label className="text-body-sm text-muted-foreground" htmlFor="code-audit-outcome">
        Outcome
      </label>
      <Select value={outcome} onValueChange={onOutcomeChange}>
        <SelectTrigger id="code-audit-outcome" aria-label="Outcome">
          <SelectValue />
        </SelectTrigger>
        <SelectContent matchTriggerWidth>
          <SelectItem value="all">All outcomes</SelectItem>
          {CODE_AUDIT_OUTCOME_OPTIONS.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  </div>
);
