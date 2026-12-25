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
- **Last login date** — when someone in the tenant last signed in; if there has been no sign-in activity, the tenant's creation or last-modified date.

Use the column options to show more, such as **Type**, **Currency**, **Resource type**, **Effective date / Expires on**, **Domain, Country, Employees, Industry**, **Publish agent**, **Jobs**, and **Storage**.

Archived tenants are hidden by default. Turn on the **Archived** toggle (it shows how many there are) to see only them; archived rows are marked **Archived**. The **Archived** toggle is kept in the URL as `archived=1` and works like the **Archived** toggle on the Agents page.

## Row actions (the three dots)

Each row has a **⋮** menu with actions such as:

- **View** — open the tenant's details.
- **Edit** — change the tenant's details, sign-in settings, or database, or disable the tenant. Not offered on archived rows.
- **Switch tenant** — switch to the tenant. Not offered on archived rows.
- **Archive** — end the tenant's active sessions and block sign-in until it is restored; its data, roles, spaces, and user accounts are kept. Offered on active rows.
- **Restore** — clear the archived state and restore access for the tenant's non-disabled users. Offered on archived rows instead of Edit and Switch tenant.
- **Delete** — remove the tenant. Still offered on archived rows.

Archive and Restore both ask you to confirm. Tenant detail views show an **Archived** status. Tenant pickers omit archived tenants, and the bulk **Disable** action skips archived rows.

## Automatic tenant archiving

Once a day, after the existing midnight UTC jobs (around 00:03 UTC), a background job archives inactive tenants. The inactivity window depends on the tenant's active subscription plan:

- **Starter (free) tenants** — 1 year without activity.
- **Paid tenants** (an active subscription on a plan priced above zero) — 1 year and 1 month without activity, adding a 1-month grace period.

Inactivity is measured across the whole tenant: the latest session refresh or session end by any user in the tenant keeps the entire tenant active. Creating or editing the tenant, or archiving and restoring it, resets its clock; a tenant that has never had a session is measured from its creation date. The subscription active when the job runs decides the window, so a tenant whose paid subscription lapses falls back to the 1-year window.

The default tenant and system-seeded tenants are never archived automatically, and already disabled or archived tenants are left untouched. A super admin can still archive a disabled tenant manually.

Archiving ends the tenant's users' existing sessions. Users of an archived tenant cannot sign in through password, Google/GitHub, Microsoft Entra SSO, or desktop sign-in, cannot request verification codes, and cannot refresh a session; they see an archived message. Archiving never changes subscriptions or billing, and an archived tenant can still be deleted. Restoring is manual only: it clears the archived state, restores access for users that are not individually disabled, and starts a fresh inactivity window for the tenant's current plan.

## Creating a tenant

Click the **Create** button. Fill in the tenant's **Name**, **Domain**, **Type**, **Currency**, **Contract starts** and **Contract renews** dates, **Database** (Shared, Isolated, or Dedicated server), and its sign-in settings, such as two-factor authentication, password login, and idle session timeout.

## Published agents

Click a tenant's name to see its published agents with their daily average credits and runtime. Use **Set fixed credits** on an agent to charge it a fixed amount of credits.

## Tips

- Review tenants regularly to spot inactive or over-consuming accounts.
- Use the search box, the plan filter, and the date range filter to narrow the list.
