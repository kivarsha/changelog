#!/usr/bin/env python3
"""Check the complete GitHub PR file list against the base control-plane policy."""

import json
import sys

from diff_inventory import classify


def eligible(pages, expected_count):
    if type(expected_count) is not int or expected_count <= 0 or expected_count >= 3000:
        return False
    if not isinstance(pages, list) or not all(isinstance(page, list) for page in pages):
        return False
    files = [item for page in pages for item in page]
    if len(files) != expected_count:
        return False
    changes = []
    statuses = {"added": "A", "modified": "M", "removed": "D", "changed": "T"}
    for item in files:
        if not isinstance(item, dict):
            return False
        path, status = item.get("filename"), item.get("status")
        if not isinstance(path, str) or not path:
            return False
        if status == "renamed":
            previous = item.get("previous_filename")
            if not isinstance(previous, str) or not previous:
                return False
            changes.extend((("D", previous), ("A", path)))
        elif status in statuses:
            changes.append((statuses[status], path))
        else:
            return False
    return not classify(changes)["owner_tap"]


def main():
    if len(sys.argv) != 3:
        raise ValueError("Invalid input.")
    with open(sys.argv[1], encoding="utf-8") as handle:
        pages = json.load(handle)
    if not eligible(pages, int(sys.argv[2])):
        raise ValueError("The PR is incomplete or requires an owner tap.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError):
        print("Unable to enable auto-merge for this PR.", file=sys.stderr)
        sys.exit(1)
