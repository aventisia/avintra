The **Queues** page (**Configure → Queues**) lets you create and manage queues. A **queue** holds work items that wait to be processed by an agent or a user. Queues decouple the producers of work from the consumers, letting you balance load and process items reliably.

## Purpose

Use queues to organize incoming work and route it to the right agents. For example, an email trigger can drop incoming emails into a queue, and an agent processes each item in turn.

## Dev and Prod

Every Configure page has a **Dev** / **Prod** switch next to the **Configure** heading in the sidebar. It chooses which environment's records you see and change. In **Prod**, a "You're in PROD mode" banner appears and create and delete actions are locked.

## The table

The page shows one list with your own queues and the queues shared with you. The key columns are:

- **Name** — the queue's name. Click it to open the queue's work items.
- **Type** — who processes the items (**Agent** or **User**).
- **Processing mode** — how items are picked (**Flexible** or **Fifo**).
- **Agent** — which agents process items from this queue.
- **Last updated at** — when the queue was last changed.

**Active work items**, **Created by**, and **Created on** are hidden by default; turn them on from **View**.

## Row actions (the three dots)

Each row has a **⋮** menu with actions such as:

- **View** — see the queue's details (in Prod).
- **Edit** — change the queue's settings.
- **Assign agents** — choose which agents process items from this queue.
- **Upload items** — add work items from a JSON, CSV, or Excel file.
- **Share** — share the queue with other users.
- **Delete** — deletes the queue.
- **Remove access** — removes a queue shared with you from your list.

## Creating a queue

Click **Create**. Fill in:

- **Unique name** — _Required._ A unique name for the queue.
- **Description** — _Optional._
- **Instance type** — **Agent** or **User**.
- **Processing mode** — **Flexible** or **Fifo**.
- **Max retries** — _Required._ How many times a failed item is retried.
- **Credential** — _Optional._ A Vault credential for the queue.
- **Work item schema** and **Disposition statuses** — _Optional._ JSON describing the item data and the closing statuses users can pick.
- **Enforce unique references** and **Store in encrypted format** — switches to block duplicate items and to encrypt item data at rest.

When you edit a queue, a **Disable record** switch is also available.
