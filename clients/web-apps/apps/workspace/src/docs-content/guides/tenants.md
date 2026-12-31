The **Tenants** page lets you view and manage all tenants in the deployment. This is a platform-level view. Open it from the account menu → **Multi-tenant console** → **Tenants**.

## Purpose

Use this page to oversee all tenants, review their plans and usage, and manage them from a central place.

## The table

Above the table, summary cards show **Total tenants**, **Consumed credits**, and **Execution time**. The table shows tenants with columns such as:

- **Name** — the tenant's name. Click it to see the tenant's published agents.
- **Plan** — the tenant's subscription plan.
- **Renewal date** — when the plan renews.
- **Users** — how many users the tenant has.
- **Available credits / Consumed credits** — the tenant's credit balance and usage.
- **Execution time** — how long the tenant's agents have run.
- **Last login date** — when someone in the tenant last signed in; if there has been no sign-in activity, the date the tenant was created.

Use the column options to show more, such as **Type**, **Currency**, **Resource type**, **Effective date / Expires on**, **Domain, Country, Employees, Industry**, **Publish agent**, **Jobs**, and **Storage**.

Archived and deleted tenants are hidden by default. Turn on the **Archived** toggle (it shows how many there are) to see only them; archived rows are marked **Archived** and deleted rows are marked **Deleted**. The **Archived** toggle is kept in the URL as `archived=1` and works like the **Archived** toggle on the Agents page.

## Row actions (the three dots)

Each row has a **⋮** menu with actions such as:

- **View** — open the tenant's details.
- **Edit** — change the tenant's details, sign-in settings, or database, or disable the tenant. Not offered on archived or deleted rows.
- **Switch tenant** — switch to the tenant. Not offered on deleted rows.
- **Archive** — end the tenant's active sessions and email its Tenant Admins a 30-day permanent-deletion notice. Its data, roles, spaces, and user accounts are kept during the 30-day window. Offered on active rows.
- **Restore** — clear the archived date, cancel scheduled deletion, and restore access for the tenant's non-disabled users. Offered on archived rows instead of Edit.
- **Delete** — permanently remove the tenant. Not offered on deleted rows.

Deleted rows are view-only: their menu offers only **View**, with no edit, switch, archive, restore, or delete actions. Archive and Restore both ask you to confirm. Tenant detail views show an **Active**, **Archived**, **Disabled**, or **Deleted** status, and archived tenants show their archived date. Tenant pickers omit archived and deleted tenants, and the bulk **Disable** action skips archived and deleted rows.

## Automatic archiving and permanent deletion

Once a day, after the existing midnight UTC jobs (around 00:03 UTC), a background job archives inactive tenants and permanently deletes archived tenants whose 30-day window has passed. The inactivity window depends on the tenant's active subscription plan:

- **Starter (free) tenants** — 1 year without activity.
- **Paid tenants** (an active subscription on a plan priced above zero) — 1 year and 1 month without activity, adding a 1-month grace period.

Inactivity is measured across the whole tenant: the latest session refresh or session end by any user in the tenant keeps the entire tenant active. Creating or editing the tenant, or archiving and restoring it, resets its clock; a tenant that has never had a session is measured from its creation date. The subscription active when the job runs decides the window, so a tenant whose paid subscription lapses falls back to the 1-year window.

The default tenant and system-seeded tenants are never archived automatically, and already disabled, archived, or deleted tenants are left untouched by the archive pass. A super admin can still archive a disabled tenant manually.

Archiving ends the tenant's users' existing sessions and emails every active, non-disabled Tenant Admin a notice that the tenant will be permanently deleted after 30 days, with the deletion date. The notice is sent once per archive event; if the tenant has no active Tenant Admin, nothing is sent and the skip is logged. A failed email does not undo the archive. Archiving never changes subscriptions or billing.

Within 30 days of the archived date, users of an archived tenant can still request verification codes, sign in through password (with or without 2FA), Google/GitHub, Microsoft Entra SSO, or desktop sign-in, and refresh their sessions, and a super admin can switch into the tenant. When a tenant user signs in successfully within that window, the tenant becomes **Active** again, its archived date is cleared, its normal inactivity clock starts again, and it is no longer scheduled for deletion. A super-admin switch does not reactivate the tenant, and Restore does the same manually. Archived tenants stay hidden from tenant pickers and skipped by bulk Disable.

If nobody signs in within 30 days, the daily job changes the tenant to **Deleted**, renames it to `<tenantName>_deleted`, and permanently removes all of its tenant-related data across Accounts, Workspace, file storage, vector indexes, connector credentials, and recordings, keeping only the tenant record. Each tenant is deleted independently, so a failure leaves that tenant **Archived** to be retried on the next run. After 30 days, signing in no longer reactivates or opens a session for the tenant; a **Deleted** tenant cannot be restored, signed in to, or switched into, and later job runs skip it. Deleting a tenant never changes global platform records that are not linked to a tenant.

## Creating a tenant

Click the **Create** button. Fill in the tenant's **Name**, **Domain**, **Type**, **Currency**, **Contract starts** and **Contract renews** dates, **Database** (Shared, Isolated, or Dedicated server), and its sign-in settings, such as two-factor authentication, password login, and idle session timeout.

## Published agents

Click a tenant's name to see its published agents with their daily average credits and runtime. Use **Set fixed credits** on an agent to charge it a fixed amount of credits.

## Tips

- Review tenants regularly to spot inactive or over-consuming accounts.
- Use the search box, the plan filter, and the date range filter to narrow the list.
