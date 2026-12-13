#!/usr/bin/env python3
"""Verify the materialized DNS publisher and exact bounded write-access plist."""
import plistlib
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
source = (root / "guest/dns/idroid-dns.c").read_text()
ent = plistlib.loads((root / "guest/dns/idroid-dns.entitlements").read_bytes())
prefix = "State:/Network/Service/dev.idroid.en0/"
assert '#define SERVICE_KEY "' + prefix + '"' in source
keys = set(re.findall(r'CFSTR\(SERVICE_KEY "([^"]+)"\)', source))
assert keys == {"IPv4", "IPv6", "DNS"}, keys
want = {"com.apple.SystemConfiguration.SCDynamicStore-write-access":
        {"keys": sorted(prefix + k for k in keys)}}
assert set(ent) == set(want)
rule = ent[next(iter(want))]
assert set(rule) == {"keys"}
assert sorted(rule["keys"]) == want[next(iter(want))]["keys"]
assert "store_set(store, both, gone, NULL)" in source
print("PASS: exact three service keys, no wildcard or global write access")
