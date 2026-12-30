import crypto from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import https from "node:https";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const accountsLocalEnvPath = path.join(
  repoRoot,
  "apis/WorcBackend-legacy/AccountsAPIs/.env.local",
);

const readEnvFile = (filePath) => {
  if (!fs.existsSync(filePath)) return {};
  const values = {};
  for (const line of fs.readFileSync(filePath, "utf8").split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const separator = trimmed.indexOf("=");
    if (separator < 0) continue;
    values[trimmed.slice(0, separator).trim()] = trimmed.slice(separator + 1).trim();
  }
  return values;
};

const accountsLocalEnv = readEnvFile(accountsLocalEnvPath);
const setting = (key, fallback = "") =>
  accountsLocalEnv[key] ?? process.env[key] ?? fallback;

const configuredServiceUrl = accountsLocalEnv.ASPNETCORE_URLS?.split(";")[0]?.trim();
const apiBase = (
  process.env.WEBHOOK_TEST_API_BASE_URL ??
  (configuredServiceUrl
    ? `${configuredServiceUrl.replace(/\/$/, "")}/api`
    : process.env.ACCOUNTS_API_BASE_URL ?? "http://localhost:4000/api")
).replace(/\/$/, "");

const webhookSecret = setting("RAZORPAY_WEBHOOK_SECRET");
const trustedCaCertificate = process.env.WEBHOOK_TEST_CA_CERT
  ? fs.readFileSync(process.env.WEBHOOK_TEST_CA_CERT)
  : undefined;
const dbHost = setting("POSTGRESQL_HOST", "localhost");
const dbPort = setting("POSTGRESQL_PORT", "5432");
const dbUser = setting("POSTGRESQL_USERNAME", "postgres");
const dbPassword = setting("POSTGRESQL_PASSWORD");
const dbName = setting("POSTGRESQL_ACCOUNTS_DB_NAME", "AccountsDb");

const resolvePsql = () => {
  if (process.env.PSQL_BIN) return process.env.PSQL_BIN;

  const onPath = spawnSync("psql", ["--version"], { encoding: "utf8" });
  if (!onPath.error && onPath.status === 0) return "psql";

  if (process.platform === "win32") {
    const programFiles = process.env.ProgramFiles ?? "C:\\Program Files";
    const postgresRoot = path.join(programFiles, "PostgreSQL");
    if (fs.existsSync(postgresRoot)) {
      const versions = fs
        .readdirSync(postgresRoot)
        .sort((a, b) => Number(b) - Number(a));
      for (const version of versions) {
        const candidate = path.join(postgresRoot, version, "bin", "psql.exe");
        if (fs.existsSync(candidate)) return candidate;
      }
    }
  }

  return "psql";
};

const psqlBin = resolvePsql();

const sql = (query) => {
  const result = spawnSync(
    psqlBin,
    [
      "-h",
      dbHost,
      "-p",
      dbPort,
      "-U",
      dbUser,
      "-d",
      dbName,
      "-v",
      "ON_ERROR_STOP=1",
      "-At",
      "-F",
      "|",
      "-c",
      query,
    ],
    {
      env: { ...process.env, PGPASSWORD: dbPassword },
      encoding: "utf8",
    },
  );

  if (result.error) throw result.error;
  if (result.status !== 0) {
    throw new Error(`psql failed (${result.status}): ${result.stderr}\nQUERY:\n${query}`);
  }

  return result.stdout.trim();
};

const jsonQuery = (query) => {
  const output = sql(query);
  return output ? JSON.parse(output) : null;
};

const quote = (value) => `'${String(value).replaceAll("'", "''")}'`;
const quoteOrNull = (value) => (value === null || value === undefined ? "null" : quote(value));
const uuidOrNull = (value) => (value ? quote(value) : "null");
const numberOrNull = (value) => (value === null || value === undefined ? "null" : String(value));
const fixtureIds = [];

const postJson = (url, body, headers = {}) =>
  new Promise((resolve, reject) => {
    const parsedUrl = new URL(url);
    const transport = parsedUrl.protocol === "https:" ? https : http;
    const requestOptions = {
      protocol: parsedUrl.protocol,
      hostname: parsedUrl.hostname,
      port: parsedUrl.port,
      path: `${parsedUrl.pathname}${parsedUrl.search}`,
      method: "POST",
      headers: {
        "content-type": "application/json",
        "content-length": Buffer.byteLength(body),
        ...headers,
      },
    };
    if (parsedUrl.protocol === "https:" && trustedCaCertificate) {
      requestOptions.ca = trustedCaCertificate;
    }
    const request = transport.request(requestOptions, (response) => {
      let responseBody = "";
      response.setEncoding("utf8");
      response.on("data", (chunk) => {
        responseBody += chunk;
      });
      response.on("end", () => {
        resolve({ status: response.statusCode ?? 0, body: responseBody });
      });
    });
    request.on("error", reject);
    request.end(body);
  });

const sendOrderPaid = async (orderId, { paymentId, amount, currency = "USD", status = "captured" }) => {
  const payload = JSON.stringify({
    event: "order.paid",
    payload: {
      payment: {
        entity: {
          id: paymentId,
          order_id: orderId,
          status,
          amount: Math.round(amount * 100),
          currency,
        },
      },
    },
  });
  const signature = crypto.createHmac("sha256", webhookSecret).update(payload).digest("hex");
  return postJson(`${apiBase}/webhook`, payload, { "X-Razorpay-Signature": signature });
};

const results = [];
const check = (name, condition, detail = "") => {
  results.push({ name, pass: Boolean(condition) });
  console.log(`${condition ? "PASS" : "FAIL"} ${name}${detail ? ` :: ${detail}` : ""}`);
};

const dateOnly = (value) => (value ? String(value).slice(0, 10) : null);

const currentPlanDefaults = {
  price: 100,
  maxCredits: 30000,
  maxPublishedItems: 1,
  historyRetentionDays: 30,
  maxSpaces: 2,
  storageLimitMB: 200,
  maxUsers: 3,
};

const pendingPlanDefaults = {
  price: 1000,
  maxCredits: 360000,
  maxPublishedItems: 7,
  historyRetentionDays: 60,
  maxSpaces: 5,
  storageLimitMB: 500,
  maxUsers: 10,
};

const createFixture = ({ withPending = true, order = null } = {}) => {
  const fixture = {
    tenantId: crypto.randomUUID(),
    currentPlanId: crypto.randomUUID(),
    pendingPlanId: withPending ? crypto.randomUUID() : null,
    subscriptionId: crypto.randomUUID(),
    billingDetailId: crypto.randomUUID(),
    billingHistoryId: order ? crypto.randomUUID() : null,
    orderId: order?.orderId ?? null,
  };
  fixtureIds.push(fixture);

  const planRows = [
    `(
      ${quote(fixture.currentPlanId)}, 'Pro', ${currentPlanDefaults.maxCredits}, ${currentPlanDefaults.maxPublishedItems},
      ${currentPlanDefaults.historyRetentionDays}, ${currentPlanDefaults.maxSpaces}, ${currentPlanDefaults.storageLimitMB},
      ${currentPlanDefaults.maxUsers}, ${quote(userId)}, now(), ${quote(userId)}, now(), false,
      ${currentPlanDefaults.price}, 'Pro', 141, 0, null, ${quote(`webhook-test-current-${fixture.currentPlanId}`)},
      false, 'Current', false
    )`,
  ];
  if (fixture.pendingPlanId) {
    planRows.push(`(
      ${quote(fixture.pendingPlanId)}, 'Pro', ${pendingPlanDefaults.maxCredits}, ${pendingPlanDefaults.maxPublishedItems},
      ${pendingPlanDefaults.historyRetentionDays}, ${pendingPlanDefaults.maxSpaces}, ${pendingPlanDefaults.storageLimitMB},
      ${pendingPlanDefaults.maxUsers}, ${quote(userId)}, now(), ${quote(userId)}, now(), false,
      ${pendingPlanDefaults.price}, 'Pro', 141, 1, null, ${quote(`webhook-test-pending-${fixture.pendingPlanId}`)},
      false, 'Current', false
    )`);
  }

  const statements = [
    `insert into "SubscriptionPlans" (
      "Id", "Name", "MaxCredits", "MaxPublishedItems", "HistoryRetentionDays", "MaxSpaces",
      "StorageLimitMB", "MaxUsers", "CreatedByUserId", "CreatedOn", "LastModifiedByUserId",
      "LastModifiedOn", "IsDisabled", "Price", "Type", "Currency", "Frequency", "RazorpayPlanId",
      "UniqueName", "IsDefault", "Status", "IncludeTax"
    ) values ${planRows.join(",")};`,
    `insert into "TenantSubscriptions" (
      "Id", "TenantId", "PlanId", "CreatedByUserId", "CreatedOn", "LastModifiedByUserId",
      "LastModifiedOn", "IsDisabled", "Frequency", "IsActive", "HistoryRetentionDays", "MaxCredits",
      "MaxPublishedItems", "MaxSpaces", "MaxUsers", "RazorpaySubscriptionId", "StorageLimitMB",
      "NextBillingDate", "Status", "IsRecurringPayment", "PendingPlanId", "PendingFrequency"
    ) values (
      ${quote(fixture.subscriptionId)}, ${quote(fixture.tenantId)}, ${quote(fixture.currentPlanId)},
      ${quote(userId)}, now(), ${quote(userId)}, now(), false, 'Monthly', true,
      ${currentPlanDefaults.historyRetentionDays}, ${currentPlanDefaults.maxCredits},
      ${currentPlanDefaults.maxPublishedItems}, ${currentPlanDefaults.maxSpaces}, ${currentPlanDefaults.maxUsers},
      null, ${currentPlanDefaults.storageLimitMB}, '2099-01-28T00:00:00Z', 'Active', false,
      ${uuidOrNull(fixture.pendingPlanId)}, ${fixture.pendingPlanId ? "'Yearly'" : "null"}
    );`,
    `insert into "BillingDetails" (
      "Id", "TenantId", "AddressLine1", "City", "PostalCode", "State", "Country",
      "IsWillingToFileGst", "SubscriptionId", "CreatedByUserId", "CreatedOn", "LastModifiedByUserId",
      "LastModifiedOn", "IsDisabled", "BillingEmail", "ContactPerson"
    ) values (
      ${quote(fixture.billingDetailId)}, ${quote(fixture.tenantId)}, '1 Test Street', 'Test City',
      '10001', 'Test State', 'UnitedStates', false, ${quote(fixture.subscriptionId)},
      ${quote(userId)}, now(), ${quote(userId)}, now(), false, 'webhook-test@example.com', 'Webhook Test'
    );`,
  ];

  if (order) {
    const pricedPlanId =
      order.pricedPlanId === "current"
        ? fixture.currentPlanId
        : order.pricedPlanId === "pending"
          ? fixture.pendingPlanId
          : order.pricedPlanId;
    statements.push(`insert into "BillingHistories" (
      "Id", "TenantId", "Currency", "Amount", "PricedPlanId", "PricedAmount", "PricedCurrency",
      "RazorpayPaymentId", "RazorpayOrderId", "RazorpayInvoiceId", "PaymentStatus", "InvoiceLink",
      "BillingDetailId", "CreatedByUserId", "CreatedOn", "LastModifiedByUserId", "LastModifiedOn",
      "IsDisabled", "Quantity", "Type", "SubscriptionId"
    ) values (
      ${quote(fixture.billingHistoryId)}, ${quote(fixture.tenantId)}, 'USD',
      ${numberOrNull(order.amount ?? order.pricedAmount ?? currentPlanDefaults.price)},
      ${uuidOrNull(pricedPlanId)}, ${numberOrNull(order.pricedAmount)}, ${quoteOrNull(order.pricedCurrency)},
      null, ${quote(order.orderId)}, null, 'Created', null,
      ${quote(fixture.billingDetailId)}, ${quote(userId)}, now(), ${quote(userId)}, now(), false,
      0, 'Subscription', ${quote(fixture.subscriptionId)}
    );`);
  }

  sql(statements.join("\n"));
  return fixture;
};

const getSubscription = (subscriptionId) =>
  jsonQuery(`select row_to_json(t)::text from (
    select "PlanId", "Frequency", "IsActive", "Status", "MaxCredits", "MaxPublishedItems",
      "HistoryRetentionDays", "MaxSpaces", "StorageLimitMB", "MaxUsers", "NextBillingDate",
      "PendingPlanId", "PendingFrequency"
    from "TenantSubscriptions"
    where "Id" = ${quote(subscriptionId)}
  ) t;`);

const getBillingHistory = (billingHistoryId) =>
  jsonQuery(`select row_to_json(t)::text from (
    select "PaymentStatus", "RazorpayPaymentId", "Amount", "Currency",
      "PricedPlanId", "PricedAmount", "PricedCurrency"
    from "BillingHistories"
    where "Id" = ${quote(billingHistoryId)}
  ) t;`);

const countCredits = (subscriptionId) =>
  Number(
    sql(`select count(*) from "TenantCredits" where "SubscriptionId" = ${quote(subscriptionId)};`),
  );

const getLatestCredit = (subscriptionId) =>
  jsonQuery(`select row_to_json(t)::text from (
    select "AvailableCredits", "ExpiredOn", "Type"
    from "TenantCredits"
    where "SubscriptionId" = ${quote(subscriptionId)}
    order by "CreatedOn" desc
    limit 1
  ) t;`);

const cleanupFixtures = () => {
  if (fixtureIds.length === 0) return;

  const tenantIds = fixtureIds.map((fixture) => fixture.tenantId);
  const subscriptionIds = fixtureIds.map((fixture) => fixture.subscriptionId);
  const planIds = fixtureIds
    .flatMap((fixture) => [fixture.currentPlanId, fixture.pendingPlanId])
    .filter(Boolean);
  const billingDetailIds = fixtureIds.map((fixture) => fixture.billingDetailId);
  const billingHistoryIds = fixtureIds
    .map((fixture) => fixture.billingHistoryId)
    .filter(Boolean);

  const creditIds = sql(
    `select "Id" from "TenantCredits" where "SubscriptionId" in (${subscriptionIds.map(quote).join(",")});`,
  )
    .split(/\r?\n/)
    .filter(Boolean);

  const entityIds = [
    ...tenantIds,
    ...planIds,
    ...subscriptionIds,
    ...billingDetailIds,
    ...billingHistoryIds,
    ...creditIds,
  ];

  sql(`delete from "AuditLogs" where "EntityId" in (${entityIds.map(quote).join(",")});`);
  sql(
    `delete from "TenantCredits" where "SubscriptionId" in (${subscriptionIds.map(quote).join(",")}) or "TenantId" in (${tenantIds.map(quote).join(",")});`,
  );
  sql(
    `delete from "BillingHistories" where "BillingDetailId" in (${billingDetailIds.map(quote).join(",")}) or "TenantId" in (${tenantIds.map(quote).join(",")});`,
  );
  sql(
    `delete from "BillingDetails" where "SubscriptionId" in (${subscriptionIds.map(quote).join(",")}) or "TenantId" in (${tenantIds.map(quote).join(",")});`,
  );
  sql(
    `delete from "TenantSubscriptions" where "Id" in (${subscriptionIds.map(quote).join(",")}) or "TenantId" in (${tenantIds.map(quote).join(",")});`,
  );
  sql(`delete from "SubscriptionPlans" where "Id" in (${planIds.map(quote).join(",")});`);
};

if (!webhookSecret) {
  throw new Error(
    "RAZORPAY_WEBHOOK_SECRET is required (set it in the API environment or AccountsAPIs/.env.local).",
  );
}

const userId = sql(`select "Id" from "AspNetUsers" order by "CreatedOn" limit 1;`);
if (!userId) {
  throw new Error("The Accounts database needs at least one AspNetUsers row to run this test.");
}

try {
  const pendingFixture = createFixture({
    withPending: true,
    order: {
      orderId: `order_test_pending_${crypto.randomUUID()}`,
      pricedPlanId: "pending",
      pricedAmount: pendingPlanDefaults.price,
      pricedCurrency: "USD",
    },
  });
  sql(
    `update "SubscriptionPlans" set "Price" = 1200, "MaxCredits" = 400000 where "Id" = ${quote(pendingFixture.pendingPlanId)};`,
  );

  const pendingPaymentId = `pay_test_pending_${crypto.randomUUID()}`;
  const pendingResponse = await sendOrderPaid(pendingFixture.orderId, {
    paymentId: pendingPaymentId,
    amount: pendingPlanDefaults.price,
  });
  const pendingSubscription = getSubscription(pendingFixture.subscriptionId);
  const pendingBilling = getBillingHistory(pendingFixture.billingHistoryId);
  const pendingCredit = getLatestCredit(pendingFixture.subscriptionId);

  check("pending: signed order.paid accepted", pendingResponse.status === 200, `${pendingResponse.status} ${pendingResponse.body}`);
  check(
    "pending: applies priced pending plan after plan price drift",
    pendingSubscription.PlanId === pendingFixture.pendingPlanId &&
      pendingSubscription.Frequency === "Yearly" &&
      pendingSubscription.IsActive === true &&
      pendingSubscription.Status === "Active" &&
      Number(pendingSubscription.MaxCredits) === 400000 &&
      pendingSubscription.MaxPublishedItems === pendingPlanDefaults.maxPublishedItems &&
      pendingSubscription.HistoryRetentionDays === pendingPlanDefaults.historyRetentionDays &&
      pendingSubscription.MaxSpaces === pendingPlanDefaults.maxSpaces &&
      pendingSubscription.StorageLimitMB === pendingPlanDefaults.storageLimitMB &&
      pendingSubscription.MaxUsers === pendingPlanDefaults.maxUsers &&
      dateOnly(pendingSubscription.NextBillingDate) === "2100-01-28" &&
      pendingSubscription.PendingPlanId === null &&
      pendingSubscription.PendingFrequency === null,
    JSON.stringify(pendingSubscription),
  );
  check(
    "pending: captures snapshot match and clears pending marker",
    pendingBilling.PaymentStatus === "Captured" &&
      pendingBilling.RazorpayPaymentId === pendingPaymentId &&
      Number(pendingBilling.Amount) === pendingPlanDefaults.price &&
      pendingBilling.Currency === "USD" &&
      pendingBilling.PricedPlanId === pendingFixture.pendingPlanId &&
      Number(pendingBilling.PricedAmount) === pendingPlanDefaults.price &&
      pendingBilling.PricedCurrency === "USD",
    JSON.stringify(pendingBilling),
  );
  check(
    "pending: grants credits for the applied plan",
    countCredits(pendingFixture.subscriptionId) === 1 &&
      Number(pendingCredit?.AvailableCredits) === 400000 &&
      pendingCredit?.Type === "Subscription" &&
      dateOnly(pendingCredit?.ExpiredOn) === "2100-01-28",
    JSON.stringify({ count: countCredits(pendingFixture.subscriptionId), credit: pendingCredit }),
  );

  const pendingReplay = await sendOrderPaid(pendingFixture.orderId, {
    paymentId: pendingPaymentId,
    amount: pendingPlanDefaults.price,
  });
  check(
    "idempotency: replay keeps subscription and credits unchanged",
    pendingReplay.status === 200 &&
      JSON.stringify(getSubscription(pendingFixture.subscriptionId)) === JSON.stringify(pendingSubscription) &&
      countCredits(pendingFixture.subscriptionId) === 1,
    `${pendingReplay.status} credits=${countCredits(pendingFixture.subscriptionId)}`,
  );

  const currentFixture = createFixture({
    withPending: true,
    order: {
      orderId: `order_test_current_${crypto.randomUUID()}`,
      pricedPlanId: "current",
      pricedAmount: currentPlanDefaults.price,
      pricedCurrency: "USD",
    },
  });
  const currentResponse = await sendOrderPaid(currentFixture.orderId, {
    paymentId: `pay_test_current_${crypto.randomUUID()}`,
    amount: currentPlanDefaults.price,
  });
  const currentSubscription = getSubscription(currentFixture.subscriptionId);
  const currentCredit = getLatestCredit(currentFixture.subscriptionId);
  check(
    "current: matching current-plan order renews current plan and keeps pending",
    currentResponse.status === 200 &&
      currentSubscription.PlanId === currentFixture.currentPlanId &&
      currentSubscription.Frequency === "Monthly" &&
      Number(currentSubscription.MaxCredits) === currentPlanDefaults.maxCredits &&
      currentSubscription.PendingPlanId === currentFixture.pendingPlanId &&
      currentSubscription.PendingFrequency === "Yearly" &&
      dateOnly(currentSubscription.NextBillingDate) === "2099-02-28" &&
      countCredits(currentFixture.subscriptionId) === 1 &&
      Number(currentCredit?.AvailableCredits) === currentPlanDefaults.maxCredits &&
      dateOnly(currentCredit?.ExpiredOn) === "2099-02-28",
    JSON.stringify({ status: currentResponse.status, subscription: currentSubscription, credit: currentCredit }),
  );

  const mismatchFixture = createFixture({
    withPending: true,
    order: {
      orderId: `order_test_mismatch_${crypto.randomUUID()}`,
      pricedPlanId: "current",
      pricedAmount: currentPlanDefaults.price,
      pricedCurrency: "USD",
    },
  });
  const mismatchBefore = getSubscription(mismatchFixture.subscriptionId);
  const mismatchResponse = await sendOrderPaid(mismatchFixture.orderId, {
    paymentId: `pay_test_mismatch_${crypto.randomUUID()}`,
    amount: 999,
  });
  const mismatchBilling = getBillingHistory(mismatchFixture.billingHistoryId);
  check(
    "mismatch: payment not matching snapshot is recorded but skips renewal and credits",
    mismatchResponse.status === 200 &&
      JSON.stringify(getSubscription(mismatchFixture.subscriptionId)) === JSON.stringify(mismatchBefore) &&
      countCredits(mismatchFixture.subscriptionId) === 0 &&
      mismatchBilling.PaymentStatus === "Captured" &&
      Number(mismatchBilling.Amount) === 999,
    JSON.stringify({ status: mismatchResponse.status, subscription: getSubscription(mismatchFixture.subscriptionId), billing: mismatchBilling }),
  );

  const staleFixture = createFixture({
    withPending: false,
    order: {
      orderId: `order_test_stale_${crypto.randomUUID()}`,
      pricedPlanId: crypto.randomUUID(),
      pricedAmount: currentPlanDefaults.price,
      pricedCurrency: "USD",
    },
  });
  const staleBefore = getSubscription(staleFixture.subscriptionId);
  const staleResponse = await sendOrderPaid(staleFixture.orderId, {
    paymentId: `pay_test_stale_${crypto.randomUUID()}`,
    amount: currentPlanDefaults.price,
  });
  const staleBilling = getBillingHistory(staleFixture.billingHistoryId);
  check(
    "unknown plan: matching amount for a priced plan that no longer exists skips renewal and credits",
    staleResponse.status === 200 &&
      JSON.stringify(getSubscription(staleFixture.subscriptionId)) === JSON.stringify(staleBefore) &&
      countCredits(staleFixture.subscriptionId) === 0 &&
      staleBilling.PaymentStatus === "Captured" &&
      Number(staleBilling.Amount) === currentPlanDefaults.price,
    JSON.stringify({ status: staleResponse.status, subscription: getSubscription(staleFixture.subscriptionId), billing: staleBilling }),
  );

  const cancelledFixture = createFixture({
    withPending: true,
    order: {
      orderId: `order_test_cancelled_${crypto.randomUUID()}`,
      pricedPlanId: "pending",
      pricedAmount: pendingPlanDefaults.price,
      pricedCurrency: "USD",
    },
  });
  sql(
    `update "TenantSubscriptions" set "PendingPlanId" = null, "PendingFrequency" = null where "Id" = ${quote(cancelledFixture.subscriptionId)};`,
  );
  const cancelledResponse = await sendOrderPaid(cancelledFixture.orderId, {
    paymentId: `pay_test_cancelled_${crypto.randomUUID()}`,
    amount: pendingPlanDefaults.price,
  });
  const cancelledSubscription = getSubscription(cancelledFixture.subscriptionId);
  check(
    "cancelled change: paying an order priced before the cancel applies the paid plan",
    cancelledResponse.status === 200 &&
      cancelledSubscription.PlanId === cancelledFixture.pendingPlanId &&
      cancelledSubscription.Frequency === "Yearly" &&
      Number(cancelledSubscription.MaxCredits) === pendingPlanDefaults.maxCredits &&
      cancelledSubscription.PendingPlanId === null &&
      dateOnly(cancelledSubscription.NextBillingDate) === "2100-01-28" &&
      countCredits(cancelledFixture.subscriptionId) === 1,
    JSON.stringify({ status: cancelledResponse.status, subscription: cancelledSubscription }),
  );

  const legacyFixture = createFixture({
    withPending: false,
    order: {
      orderId: `order_test_legacy_${crypto.randomUUID()}`,
      pricedPlanId: null,
      pricedAmount: null,
      pricedCurrency: null,
      amount: currentPlanDefaults.price,
    },
  });
  const legacyResponse = await sendOrderPaid(legacyFixture.orderId, {
    paymentId: `pay_test_legacy_${crypto.randomUUID()}`,
    amount: currentPlanDefaults.price,
  });
  const legacySubscription = getSubscription(legacyFixture.subscriptionId);
  const legacyBilling = getBillingHistory(legacyFixture.billingHistoryId);
  check(
    "legacy: order without snapshot keeps the plan-price fallback",
    legacyResponse.status === 200 &&
      legacySubscription.PlanId === legacyFixture.currentPlanId &&
      dateOnly(legacySubscription.NextBillingDate) === "2099-02-28" &&
      countCredits(legacyFixture.subscriptionId) === 1 &&
      legacyBilling.PaymentStatus === "Captured" &&
      legacyBilling.PricedPlanId === null &&
      legacyBilling.PricedAmount === null &&
      legacyBilling.PricedCurrency === null,
    JSON.stringify({ status: legacyResponse.status, subscription: legacySubscription, billing: legacyBilling }),
  );
} finally {
  try {
    cleanupFixtures();
  } catch (error) {
    console.error(`Cleanup failed: ${error.message}`);
    process.exitCode = 1;
  }
}

const failed = results.filter((result) => !result.pass);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
if (failed.length > 0) {
  console.log(`FAILED: ${failed.map((result) => result.name).join("; ")}`);
  process.exitCode = 1;
}
