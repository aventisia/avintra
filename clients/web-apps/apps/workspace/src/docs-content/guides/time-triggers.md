The **Time** triggers page (**Configure → Triggers → Time**) lets you create and manage triggers that run an agent automatically on a schedule.

## Purpose

A time trigger starts the configured agents at regular intervals (e.g. every day at a specific time) or on a recurring schedule. Use it when you want an agent to run on a timed cadence.

## The layout

The page shows one list with your own triggers and the triggers shared with you. Use the **Dev** / **Prod** switch next to the **Configure** heading in the sidebar to choose the environment; in **Prod**, create and delete actions are locked.

## The table

The page shows a table of time triggers with these columns:

- **Name** — the trigger's name.
- **Frequency** — how often the trigger runs.
- **Next trigger time** — when the trigger will run next.
- **Agent(s)** — which agents the trigger starts.

**Last triggered**, **Timezone**, **Effective date**, **Created by / Created on**, and **Last modified by / Last modified on** are hidden by default; turn them on from **View**.

## Row actions (the three dots)

Each row has a **⋮** menu with actions such as:

- **View** — see the trigger's details.
- **Edit** — change the trigger's schedule.
- **Share** — manage who can access the trigger.
- **Delete** — remove the trigger.
- **Remove access** — removes a trigger shared with you from your list.

## Creating a time trigger

Click the **Create** button. Fill in:

- **Unique name** — _Required._ A unique name for the trigger. **Cannot be changed** after creation.
- **Timezone** — _Required._ The timezone the schedule runs in.
- **Frequency** — _Required._ **Minute By Minute**, **Hourly**, **Days**, **Weekly**, or **Monthly (day of month)**, with the interval and times for that choice.
- **Starts on** — _Required._ The date and time the schedule starts.
- **Ends on** — _Optional._ When the trigger should stop.
- **Exception hours** — _Optional._ Hours of the day to skip.
- **Exception weekdays** — _Optional._ Weekdays to skip (e.g. weekends).
- **Exception dates** — _Optional._ Specific dates to skip.
- **Agents** — _Required._ The agents to run at each scheduled time.

When you edit a trigger, the **Disable trigger** switch pauses it without deleting it.

After creating, the trigger runs the selected agents on the schedule.
