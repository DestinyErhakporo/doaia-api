#!/usr/bin/env bash
# Looks up the package names on PyPI. Nothing here is ever published, so this only
# tells you whether another project already uses the same name.
for name in doaia doaia-mock; do
  if out=$(python3 -m pip index versions "$name" 2>/dev/null); then
    echo "$name: a package with this name already exists on PyPI."
    echo "$out" | head -n 2
  else
    echo "$name: not found on PyPI, or the lookup failed."
  fi
done
