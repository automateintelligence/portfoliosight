#!/usr/bin/env bash
# Private-preview smoke test (web/e2e/preview.spec.ts): the deployed Worker has preview on and
# gives nothing to a request without the gate secret. Never opens a keyed link.
#
# Settings and secrets are read from $PS_ENV_FILE, else ~/.secrets/portfoliosight.env:
# PS_BASE_URL, PS_GATE_SECRET, CLOUDFLARE_API_BASE, CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN;
# and, while web/wrangler.jsonc has PS_LOGIN "access", the Access service token PS_ACCESS_CLIENT_ID
# and PS_ACCESS_CLIENT_SECRET, which the login cases send beside the gate header, and what the
# Access application is compared with (PS_ACCESS_DOMAINS, and during a token rotation
# PS_ACCESS_CLIENT_ID_NEXT). The addresses it is compared with are in testers.txt and full.txt, in
# $PS_ACCESS_LISTS_DIR, else ~/.secrets/portfoliosight-access; the test prints counts only.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
env_file="${PS_ENV_FILE:-${HOME}/.secrets/portfoliosight.env}"
if [ ! -r "${env_file}" ]; then
  echo "cannot read the settings file ${env_file}; preview smoke test not run" >&2
  exit 3
fi
set -a
# shellcheck disable=SC1090
. "${env_file}"
set +a

# With the tester login on in the committed config (spec 4.7) the Access service token is required too.
wrangler="${root}/web/wrangler.jsonc"
if [ ! -r "${wrangler}" ]; then
  echo "cannot read ${wrangler}; preview smoke test not run" >&2
  exit 3
fi
names=(PS_BASE_URL PS_GATE_SECRET)
# Fail closed: the token is not required only when the file names PS_LOGIN once, as plainly "off".
if [ "$(grep -o '"PS_LOGIN"' "${wrangler}" | wc -l)" -ne 1 ] ||
  ! grep -Eq '"PS_LOGIN"[[:space:]]*:[[:space:]]*"off"' "${wrangler}"; then
  names+=(PS_ACCESS_CLIENT_ID PS_ACCESS_CLIENT_SECRET)
fi

for name in "${names[@]}"; do
  if [ -z "${!name:-}" ]; then
    echo "${name} is missing from ${env_file}; preview smoke test not run" >&2
    exit 3
  fi
done

export PS_ACCESS_LISTS_DIR="${PS_ACCESS_LISTS_DIR:-${HOME}/.secrets/portfoliosight-access}"
export PS_SMOKE=1
unset PS_SMOKE_DRY_RUN
cd "${root}/web"
exec npx playwright test e2e/preview.spec.ts --project chromium-desktop --workers 1 "$@"
