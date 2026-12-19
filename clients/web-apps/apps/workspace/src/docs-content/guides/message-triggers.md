The **Message** triggers page (**Configure → Triggers → Message**) lets you create and manage triggers that start an agent automatically when a message arrives in a connected channel.

## Purpose

A message trigger watches a message source (e.g. Microsoft Teams) and starts the configured agents when a new message arrives. Use it to automate message-driven workflows.

## The layout

The page shows one list with your own triggers and the triggers shared with you. Use the **Dev** / **Prod** switch next to the **Configure** heading in the sidebar to choose the environment; in **Prod**, create and delete actions are locked.

## The table

The page shows a table of message triggers with these columns:

- **Name** — the trigger's name.
- **Provider** — the message provider.
- **Resource** — the message resource being watched.
- **Agent(s)** — which agents the trigger starts.

**Resource ID(s)**, **Timezone**, **Expiry date**, **Created by / Created on**, and **Last modified by / Last modified on** are hidden by default; turn them on from **View**.

## Row actions (the three dots)

Each row has a **⋮** menu with actions such as:

- **View** — see the trigger's details.
- **Edit** — change the trigger's configuration.
- **Share** — manage who can access the trigger.
- **Delete** — remove the trigger.
- **Remove access** — removes a trigger shared with you from your list.

## Creating a message trigger

Click the **Create** button. Fill in:

- **Unique name** — _Required._ A unique name for the trigger.
- **Provider** — _Required._ The message provider. **Cannot be changed** after creation.
- **Credential** — _Required._ The Vault credential used to access the message source.
- **Resource** — The message resource to watch (e.g. a Teams channel's messages). **Cannot be changed** after creation.
- **Resource ID(s)** — _Required._ The ID(s) for the selected resource. For multiple IDs, use `/` in the same order as in the resource path. Example: `team-id/channel-id`.
- **Timezone** — The timezone used for the expiry time.
- **Subscription period (minutes)** — How long the subscription lasts (up to 4320 minutes for Microsoft 365).
- **Expires on** — calculated from the timezone and subscription period.
- **Agents** — _Required._ The agents to run when a message arrives.
- **Resubscribe** — renews the subscription before it expires so the trigger keeps working.

When you edit a trigger, the **Disable trigger** switch pauses it without deleting it.

After creating, the trigger starts the selected agents when a message is received.
