The **Key Store** page (**Configure → Key store**) lets you manage API keys and non-secret configuration values that your agents reference. Keys stored here are used by nodes and tools to authenticate against external services.

## Purpose

Keep API keys and configuration values in one place so your agents can reference them by name instead of hard-coding secrets inside a workflow. This makes agents easier to maintain and rotate credentials without editing every flow.

## Dev and Prod

Every Configure page has a **Dev** / **Prod** switch next to the **Configure** heading in the sidebar. It chooses which environment's keys you see and change. In **Prod**, a "You're in PROD mode" banner appears and create and delete actions are locked.

## The table

The page shows one list with your own keys and the keys shared with you. The columns are:

- **Name** — the key's name (used to reference it in agents).
- **Type** — the type of value (**Text**, **Boolean**, or **JSON**).
- **Access level** — your access to the key.
- **Created by** — who created the key.
- **Created on** — when the key was created.

## Row actions (the three dots)

Each row has a **⋮** menu with actions such as:

- **View** — open the key details.
- **Edit** — update the key's value or description.
- **Assign agents** — choose which agents can use the key.
- **Share** — share the key with other users.
- **Delete** — remove the key.
- **Remove access** — removes a key shared with you from your list.

## Creating a key

Click the **Create** button. Fill in:

- **Unique name** — _Required._ A unique name you will reference in agents. **Cannot be changed** after creation.
- **Key type** — **Text**, **Boolean**, or **JSON**.
- **Value** — the key's value: a text field, a True/False choice, or a JSON editor, depending on the key type.
- **Description** — _Optional._ A short summary of what the key is used for.

When you edit a key, a **Disable record** switch is also available.

> **Note:** For highly sensitive secrets, prefer the **Vault** instead of the Key Store.
