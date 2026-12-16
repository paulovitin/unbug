#!/usr/bin/env python3
"""Access stats for unbug-server, read from its log. Read-only.

    docker logs unbug-server 2>&1 | python3 -I stats.py
    docker logs --since 24h unbug-server 2>&1 | python3 -I stats.py
"""
import re
import sys
from collections import Counter

LINE = re.compile(r"^(\S+) (\S+) (GET|HEAD|[A-Z]+) (\S+) (\d{3}) ua=(.*)$")
SKILL = re.compile(r"^/(?:s/)?([a-z0-9][a-z0-9-]{0,63})(?:/|$)")

days, skills, codes, agents, misses, ips = Counter(), Counter(), Counter(), Counter(), Counter(), set()
total = 0
for raw in sys.stdin:
    m = LINE.match(raw.strip())
    if not m:
        continue
    ts, ip, method, path, code, ua = m.groups()
    if path in ("/healthz", "/robots.txt"):
        continue
    total += 1
    days[ts[:10]] += 1
    codes[code] += 1
    ips.add(ip)
    agents[ua.split("/")[0][:30] or "-"] += 1
    s = SKILL.match(path)
    if code == "200" and path == "/":
        skills["(index)"] += 1
    elif code == "200" and s:
        skills[s.group(1)] += 1
    elif code[0] in "45":
        misses["%s %s" % (code, path)] += 1


def show(title, counter, n=10):
    print("\n%s" % title)
    for key, count in counter.most_common(n):
        print("  %6d  %s" % (count, key))


print("requests: %d   distinct IPs: %d" % (total, len(ips)))
show("per day", Counter(dict(sorted(days.items())[-14:])), 14)
show("per skill (200 only)", skills)
show("status codes", codes)
show("clients (user-agent)", agents)
show("errors and probes (top paths)", misses)
