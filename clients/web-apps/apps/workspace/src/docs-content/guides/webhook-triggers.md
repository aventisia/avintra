The **Webhook** triggers page (**Configure → Triggers → Webhook**) lets you create and manage triggers that start an agent automatically when an external system calls a webhook URL.

## Purpose

A webhook trigger exposes a generated URL that external systems call to start the configured agent. Use it to integrate agents with external services via HTTP webhooks.

## The layout

The page shows one list with your own triggers and the triggers shared with you. Use the **Dev** / **Prod** switch next to the **Configure** heading in the sidebar to choose the environment; in **Prod**, create and delete actions are locked.

## The table

The page shows a table of webhook triggers with these columns:

- **Name** — the trigger's name.
- **Agent** — which agent the trigger starts.
- **Created by / Created on** — who created the trigger and when.

**Last modified by** and **Last modified on** are hidden by default; turn them on from **View**.

## Row actions (the three dots)

Each row has a **⋮** menu with actions such as:

- **View** — see the trigger's details.
- **Edit** — change the trigger's configuration.
- **Share** — manage who can access the trigger.
- **Delete** — remove the trigger.
- **Remove access** — removes a trigger shared with you from your list.

## Creating a webhook trigger

Click the **Create** button. Fill in:

- **Unique name** — _Required._ A unique name for the trigger.
- **Webhook URL** — _Read-only._ Generated when the trigger is created. Send requests here to run the agent.
- **Callback URL** — _Optional._ A URL called after the agent finishes.
- **Input arguments schema** — _Optional._ A JSON schema the webhook payload should conform to.
- **Agent** — _Required._ The agent to run when the webhook is called.

When you edit a trigger, the **Disable trigger** switch pauses it without deleting it.

After creating, the webhook URL is generated. External systems call it to start the configured agent.
