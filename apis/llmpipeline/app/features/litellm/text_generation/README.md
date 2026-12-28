# Text generation

## Text AI tools

`POST /v2/llm/generate` accepts an optional `tool_config` list. A non-streaming Text AI request (`is_chat_agent` false) on OpenAI, Anthropic, Google Gemini or OpenRouter runs the configured automatic tools through the shared Chat AI tool stack, feeds their results back to the model for up to five model rounds, and returns the final answer in `output` with each executed call and result in `tools`. Human-approved actions are dropped on the server, tool failures come back to the model as tool output, structured or JSON output applies to the final answer, and all model calls in the run are summed for usage billing. Requests without tools, unsupported providers and Chat AI requests keep their existing path and response shape.

`POST /v2/llm/prompts/generate` (through the gateway: `POST /api/v2/llm/prompts/generate`) writes or refines a Studio prompt for you. Studio calls it for the Chat Agent (`ChatAgentPersona` fills the chat agent's Goal, Role and Instructions), Voice Agent and Image AI "Generate" / "Improve with AI" buttons and for the save-as-template dialog's "Generate". The service picks the prompt template, asks the model, cleans the answer, and bills the call; nothing else is needed from the caller.

## Request

```json
{
  "refType": "Agent",
  "promptTarget": "ChatAgentSystemPrompt",
  "refId": "<flow version id>",
  "refName": "Chat agent prompt",
  "payload": "existing prompt text, or empty to generate a new one"
}
```

`refName` and `payload` are required; `refType` defaults to empty and `promptTarget` may be left out. `refType` must be `Agent` or `Platform` whenever `promptTarget` is `Template` (the default), otherwise the request is rejected with 400.

## Templates and model

| `promptTarget` | Empty `payload` | `payload` present |
| --- | --- | --- |
| `ChatAgentSystemPrompt` | `GenerateChatAgentPromptInstructions.txt` | `ImproveChatAgentPromptInstructions.txt` |
| `ChatAgentPersona` | `GenerateChatAgentPersonaInstructions.txt` | `ImproveChatAgentPersonaInstructions.txt` |
| `VoiceAgentSystemPrompt` | `GenerateVoiceAgentPromptInstructions.txt` | `ImproveVoiceAgentPromptInstructions.txt` |
| `ImageAgentPrompt` | `GenerateImageAgentPromptInstructions.txt` | `ImproveImageAgentPromptInstructions.txt` |
| `TextAgentPrompt` | `GenerateTextAgentPromptInstructions.txt` | `ImproveTextAgentPromptInstructions.txt` |
| `Template`, or absent | `refType` picks the template | same |

`promptTarget` matching is case-insensitive. With `Template` (or no target), `refType` decides: `Agent` uses `GenerateAgentTemplateDescriptionPrompt.txt`, `Platform` uses `ImprovedPromptInstructions.txt`. An unknown `promptTarget` or `refType` is rejected with 400. Every call uses `openai` / `gpt-4o-mini`, and `{{PAYLOAD_CONTENT}}` in the template is replaced with `payload`.

## Answer and errors

The reply is `{ "data": "<prompt text>", "statusCode": 200, "message": "..." }`; `statusCode` repeats the HTTP status only so Studio's `IHttpResponse<string>` handling works unchanged. Reasoning blocks and the first fence pair are stripped before returning, so `data` is plain text ready for the editor. Failures answer 400: not enough credits, template missing, unknown `promptTarget`, unsupported `refType`, empty model answer, or a failed generation. Provider failures keep their own status (for example 502).

## Credits

Each call is billed as action `TemplateDescriptionGeneration`, with the caller's `refType`, `refId` and `refName` recorded for the ledger, under the caller's tenant and `X-Space-Id`. OpenAI calls send a stable tenant- and space-scoped prompt cache key (agent-scoped when the call has an agent reference) with 24h cache retention, and cached input tokens are recorded on the model's cache service line. The balance is checked before the model call and the call at or below 10 credits is refused.

## Community gate

Commercial deployments set `ON_PREM_TENANT_ID` and `ON_PREM_INSTANCE_KEY` in the service environment. When either is blank the deployment is Community and the endpoint answers 403 before any credit or model work, so a Community caller cannot reach the AI path even by calling the API directly. A fresh local stack boots as Community because `.env.example` leaves both blank; set both in `apis/llmpipeline/.env.local` to exercise the AI path locally.

## Headers

- `Authorization: Bearer <access token>` — required, same token the other AI-service calls use.
- `X-Space-Id` — the space to charge; omit for the default (Central) space.
- `X-Env-Type` — the environment the caller is acting in; defaults to `dev`.

The prompt templates live next to this file as `prompts/*.txt`. Change wording there, not in code.
