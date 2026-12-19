The **Vault** page (**Configure → Vault**) lets you store and manage encrypted credentials that are protected and audited. Use the Vault for sensitive credentials that should not be stored in plain text.

## Purpose

The Vault provides a secure home for credentials such as API keys, passwords, tokens, and app connections. Values are encrypted at rest and access is audited, giving you a safe way to reference credentials from your agents, triggers, and tools.

## Dev and Prod

Every Configure page has a **Dev** / **Prod** switch next to the **Configure** heading in the sidebar. It chooses which environment's credentials you see and change. In **Prod**, a "You're in PROD mode" banner appears and create and delete actions are locked.

## The table

The page shows one list with your own credentials and the credentials shared with you. The columns are:

- **Name** — the credential's name. Connected apps also show a connection status icon.
- **Type** — the app or service the credential is for.
- **Created by** — who created the credential.
- **Created on** — when the credential was created.

## Row actions (the three dots)

Each row has a **⋮** menu with actions such as:

- **View** — open the credential details.
- **Edit** — update the credential.
- **Assign agents** — choose which agents can use the credential.
- **Share** — share the credential with other users.
- **Reconnect** — sign in again for apps connected with OAuth.
- **Test connection** — check that the credential still works (for supported apps).
- **Delete** — remove the credential.
- **Remove access** — removes a credential shared with you from your list.

## Adding a credential

Click the **Create credential** button. First pick the **App or service** (for example **OpenAI**, **AWS**, **M365**, **Google Workspace**, **Custom API tool**, or **General credentials**). Then fill in:

- **Unique name** — _Required._ A unique name you will reference in agents.
- The fields for the selected app, such as an API key, a username and password, or a connection string.

For apps that connect with OAuth, a sign-in window opens so you can grant access. Click **Create credential** to save.

When you edit a credential, a **Disable record** switch is also available.

> **Note:** Credentials in the Vault are encrypted and audited. For non-sensitive configuration values, use the **Key Store**.
