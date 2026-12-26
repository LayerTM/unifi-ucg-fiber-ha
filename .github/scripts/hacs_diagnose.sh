#!/usr/bin/env bash
# Print what raw.githubusercontent.com answers this runner for the file the HACS
# validator reads, and for a control file in another repository. No token is sent.
set -u

for url in \
  "https://raw.githubusercontent.com/${HACS_REPOSITORY}/${HACS_REF#refs/tags/}/hacs.json" \
  "https://raw.githubusercontent.com/hacs/integration/main/hacs.json"; do
  echo "$url"
  curl -sS -o /dev/null --max-time 60 -w 'status=%{http_code} retry-after=%header{retry-after} x-cache=%header{x-cache} x-served-by=%header{x-served-by} x-github-request-id=%header{x-github-request-id}\n' "$url" || echo "curl exit $?"
done
