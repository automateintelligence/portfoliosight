#!/usr/bin/env bash
# Copy the keys the KS-001 container needs from the laptop env file to the host (spec 9.1).
#
#   ks001_secrets.sh [--host ALIAS]
#   ks001_secrets.sh --ensure-gate-secret
#
# Reads $PS_ENV_FILE, else ~/.secrets/portfoliosight.env. If the file has no PS_GATE_SECRET, one
# is generated (openssl rand -hex 24) and appended to it first. --ensure-gate-secret stops
# there: nothing leaves the laptop.
#
# Otherwise four keys (CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_R2_ACCESS_KEY_ID,
# CLOUDFLARE_R2_SECRET_ACCESS_KEY, PS_GATE_SECRET) go to the host as plain KEY=value lines on
# ssh's stdin, into ~/.secrets/portfoliosight.env with mode 600. The mail keys and the share
# test recipient must be present on the laptop but are never copied. Only key names are printed.
#
# Every other line of the host's file stays as it is. The four keys' old lines go, and the new ones
# stand at the end. For that to be safe, each line there must be blank, a comment, or one whole
# NAME=value without anything a shell expands; at any other line the script refuses, names the
# line's number and changes nothing. The new file takes the old one's place in one step, only after
# all of it has arrived.
#
# The host is --host, else PS_KS001_SSH_HOST from the environment, else from the env file.
set -euo pipefail

ENV_FILE="${PS_ENV_FILE:-${HOME}/.secrets/portfoliosight.env}"
HOST_KEYS=(CLOUDFLARE_ACCOUNT_ID CLOUDFLARE_R2_ACCESS_KEY_ID
  CLOUDFLARE_R2_SECRET_ACCESS_KEY PS_GATE_SECRET)
LAPTOP_ONLY_KEYS=(PS_SHARE_TEST_RECIPIENT MAILCHANNELS_API_KEY MAILCHANNELS_DKIM_PRIVATE_KEY)

usage() {
  echo "usage: ks001_secrets.sh [--host ALIAS] | --ensure-gate-secret" >&2
  exit 64
}

# The last KEY=value line for a name, without an "export " prefix or surrounding quotes.
read_setting() {
  local name="$1" line value=""
  while IFS= read -r line || [ -n "${line}" ]; do
    line="${line#export }"
    case "${line}" in
      "${name}="*) value="${line#"${name}="}" ;;
    esac
  done < "${ENV_FILE}"
  value="${value%$'\r'}"
  value="${value#\"}"; value="${value%\"}"
  value="${value#\'}"; value="${value%\'}"
  printf '%s' "${value}"
}

host="${PS_KS001_SSH_HOST:-}"
ensure_only=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --host)
      [ "$#" -ge 2 ] || usage
      host="$2"
      shift 2
      ;;
    --ensure-gate-secret)
      ensure_only=1
      shift
      ;;
    *) usage ;;
  esac
done

if [ ! -r "${ENV_FILE}" ]; then
  echo "the env file is missing or unreadable; nothing done" >&2
  exit 3
fi

if [ -z "$(read_setting PS_GATE_SECRET)" ]; then
  generated="$(openssl rand -hex 24)"
  if ! [[ "${generated}" =~ ^[0-9a-f]{48}$ ]]; then
    echo "could not generate PS_GATE_SECRET; nothing done" >&2
    exit 1
  fi
  # Start on a new line even when the file does not end with one.
  if [ -s "${ENV_FILE}" ] && [ -n "$(tail -c 1 "${ENV_FILE}")" ]; then
    printf '\n' >> "${ENV_FILE}"
  fi
  printf 'PS_GATE_SECRET=%s\n' "${generated}" >> "${ENV_FILE}"
  unset generated
  echo "PS_GATE_SECRET generated and added to the laptop env file"
else
  echo "PS_GATE_SECRET already present in the laptop env file"
fi
[ "${ensure_only}" = 0 ] || exit 0

missing=()
for key in "${HOST_KEYS[@]}" "${LAPTOP_ONLY_KEYS[@]}"; do
  [ -n "$(read_setting "${key}")" ] || missing+=("${key}")
done
if [ "${#missing[@]}" -gt 0 ]; then
  echo "missing in the laptop env file: ${missing[*]}; nothing copied" >&2
  exit 3
fi

# Plain characters only: every reader of the host's file then sees the same value.
PLAIN='^[A-Za-z0-9_./+=:@%,-]+$'
for key in "${HOST_KEYS[@]}"; do
  if ! LC_ALL=C grep -qE "${PLAIN}" <<< "$(read_setting "${key}")"; then
    echo "${key} in the laptop env file holds a character this script does not send; nothing copied" >&2
    exit 3
  fi
done

[ -n "${host}" ] || host="$(read_setting PS_KS001_SSH_HOST)"
if [ -z "${host}" ]; then
  echo "PS_KS001_SSH_HOST (or --host) must be set; nothing copied" >&2
  exit 3
fi

# Runs on the host. Any doubt (odd line, link, unreadable file, short input) ends before the mv.
IFS= read -r -d '' remote << 'REMOTE' || true
umask 077
dir=~/.secrets
file="$dir/portfoliosight.env"
keys="CLOUDFLARE_ACCOUNT_ID|CLOUDFLARE_R2_ACCESS_KEY_ID|CLOUDFLARE_R2_SECRET_ACCESS_KEY|PS_GATE_SECRET"
mkdir -p "$dir" || exit 1
new=
sent=
trap 'rm -f "$new" "$sent"' EXIT
trap 'exit 1' HUP INT TERM
new=$(mktemp "$dir/.portfoliosight.env.XXXXXX") || exit 1
sent=$(mktemp "$dir/.portfoliosight.env.XXXXXX") || exit 1
cat > "$sent" || exit 1
lines=$(wc -l < "$sent") || exit 1
good=$(LC_ALL=C grep -cE "^($keys)=[A-Za-z0-9_./+=:@%,-]+\$" "$sent") || good=0
[ "$lines" -eq 4 ] && [ "$good" -eq 4 ] || {
  echo "the settings did not all arrive on the host; nothing copied" >&2
  exit 5
}
if [ -e "$file" ] || [ -L "$file" ]; then
  [ -f "$file" ] && [ ! -L "$file" ] || {
    echo "the settings file on the host is not a plain file; nothing copied" >&2
    exit 4
  }
  cr=$(printf '\r')
  bare="[]A-Za-z0-9_./+=:@%,?*~^{}[-]*"
  double="\"[]A-Za-z0-9_./+=:@%,?*~^{}[ !#&'();<>|-]*\""
  single="'[]A-Za-z0-9_./+=:@%,?*~^{}[ !#&\"();<>|\$\`-]*'"
  whole="^[[:blank:]]*((export[[:blank:]]+)?[A-Za-z_][A-Za-z0-9_]*=($bare|$double|$single)[[:blank:]]*)?$cr?\$|^[[:blank:]]*#"
  # grep: 0 is a match, 1 is none, above 1 is an error. -a: a file with odd bytes is still text.
  LC_ALL=C grep -anvE "$whole" "$file" > "$new" 2> /dev/null
  case "$?" in
    1) ;;
    0)
      echo "line $(cut -d: -f1 "$new" | head -n 1) of the settings file on the host is not one plain setting; nothing copied" >&2
      exit 4
      ;;
    *)
      echo "the settings file on the host could not be read; nothing copied" >&2
      exit 4
      ;;
  esac
  LC_ALL=C grep -avE "^[[:blank:]]*(export[[:blank:]]+)?($keys)=" "$file" > "$new" 2> /dev/null
  [ "$?" -le 1 ] || exit 1
fi
cat "$sent" >> "$new" || exit 1
mv -f "$new" "$file"
REMOTE

# The values travel on stdin only; the remote command line holds no value.
for key in "${HOST_KEYS[@]}"; do
  printf '%s=%s\n' "${key}" "$(read_setting "${key}")"
done | ssh "${host}" "${remote}"

echo "copied to the host: ${HOST_KEYS[*]}"
