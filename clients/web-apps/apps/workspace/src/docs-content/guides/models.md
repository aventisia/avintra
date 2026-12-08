The **Models** page lets you configure the model providers used by your agents. Choose which AI models are available to your tenant. Open it from the account menu → **Admin console** → **Models**.

## Purpose

Use this page to manage the AI models your agents can use. Connect each provider with a credential from the Vault and enable the models you want.

## The cards

Model providers are displayed as **cards** in a grid (not a table), in up to three groups: **Configured providers** (set up for your tenant, shown once you set one up), **Popular providers** (the model makers and hosts most teams start with), and **Other providers** (everything else). Use **Search providers...** to find one. Each card shows:

- **Provider** — the provider's name and brand, its status (**Enabled**, **Disabled**, or **Not set up**), and how many models are enabled.
- **Description** — what the provider offers.
- **Models** — the first enabled models; click **+N** to see them all.

A card you have set up also has a switch that turns the provider on or off at once, without opening it. Cards keep their place when you flip it.

## Setting up a provider

Click a provider card to open that provider's own page. It has its own address, so you can bookmark it, reload it, and use the browser's back button.

1. **Enabled** — turn the provider on or off. While it is off nothing can use its models, but its credential and model choices are kept.
2. **Credential** — pick the Vault credential that holds the provider's key. If there is none yet, use **Go to Credentials** to add one first.
3. **Models** — they appear as soon as a credential is chosen. Tick a model to enable it. Switch between **All** and **Enabled**, search by name or capability, and use the checkbox in the list header to enable or clear every model shown. Enabled models are listed first when the page opens. A model marked **Not listed** is enabled but no longer offered by the provider; clear it to stop using it.
4. Click **Save changes** to return to the cards, or use the **Models** link above to go back without saving. The bar at the bottom shows when you have unsaved changes, and leaving with unsaved changes asks you to confirm.

## Tips

- Ensure at least one model provider is configured and enabled.
- Add the provider's key to the Vault before you set it up here.
- Choose models that balance quality and cost for your use case.
