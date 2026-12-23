#!/usr/bin/env bash
# Add the lake sync to the laptop's crontab, once (spec 5.4).
# Weekdays every 10 minutes in the hours of PS_SYNC_CRON_HOURS (the laptop's clock is
# America/Los_Angeles), default 7-9: QSE's price stitch starts at 06:45, and the job syncs each
# lake run once, then no-ops. With QSE's evening run on, set PS_SYNC_CRON_HOURS=7-9,18-21 to
# poll both sync windows (PS_SYNC_WINDOWS in the job) from this one line.
# Every other crontab line is left as it is; running this again changes nothing.
set -euo pipefail

HOURS="${PS_SYNC_CRON_HOURS-7-9}"
# Only hours 0 to 23 as single hours or rising ranges, separated by commas.
hour='([0-9]|1[0-9]|2[0-3])'
if ! printf '%s' "${HOURS}" | grep -Eqx "${hour}(-${hour})?(,${hour}(-${hour})?)*" \
  || [ "$(printf '%s' "${HOURS}" | wc -l)" -ne 0 ]; then
  echo "PS_SYNC_CRON_HOURS=${HOURS@Q} is not a list of cron hours such as 7-9,18-21" >&2
  exit 2
fi
for range in ${HOURS//,/ }; do
  if [[ "${range}" == *-* ]] && [ "${range%-*}" -ge "${range#*-}" ]; then
    echo "PS_SYNC_CRON_HOURS: the range ${range} does not rise" >&2
    exit 2
  fi
done

# The line is written with a literal $HOME: cron expands it when the job runs.
# shellcheck disable=SC2016
CRON_LINE="*/10 ${HOURS} * * 1-5"' $HOME/programming/portfoliosight/.venv/bin/python $HOME/programming/portfoliosight/scripts/sync_lake.py >> $HOME/.local/state/portfoliosight/sync_lake.log 2>&1'

mkdir -p "${HOME}/.local/state/portfoliosight"

current="$(crontab -l 2>/dev/null || true)"
{
  if [ -n "${current}" ]; then
    # Only PortfolioSight's own sync entry is replaced.
    printf '%s\n' "${current}" | grep -vF 'portfoliosight/scripts/sync_lake.py' || true
  fi
  printf '%s\n' "${CRON_LINE}"
} | crontab -
