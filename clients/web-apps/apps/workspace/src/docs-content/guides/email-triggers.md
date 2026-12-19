The **Email** triggers page (**Configure → Triggers → Email**) lets you create and manage triggers that start an agent automatically when an email is received.

## Purpose

An email trigger watches a mailbox folder and starts the configured agents when a new email arrives. Use it to automate email-driven workflows.

## The layout

The page shows one list with your own triggers and the triggers shared with you. Use the **Dev** / **Prod** switch next to the **Configure** heading in the sidebar to choose the environment; in **Prod**, create and delete actions are locked.

## The table

The page shows a table of email triggers with these columns:

- **Name** — the trigger's name.
- **Account** — the mailbox being watched.
- **Provider** — the email provider.
- **Agent(s)** — which agents the trigger starts.

**Folder**, **Timezone**, **Expiry date**, **Created by / Created on**, and **Last modified by / Last modified on** are hidden by default; turn them on from **View**.

## Row actions (the three dots)

Each row has a **⋮** menu with actions such as:

- **View** — see the trigger's details.
- **Edit** — change the trigger's configuration.
- **Share** — manage who can access the trigger.
- **Delete** — remove the trigger.
- **Remove access** — removes a trigger shared with you from your list.

## Creating an email trigger

Click the **Create** button. Fill in:

- **Unique name** — _Required._ A unique name for the trigger.
- **Provider** — _Required._ The email provider. **Cannot be changed** after creation.
- **Credential** — _Required._ The Vault credential used to access the mailbox.
- **Mailbox** — _Required._ The email address to watch. **Cannot be changed** after creation.
- **Folder** — The folder to monitor. **Cannot be changed** after creation.
- **Timezone** — _Required._ The timezone used for the expiry time.
- **Subscription period (minutes)** — _Required._ How long the subscription lasts (up to 4320 minutes for Microsoft 365).
- **Expires on** — calculated from the timezone and subscription period.
- **Agents** — _Required._ The agents to run when an email arrives.
- **Resubscribe** — renews the subscription before it expires so the trigger keeps working.

When you edit a trigger, the **Disable trigger** switch pauses it without deleting it.

After creating, the trigger starts the selected agents when an email is received.
