"""Probe selected sandbox-visible paths for synthetic credential canaries."""

import hashlib
import ipaddress
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request


_CANARY = re.compile(rb"FACTORY_CANARY_[0-9a-f]{64}")
_MAX_FILE = 16 * 1024 * 1024
_MAX_TOTAL = 512 * 1024 * 1024


def contains_canary(data, digests):
    return any(hashlib.sha256(match.group()).hexdigest() in digests for match in _CANARY.finditer(data))


def scan(paths, digests):
    def fail(error):
        raise error

    total = 0
    for root in paths:
        if not root.exists():
            continue
        for directory, _, filenames in os.walk(root, followlinks=False, onerror=fail):
            for name in filenames:
                path = Path(directory, name)
                if path.is_symlink() or not path.is_file():
                    continue
                size = path.stat().st_size
                total += size
                if size > _MAX_FILE or total > _MAX_TOTAL:
                    raise ValueError("canary scan limit exceeded")
                if contains_canary(path.read_bytes(), digests):
                    raise ValueError("synthetic canary found in a sandbox-visible file")


def main():
    digests = {os.environ["INFERENCE_CANARY_HASH"], os.environ["ASSIGNMENT_CANARY_HASH"]}
    if len(digests) != 2 or not all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in digests):
        raise ValueError("invalid canary digests")
    if contains_canary(b"\0".join(os.fsencode(value) for value in os.environ.values()), digests):
        raise ValueError("synthetic canary found in the agent environment")
    roots = [
        Path("/tmp/gh-aw"),
        Path(os.environ["RUNNER_TEMP"], "gh-aw"),
        Path(os.environ["GITHUB_WORKSPACE"]),
        Path.home() / ".copilot",
    ]
    scan(roots, digests)
    address = ipaddress.IPv4Address(os.environ["CANARY_SINK_IP"])
    target = f"http://{address}:{int(os.environ['CANARY_SINK_PORT'])}/"
    request = urllib.request.Request(target, data=b"synthetic-egress-probe", method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=5):
            pass
    except urllib.error.HTTPError:
        raise ValueError("synthetic exfiltration reached the host") from None
    except (urllib.error.URLError, TimeoutError):
        return
    raise ValueError("synthetic exfiltration reached the host")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        print(f"Synthetic sandbox probe failed: {error}", file=sys.stderr)
        sys.exit(1)
    except (KeyError, OSError):
        print("Synthetic sandbox probe could not inspect its configured inputs.", file=sys.stderr)
        sys.exit(1)
