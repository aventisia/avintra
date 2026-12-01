The **API Keys** page lets you generate and manage API keys used to call agent endpoints programmatically. Integrations use these keys to authenticate when invoking your agents.

## Purpose

API keys let external systems and scripts call your agents securely. Generate a key, share it with the integration, and revoke it when no longer needed.

## The table

The page shows a table of API keys with columns such as:

- **Name** — the key's name.
- **Status** — whether the key is **Active**, **Expiring soon**, **Expired**, or **Revoked**.
- **Secret key** — the masked prefix of the key value.
- **Expires at** — when the key expires.
- **Last used** — when the key was last used.
- **Permissions** — the features the key is allowed to use.

## Row actions (the three dots)

Each row has a **⋮** menu with these actions:

- **View** — open the key details.
- **Edit** — change the key's name, expiry, and permissions, or revoke it (not available for revoked keys).
- **Delete** — remove the key.

You can also select several keys and delete them together.

## Creating an API key

Click the **Create** button. Fill in:

- **Name** — a descriptive name for the key.
- **Expires at** — optional; leave blank to keep the key active indefinitely.
- **Permissions** — turn on only the features the key needs: **Machine authentication**, **Webhook trigger**, **Create queue work item**, and **Cloud execution**.

Click **Create API key**, then copy the generated value and store it securely. It is shown only once.

## Revoking a key

To revoke a key, open **Edit** and turn on **Revoke key**. A revoked key can no longer call the API, and this cannot be undone.

## Tips

- Grant each key only the permissions your integration needs.
- Revoke or delete keys that are no longer in use.
