The **Knowledge Bases** page (**Configure → Knowledge bases**) lets you create and manage knowledge bases — corpora of documents your agents can search and retrieve from. Agents use knowledge bases to ground their answers in your content.

## Purpose

A knowledge base gives your agents access to your documents, so they can answer questions and make decisions based on your data rather than only their training. Add files or text, and let your agents retrieve from the corpus.

## Dev and Prod

Every Configure page has a **Dev** / **Prod** switch next to the **Configure** heading in the sidebar. It chooses which environment's knowledge bases you see and change. In **Prod**, a "You're in PROD mode" banner appears and create and delete actions are locked.

## The cards

Knowledge bases are displayed as **cards** in a grid (not a table), with your own and those shared with you in one list. Each card shows:

- **Name** — the knowledge base's name, with your access level. Click the card to open it.
- **Description** — what the knowledge base contains.
- **Created on** — when the knowledge base was created.

## Row actions (the three dots)

Each card has a **⋮** menu with actions such as:

- **Open** — view the knowledge base and manage its documents.
- **Edit** — change the knowledge base's description or embedding settings.
- **Assign agents** — choose which agents can use the knowledge base.
- **Share** — share the knowledge base with other users.
- **Delete** — remove the knowledge base.
- **Remove access** — removes a knowledge base shared with you from your list.

## Creating a knowledge base

Click the **Create knowledge base** button. Fill in:

- **Unique name** — _Required._ A unique, descriptive name. **Cannot be changed** after creation.
- **Description** — _Optional_, but recommended.
- **Vector store** — where the embedded content is stored.
- **Embedding provider** — _Required._ The provider used to create embeddings. Some providers also ask for a **Credential** from the Vault that holds your API key.
- **Embedding model** — _Required._ The model used to create embeddings.

Click **Create knowledge base** to save. Then open the knowledge base and use **Add file** or **Add text** to add content. You can also try **Test chunks retrieval** there to check what your agents will find.
