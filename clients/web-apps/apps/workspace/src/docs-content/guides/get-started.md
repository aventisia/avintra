Welcome to your new tenant! This **Get Started** guide walks you through the five steps to set up your workspace and build your first agent. Follow them in order.

> **Tip:** A tenant admin sees this checklist each time they sign in until they mark it complete or choose **Don't show again**; **Remind me later** hides it for a week. Reopen it any time by searching **Get started** in the search box at the top of the page.

## Step 1 — Invite users

The only way for someone to join your tenant is for you (the Tenant Admin) to invite them. There is no self-sign-up for tenant members.

- Open the account menu and choose **Admin console**, then **Users**.
- Click the **Invite** button, enter the person's first name, last name and email, and choose their roles and spaces.
- Invited users appear in the users table and receive access based on their role.

## Step 2 — Define Spaces

Spaces let you organize users and resources into logical groups (for example, by team or project). Define spaces to match how you want to segment your work.

- Open the account menu and choose **Admin console**, then **Spaces**.
- Click **Create space** and give it a name and an optional description.
- Add people to a space with the **Spaces** field when you invite or edit a user.

> **Note:** Click the **?** button at the top of any page (or press **?**) to open the help guide for that page.

## Step 3 — Save your credentials in the Vault

Store the credentials for the applications you want to use in the **Vault**. Secrets are encrypted at rest and access is audited.

- Go to **Configure → Vault**.
- Click **Add credential**, choose the app or service, then fill in the fields it asks for (such as a unique name and the sign-in details). Apps that use OAuth ask you to sign in and grant access.
- Reference these credentials from your agents when they connect to external systems.

## Step 4 — Enable Models

Connect and enable the AI models your agents will use.

- Open the account menu and choose **Admin console**, then **Models**.
- On a provider card, click **Setup**, choose the Vault credential that holds the provider's key, then pick the models you want to enable.
- Ensure at least one model provider is configured and active before you build an agent.

## Step 5 — Create your first agent in Build

Once users, spaces, credentials, and models are ready, you can build your first agent.

- Click **Agents** in the sidebar.
- Click **Create**, give it a name, choose a type (**Automation agent**, **Chat agent**, **Voice Agent**, or **Block**), and add an optional description.
- Open the agent to build out its workflow by chaining nodes, then test and publish it.

## You're all set

That's it — you've completed the core setup. You can now invite more users, extend your spaces, add more credentials and models, and continue building agents.
