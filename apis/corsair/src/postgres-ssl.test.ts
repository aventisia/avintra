/** Checks what each POSTGRESQL_SSL_MODE value makes pg do. Usage: npm run test:postgres-ssl */
import assert from "node:assert/strict";
import { postgresSsl } from "./postgres-ssl.js";

function sslFor(mode: string | undefined) {
  if (mode === undefined) delete process.env.POSTGRESQL_SSL_MODE;
  else process.env.POSTGRESQL_SSL_MODE = mode;
  return postgresSsl();
}

process.env.POSTGRESQL_HOST = "203.0.113.10";

assert.equal(sslFor(undefined), undefined);
assert.equal(sslFor(""), undefined);
assert.deepEqual(sslFor(" Require "), { rejectUnauthorized: false });
assert.deepEqual(sslFor("verify-full"), { host: "203.0.113.10" });
assert.throws(() => sslFor("verify-ca"), /POSTGRESQL_SSL_MODE must be/);

console.log("postgres-ssl tests passed");
