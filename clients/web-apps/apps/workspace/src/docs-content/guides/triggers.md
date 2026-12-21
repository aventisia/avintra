The **Triggers** section (**Configure → Triggers**) lets you create and manage triggers that start an agent automatically when an event occurs. Avintra supports four trigger types, each with its own page under **Triggers**:

- **Time** — run on a schedule (every few minutes, hourly, daily, weekly, or monthly).
- **Email** — start when an email is received.
- **Message** — start when a message arrives in a connected channel.
- **Webhook** — start when an external system calls a webhook URL.

## Purpose

Triggers are how your agents run without manual intervention. Choose the trigger type that matches the event you want to react to, then choose which agents it starts.

## Dev and Prod

Every Configure page has a **Dev** / **Prod** switch next to the **Configure** heading in the sidebar. It chooses which environment's triggers you see and change. In **Prod**, a "You're in PROD mode" banner appears and create and delete actions are locked.

## The table

Each trigger page shows one list with your own triggers and the triggers shared with you. Every table has a **Name** column and an **Agent** or **Agent(s)** column; the other columns depend on the trigger type (for example **Frequency** and **Next trigger time** for time triggers, or **Provider** for email and message triggers). Turn more columns on from **View**.

## Row actions (the three dots)

Each row has a **⋮** menu with actions such as:

- **View** — see the trigger's details.
- **Edit** — change the trigger's configuration.
- **Share** — manage who can access the trigger.
- **Delete** — remove the trigger.
- **Remove access** — removes a trigger shared with you from your list.

To pause a trigger without deleting it, open **Edit** and turn on **Disable trigger**.

## Creating a trigger

Click the **Create** button on the trigger type's page. The fields depend on the trigger type:

- **Time** — choose a frequency, start date, timezone, and the agents to run.
- **Email** — choose the provider, credential, and mailbox to watch, and the agents to run.
- **Message** — choose the provider, credential, and resource to watch, and the agents to run.
- **Webhook** — provide a name and the agent to run; the webhook URL is generated for you.

After creating the trigger, it will start the configured agents whenever the event occurs.
