The **Models** page lets you configure the model providers used by your agents. Choose which AI models are available to your tenant. Open it from the account menu → **Admin console** → **Models**.

## Purpose

Use this page to manage the AI models your agents can use. Connect each provider with a credential from the Vault and enable the models you want.

## The cards

Model providers are displayed as **cards** in a grid (not a table). Use **Search providers...** to find one. Each card shows:

- **Provider** — the provider's name and brand, with an **Enabled** or **Disabled** badge once it is set up.
- **Description** — what the provider offers.
- **Models** — the models currently enabled for this provider.

## Setting up a provider

Click **Setup** on a provider card (or **Configure** if it is already set up) to open the dialog:

1. **Choose a credential** — pick the Vault credential that holds the provider's key, then click **Next**.
2. **Enable models** — switch on the models you want to use, then click **Save**.

Turn on **Disable provider** to stop its models from being used without losing the setup.

## Tips

- Ensure at least one model provider is configured and enabled.
- Add the provider's key to the Vault before you set it up here.
- Choose models that balance quality and cost for your use case.
