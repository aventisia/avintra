The **Notifications** page lets tenant administrators manage how notifications are delivered across the workspace. Open it from the account menu → **Admin console** → **Notifications**. It has two modes, controlled by a switch at the top: **Manual** and **Auto**.

## Purpose

Use this page to:

- **Broadcast a notification manually** to users in the tenant (create, view, edit, and delete entries in the notifications table).
- **Configure automatic notifications** — enable or disable the system notifications your tenant automatically sends (e.g. low credit, subscription renewal, agent publish, and risk assessment approval).

## The switch

At the top of the page, next to the heading, a two-segment switch lets you flip between:

- **Manual** (the default) — the notifications broadcast table.
- **Auto** — the delivery and notification-type settings panel.

## Manual

This view shows a table of the notifications that have been sent or scheduled, with columns:

- **Title** — the notification subject line.
- **Message** — the notification body text.
- **Type** — Information, Warning, Alert, or Reminder.
- **Status** — Draft, Scheduled, Sent, or Failed.
- **Recipients** — how many users it goes to.
- **Created on** — when it was created.

You can **search** the list, adjust the **columns** shown with the view options, and **select rows** to delete several notifications at once. Each row's actions menu provides **View**, **Edit**, and **Delete**; a sent notification can no longer be edited or deleted.

Click **Create** to compose a notification. Fill in its **Title**, **Message**, optional **Action URL**, **Type**, and **Delivery channel**; choose the **Audience** (All users, Selected users, or Selected roles); and set **Send at** and **Repeat** (None, Daily, Weekly, or Monthly, with **Weekdays**, **Days of month**, and **End repeat on**). Click **Create notification** to save it.

## Auto

This view is a settings panel that lets you configure automatic notifications for the tenant.

### Delivery channel

Choose how automatic notifications are delivered to recipients:

- **Platform** — delivered inside the app.
- **Email** — delivered by email.
- **Both** — delivered via both the platform and email (default).

### Notification types

Enable or disable each automatic notification type for this tenant. All types are turned on by default:

- **Low credit** — notifies tenant admins when the credit balance falls below the **Low credit threshold** (a number greater than 0, default 1000).
- **Subscription** — notifies tenant admins of an upcoming subscription renewal, using **Subscription reminder days** (the number of days before renewal to start sending reminders, default 7).
- **Publish agent** — notifies orchestrator managers when an agent is published and ready for use.
- **Agent risk assessment approval** — notifies the designated approver when an agent risk assessment is submitted for approval.

Enabling **Low credit** or **Subscription** reveals the associated numeric input so you can set the threshold or reminder window. Changes are saved with the **Save changes** button.

## Multi-tenant Notifications

Platform administrators have a separate **Notifications** page under the account menu → **Multi-tenant console** → **Notifications** to broadcast across tenants. It has no Manual/Auto switch. Its table adds a **Tenants** column, and its **Audience** adds **Selected tenants**, where you pick the **Tenants** to notify. Click **Create** to compose one; rows offer **View**, **Edit**, and **Delete**, with editing and deleting unavailable once sent.
