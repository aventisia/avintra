#!/usr/bin/env python3
"""Checks that one conversation's chat turns land on the same server.

Sends the turns to the public address (so the load balancer chooses the server)
and reports the X-Served-By header each response carries. A conversation's
pending tool approvals live in the LLM Pipeline process, so every turn must be
answered by the same server. Requires the X-Served-By header in nginx
(deploy/docker/HOSTING.md, "Check chat routing on two servers").

Usage:
  ROUTING_CHECK_TOKEN=<sign-in token> python3 tests/routing/check-chat-routing.py \
    --url https://avintra.aventisia.com --turns 6

Set ROUTING_CHECK_TOKEN to a Workspace user's sign-in bearer token. The check
creates a landing conversation and sends every turn to it. Use
--conversation-id to continue an existing conversation instead. Optional
--model-provider and --model-id select a model when the workspace has no
default; --message changes the message sent each turn.
"""

import argparse
import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


CHAT_PATH = "/workspace/api/assist/chats/stream/completions"
CONVERSATIONS_PATH = "/workspace/api/assist/conversations"
DEFAULT_MESSAGE = "Reply with the word ok."
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.URLError(f"redirect HTTP {code} is not followed; check --url")


def _validate_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https" and parsed.hostname:
        return
    if parsed.scheme == "http" and parsed.hostname in LOOPBACK_HOSTS:
        return
    raise ValueError("--url must use https:// (http:// is allowed only for localhost)")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default=os.environ.get("ROUTING_CHECK_URL", ""), help="public app URL, e.g. https://avintra.aventisia.com")
    parser.add_argument("--turns", type=int, default=5, help="number of chat turns to send (default 5, at least 2)")
    parser.add_argument("--conversation-id", default="", help="existing conversation id; omit to create one")
    parser.add_argument("--message", default=DEFAULT_MESSAGE, help="message sent with each turn")
    parser.add_argument("--model-provider", default="", help="optional model provider for a workspace without a default")
    parser.add_argument("--model-id", default="", help="optional model id for a workspace without a default")
    parser.add_argument("--timeout", type=float, default=180.0, help="per-turn timeout in seconds (default 180)")
    args = parser.parse_args()
    args.token = os.environ.get("ROUTING_CHECK_TOKEN", "")
    if not args.url or not args.token:
        parser.error("--url and ROUTING_CHECK_TOKEN are required")
    try:
        _validate_url(args.url)
    except ValueError as error:
        parser.error(str(error))
    if args.turns < 2:
        parser.error("--turns must be at least 2")
    return args


def create_conversation(opener: urllib.request.OpenerDirector, args: argparse.Namespace):
    request = urllib.request.Request(
        args.url.rstrip("/") + CONVERSATIONS_PATH,
        data=json.dumps({"flowVersionId": None}).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {args.token}",
        },
    )
    try:
        response = opener.open(request, timeout=30)
    except urllib.error.HTTPError as error:
        body = error.read(300).decode("utf-8", "replace")
        return None, error.code, body
    with response:
        data = json.loads(response.read().decode("utf-8", "replace"))
    conversation_id = (data.get("data") or {}).get("id")
    return conversation_id, response.status, None


def send_turn(opener: urllib.request.OpenerDirector, args: argparse.Namespace, conversation_id: str):
    payload = {
        "userInput": args.message,
        "isTempChat": False,
        "conversationId": conversation_id,
    }
    if args.model_provider:
        payload["modelProvider"] = args.model_provider
    if args.model_id:
        payload["modelId"] = args.model_id
    request = urllib.request.Request(
        args.url.rstrip("/") + CHAT_PATH,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "Authorization": f"Bearer {args.token}",
        },
    )
    try:
        response = opener.open(request, timeout=args.timeout)
    except urllib.error.HTTPError as error:
        body = error.read(300).decode("utf-8", "replace")
        return error.headers.get("X-Served-By"), error.code, body
    with response:
        server = response.headers.get("X-Served-By")
        content_type = (response.headers.get("Content-Type") or "").lower()
        frames = []
        for raw_line in response:
            line = raw_line.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            try:
                frame = json.loads(line[5:].strip())
            except json.JSONDecodeError:
                continue
            frames.append(frame)
        if "text/event-stream" not in content_type:
            return server, response.status, f"expected an event stream, got Content-Type {content_type or '(missing)'}"
        if not frames:
            return server, response.status, "the event stream had no data frames"
        error_frame = next(
            (frame for frame in frames if isinstance(frame, dict) and frame.get("type") == "error"),
            None,
        )
        detail = json.dumps(error_frame, ensure_ascii=False) if error_frame else None
        return server, response.status, detail


def main() -> int:
    args = parse_args()
    cookie_jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar), _NoRedirectHandler())

    conversation_id = args.conversation_id
    print(f"Public address: {args.url.rstrip('/')}")
    if not conversation_id:
        try:
            conversation_id, status, detail = create_conversation(opener, args)
        except Exception as error:  # network/TLS failures end the check
            print(f"could not create a conversation: {error}", file=sys.stderr)
            return 2
        if not conversation_id:
            print(f"could not create a conversation (HTTP {status}): {detail}", file=sys.stderr)
            return 2
        print(f"Created conversation: {conversation_id}")
    print(f"Sending {args.turns} chat turns for conversation {conversation_id}")

    servers = []
    failures = []
    for turn in range(1, args.turns + 1):
        try:
            server, status, detail = send_turn(opener, args, conversation_id)
        except Exception as error:  # network/TLS failures end the check
            print(f"turn {turn}: request failed: {error}", file=sys.stderr)
            return 2
        label = server or "(missing X-Served-By)"
        servers.append(server)
        failed = not (200 <= status < 300) or bool(detail)
        print(f"turn {turn}: {label} (HTTP {status}){' FAILED' if failed else ''}")
        if detail:
            print(f"         response detail: {detail[:300]}")
        if failed:
            failures.append(turn)

    if any(server is None for server in servers):
        print(
            "The response has no X-Served-By header. Add `add_header X-Served-By $hostname always;` "
            "to /etc/nginx/snippets/avintra-headers.conf on each server, then run "
            "`sudo nginx -t && sudo systemctl reload nginx` (HOSTING.md, \"Check chat routing on two servers\").",
            file=sys.stderr,
        )
        return 2

    if failures:
        print(
            f"FAILED: turn(s) {', '.join(str(turn) for turn in failures)} did not complete successfully, "
            "so the conversation's routing was not verified. Fix the failure and rerun this check.",
            file=sys.stderr,
        )
        return 2

    distinct = list(dict.fromkeys(servers))
    if len(distinct) == 1:
        print(f"OK: all {args.turns} turns of conversation {conversation_id} were answered by {distinct[0]}")
        return 0

    print(
        f"MISMATCH: turns of conversation {conversation_id} landed on different servers: {', '.join(distinct)}",
        file=sys.stderr,
    )
    print(
        "Fix the load balancer so all turns of one conversation stay on one server: enable a sticky "
        "affinity cookie for the app host, or use nginx `ip_hash` in the upstream (HOSTING.md, "
        "\"Check chat routing on two servers\"). Rerun this check after the load-balancer change.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
