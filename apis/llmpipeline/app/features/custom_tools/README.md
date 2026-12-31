# Custom Tools

## Built-in action names

Each custom action's model-facing name is `<tool name>_<operationId>`. Built-in actions
keep their names: a custom action whose name matches a built-in action ignoring case is
never loaded, and the built-in action always wins. Each chat turn loads its custom
actions into its own registry scoped to the turn's tenant, user, space and environment.

## Public-address (SSRF) rule

Both the .NET adapter (`apis/WorcBackend-legacy/WorkspaceAPIs/Features/CloudConnectors/CustomTool/Helpers/CustomToolUrlHelpers.cs`)
and this feature's `url_guard.py` only allow `http`/`https` targets whose host resolves exclusively to
public addresses. The two blocklists are identical and must be changed together:

- IPv4: `0.0.0.0/8`, `10.0.0.0/8`, `100.64.0.0/10`, `127.0.0.0/8`, `169.254.0.0/16`, `172.16.0.0/12`,
  `192.0.0.0/24`, `192.0.2.0/24`, `192.88.99.0/24`, `192.168.0.0/16`, `198.18.0.0/15`, `198.51.100.0/24`,
  `203.0.113.0/24`, `224.0.0.0/4`, `240.0.0.0/4`.
- IPv6: `::/128`, `::1/128`, `::/96` (IPv4-compatible), `64:ff9b::/96` (NAT64), `100::/64`, `2001:db8::/32`,
  `2002::/16` (6to4), `fc00::/7`, `fe80::/10`, `fec0::/10`, `ff00::/8`.

IPv4-mapped IPv6 addresses and NAT64 well-known-prefix (`64:ff9b::/96`) addresses are unwrapped to their embedded
IPv4 before the check, and a host is rejected when any of its resolved addresses falls in a blocked range.

## Following redirects

Redirects are off unless the Tool's `FollowRedirects` setting is on, and the setting applies to the Playground test,
Flow runs (.NET `CustomToolTransportHelpers`) and Agent tool calls (`custom_tool_executor.py`) alike. Both loops follow the
same rules, which must be changed together:

- At most 5 redirects (301, 302, 303, 307, 308 with a `Location`); a longer chain fails.
- Every hop must be `http`/`https` and pass the public-address rule above; `https` to `http` is refused. A refused hop is
  never requested.
- A hop to a different origin (scheme, host or port) sends no headers at all, and the credential's query value is never added to a redirect address.
- 301, 302 and 303 turn POST, PUT, PATCH and DELETE into a body-less GET; 307 and 308 keep the method and body.
- The 30-second limit covers the whole chain, and only the final response is read under the 5 MB cap.
- Logs and error messages name a redirect target by host at most, never by its address: it can carry a one-time secret.

## Credential placement

`ApiKeyQuery` credentials put the secret in the request query string, where it can reach upstream access logs
and error strings. The .NET adapter and `vault_credential_client.py` both implement it because providers that only
accept query keys exist; this is a known, accepted limitation pending a product decision, not a defect.
Header-based types (`Bearer`, `Basic`, `ApiKeyHeader`) are preferred wherever the provider supports them.
