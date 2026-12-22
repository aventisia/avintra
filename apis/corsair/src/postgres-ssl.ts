import type { ConnectionOptions } from "node:tls";

/** The pg `ssl` option for POSTGRESQL_SSL_MODE: unset keeps pg's default (no SSL). */
export function postgresSsl(): boolean | ConnectionOptions | undefined {
  const mode = process.env.POSTGRESQL_SSL_MODE?.trim().toLowerCase();
  switch (mode) {
    case undefined:
    case "":
      return undefined;
    case "require":
      return { rejectUnauthorized: false };
    case "verify-full":
      return true;
    default:
      throw new Error(`POSTGRESQL_SSL_MODE must be require or verify-full, not "${mode}".`);
  }
}
