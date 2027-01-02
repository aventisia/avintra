# Automation builder

Builds and edits automations from a list of steps, for Home chat and other server callers.

## Creating from Home chat

The chat draws a plan (the Blueprint). The **Create** click sends that plan back, and one build turn makes the automation.

- Only the click builds. The chat model has no tool that creates anything.
- The model doing the build sees only the clicked plan, never the chat, its files or messages.
- One plan in one chat makes one automation: `Flow.BuildKey`, unique per tenant and user, is the hash of both.
- Creating needs the Tenant Developer role, a Commercial or Enterprise server and the code sandbox. Only the models in `AutomationBuildRules` may build; add one only after it passes `tests/home-chat-automations`.
- The build never publishes or schedules. A schedule or webhook in the plan is handed to the web app, which opens the normal trigger dialog.

The build loop is `apis/llmpipeline/app/features/langgraph/services/automation_build_ee.py`.
