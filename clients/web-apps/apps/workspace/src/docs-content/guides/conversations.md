The **Conversations** page lets you review the interactions your agents have with end users. Each conversation is a chat or voice session between a user and an agent.

## Purpose

Use this page to monitor and review how your agents interact with users. See what users asked, how agents responded, and identify any issues or improvements.

## The table

Above the table, a summary shows the total conversations, agents, and exchanges. The table shows columns such as:

- **Conversation** — a preview of the conversation. Click it to open the full transcript.
- **Agent** — which agent was involved.
- **Exchanges** — the number of messages exchanged.
- **Channel** — whether the conversation took place in **Chat** or **Voice**.
- **Last activity** — when the conversation last had activity.
- **User** — the user who had the conversation.

A **Status** column is hidden by default; turn it on from **View**.

## Filters

- **Channel** — show **All channels**, or only **Chat** or **Voice** conversations.
- **Date range** — limit the list to a period such as **Today**, **Week to date**, **Month to date**, or the last 7, 15, or 30 days.

## Row actions

Click a conversation to open its full transcript. From the details you can review the messages exchanged between the user and the agent.

## Voice calls

A voice conversation shows the call's details beside its recording and transcript. The details have three tabs:

- **Overview** — what the AI found in the call, if the agent analyzes its calls, then when the call started, how long it lasted and why it ended, plus reply times, messages, interruptions, token use, tools and handovers.
- **Events** — everything that happened in the call, in order.
- **Config** — the agent settings saved with a test call.

Select an event, or a tool in **Overview**, to scroll the transcript to it. If the recording can be played, it moves to about the same moment without starting. Selecting an item also shows its raw data; use **Back to** to return to the tab you were on.

**Not recorded** means the call has no value for that detail, for example because it was made before the detail was saved. **Token usage** lists the input and output tokens for each model that answered. **Token usage (partial)** means some replies did not report their tokens.

### Analysis

When an agent analyzes its calls, **Overview** starts with an **Analysis** section. Depending on the agent's settings, it shows a summary, why the caller rang, whether it was resolved, how satisfied they sounded, follow-ups, unanswered questions, success criteria and custom fields. It says **Analyzing…** until the results arrive.

- The AI reads the saved transcript, so hidden personal data stays hidden. It can be wrong; check the transcript before you act on a result.
- **Not mentioned** means the call has no value for that field.
- **Not analyzed** gives the reason: the analysis failed, there was not enough conversation, or personal data could not be hidden.
- The line under the results names the model that analyzed the call and the tokens it used. They are not part of **Token usage**.
- Calls made before analysis was turned on have no **Analysis** section.

## Tips

- Review conversations regularly to spot agent quality issues.
- Use the channel and date filters to focus on recent chat or voice sessions.
