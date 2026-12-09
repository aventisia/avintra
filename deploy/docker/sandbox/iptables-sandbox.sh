#!/usr/bin/env bash
# IMPORTANT NOTE: run as root after Docker starts (avintra-sandbox-firewall.service); safe to repeat. Needed only with the sandbox-egress profile.
# Sandboxes may talk only to the egress proxy, never to each other or to the host, whatever their code tries.
set -euo pipefail
BRIDGE=br-avsandbox
SUBNET=172.29.250.0/24
PROXY=172.29.250.2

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
