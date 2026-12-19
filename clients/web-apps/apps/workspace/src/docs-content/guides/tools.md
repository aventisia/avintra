The **Tools** page (**Configure → Tools**) lets you create and manage tools that connect agents to external systems and APIs. Configure a tool with its endpoint, methods, and authentication, then call it from a node in your agent.

## Purpose

Tools extend what your agents can do by letting them interact with external services. For example, a tool might call a REST API, query a database, or send a message to another system.

## Dev and Prod

Every Configure page has a **Dev** / **Prod** switch next to the **Configure** heading in the sidebar. It chooses which environment's tools you see and change. In **Prod**, a "You're in PROD mode" banner appears and create and delete actions are locked.

## The tabs

- **All** — your own tools and the tools shared with you.
- **Library** — ready-made tools provided by Avintra. Enable the ones you want to use.

## The cards

Tools are displayed as **cards** in a grid (not a table). Each card shows:

- **Name** — the tool's name, with its icon and your access level. Click the card to open it.
- **Description** — what the tool does.

## Row actions (the three dots)

Each card has a **⋮** menu with actions such as:

- **View** — view the tool details.
- **Edit** — change the tool's configuration.
- **Assign agents** — choose which agents can use the tool.
- **Share** — share the tool with other users.
- **Delete** — remove the tool.
- **Remove access** — removes a tool shared with you from your list.

Library tools offer **View** and **Enable** / **Disable** instead.

## Creating a tool

Click the **Create tool** button. Creating a tool takes three steps:

1. **Details** — enter the **Name**, an optional **Description**, the **Base URL** of the external API, an optional **Icon URL**, and the **Methods** the tool can call. Each method is one request (a name, HTTP method, and endpoint); the OpenAPI spec is generated from them.
2. **Authenticate** — choose the **Authentication type** (**No authentication**, **API key (header)**, **API key (query)**, **Bearer token**, or **Basic authentication**) and, if needed, the Vault **Credential** to use.
3. **Playground** — try the tool's methods before you save.

After creating the tool, call it from a node in your agent.
