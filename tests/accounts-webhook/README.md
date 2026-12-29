# Accounts webhook renewal tests

Signed `order.paid` webhook tests for subscription pricing snapshots, pending frequency application, renewal fallback, and duplicate delivery handling.

Run against a local Accounts API with the current migrations applied and PostgreSQL running:

```sh
node tests/accounts-webhook/webhook-renewal.test.mjs
```

The script reads `ASPNETCORE_URLS`, `POSTGRESQL_ACCOUNTS_DB_NAME`, and `RAZORPAY_WEBHOOK_SECRET` from the API environment or `apis/WorcBackend-legacy/AccountsAPIs/.env.local`, and creates and removes its own disposable plans, subscription, billing history, and credits. Set `WEBHOOK_TEST_API_BASE_URL` to override the API URL, `WEBHOOK_TEST_CA_CERT` to the PEM certificate used by a local HTTPS API, and `PSQL_BIN` to point at `psql` when it is not on `PATH`.
