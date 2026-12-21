#!/usr/bin/env bash
# IMPORTANT NOTE: run as root after Docker starts (avintra-sandbox-firewall.service); safe to repeat. Needed with the sandbox-egress profile or the proxy on the dedicated Docker service.
# Sandboxes may talk only to the egress proxy, never to each other or to the host, whatever their code tries.
# IMPORTANT NOTE: the dedicated Docker service runs with iptables off so it never rewrites the platform daemon's rules; its bridge gets its forward and NAT rules here.
set -euo pipefail
BRIDGE=br-avsandbox
SUBNET=172.29.250.0/24
PROXY=172.29.250.2
DAEMON_BRIDGE=docker-avsandbox0
DAEMON_SUBNET=172.30.250.0/24

iptables -N AVINTRA-SANDBOX 2>/dev/null || true
iptables -F AVINTRA-SANDBOX
iptables -A AVINTRA-SANDBOX -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -A AVINTRA-SANDBOX -s "$SUBNET" -d "$PROXY" -p tcp --dport 3128 -j ACCEPT
iptables -A AVINTRA-SANDBOX -j DROP

iptables -C DOCKER-USER -i "$BRIDGE" -o "$BRIDGE" -j AVINTRA-SANDBOX 2>/dev/null \
  || iptables -I DOCKER-USER -i "$BRIDGE" -o "$BRIDGE" -j AVINTRA-SANDBOX
iptables -C DOCKER-USER -i "$BRIDGE" ! -o "$BRIDGE" -j DROP 2>/dev/null \
  || iptables -I DOCKER-USER -i "$BRIDGE" ! -o "$BRIDGE" -j DROP
iptables -C INPUT -i "$BRIDGE" -j DROP 2>/dev/null || iptables -I INPUT -i "$BRIDGE" -j DROP

iptables -N AVINTRA-SANDBOX-DAEMON 2>/dev/null || true
iptables -F AVINTRA-SANDBOX-DAEMON
iptables -A AVINTRA-SANDBOX-DAEMON -o "$DAEMON_BRIDGE" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -A AVINTRA-SANDBOX-DAEMON -o "$DAEMON_BRIDGE" -j DROP
iptables -A AVINTRA-SANDBOX-DAEMON -i "$DAEMON_BRIDGE" -j ACCEPT
for direction in -i -o; do
  iptables -C DOCKER-USER "$direction" "$DAEMON_BRIDGE" -j AVINTRA-SANDBOX-DAEMON 2>/dev/null \
    || iptables -I DOCKER-USER "$direction" "$DAEMON_BRIDGE" -j AVINTRA-SANDBOX-DAEMON
done
iptables -t nat -C POSTROUTING -s "$DAEMON_SUBNET" ! -o "$DAEMON_BRIDGE" -j MASQUERADE 2>/dev/null \
  || iptables -t nat -A POSTROUTING -s "$DAEMON_SUBNET" ! -o "$DAEMON_BRIDGE" -j MASQUERADE
