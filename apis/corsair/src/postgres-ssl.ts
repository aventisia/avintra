import type { ConnectionOptions } from "node:tls";

/** The pg `ssl` option for POSTGRESQL_SSL_MODE: unset keeps pg's default (no SSL). */
export function postgresSsl(): ConnectionOptions | undefined {
  const mode = process.env.POSTGRESQL_SSL_MODE?.trim().toLowerCase();
  switch (mode) {
    case undefined:
    case "":
      return undefined;
    case "require":
      return { rejectUnauthorized: false };
    case "verify-full":
      // IMPORTANT NOTE: pg passes no name to TLS when the host is an IP, and Node then checks the certificate against "localhost".
      return { host: process.env.POSTGRESQL_HOST };
    default:
      throw new Error(`POSTGRESQL_SSL_MODE must be require or verify-full, not "${mode}".`);
  }
}
