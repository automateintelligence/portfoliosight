#!/usr/bin/env bash
# Copy the keys the KS-001 container needs from the laptop env file to the host (spec 9.1).
#
#   ks001_secrets.sh [--host ALIAS]
#   ks001_secrets.sh --check-host [--host ALIAS]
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
# On the host only the values of the four keys change, each in its own line; a missing key is added
# at the end. Each line there must be blank, a comment, or one whole NAME=value without anything a
# shell expands: at any other line the script refuses, names the line's number and changes nothing.
# The new file takes the old one's place in one step, after a check that every other line is as before.
#
# --check-host only reads: it says whether the host's file would be accepted, or the number of the
# refused line, and writes nothing on either side.
#
# The host is --host, else PS_KS001_SSH_HOST from the environment, else from the env file.
set -euo pipefail

ENV_FILE="${PS_ENV_FILE:-${HOME}/.secrets/portfoliosight.env}"
HOST_KEYS=(CLOUDFLARE_ACCOUNT_ID CLOUDFLARE_R2_ACCESS_KEY_ID
  CLOUDFLARE_R2_SECRET_ACCESS_KEY PS_GATE_SECRET)
LAPTOP_ONLY_KEYS=(PS_SHARE_TEST_RECIPIENT MAILCHANNELS_API_KEY MAILCHANNELS_DKIM_PRIVATE_KEY)

usage() {
  echo "usage: ks001_secrets.sh [--check-host] [--host ALIAS] | --ensure-gate-secret" >&2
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
check_only=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --host)
      [ "$#" -ge 2 ] || usage
      host="$2"
      shift 2
      ;;
    --check-host)
      check_only=1
      shift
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

# Runs on the host, first for both modes, and only reads.
IFS= read -r -d '' check << 'REMOTE' || true
dir=~/.secrets
file="$dir/portfoliosight.env"
keys="CLOUDFLARE_ACCOUNT_ID|CLOUDFLARE_R2_ACCESS_KEY_ID|CLOUDFLARE_R2_SECRET_ACCESS_KEY|PS_GATE_SECRET"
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
  LC_ALL=C grep -aqvE "$whole" "$file" 2> /dev/null
  case "$?" in
    1) ;;
    0)
      echo "line $(LC_ALL=C grep -anvE "$whole" "$file" | head -n 1 | cut -d: -f1) of the settings file on the host is not one plain setting; nothing copied" >&2
      exit 4
      ;;
    *)
      echo "the settings file on the host could not be read; nothing copied" >&2
      exit 4
      ;;
  esac
fi
REMOTE

need_host() {
  [ -n "${host}" ] || host="$(read_setting PS_KS001_SSH_HOST)"
  if [ -z "${host}" ]; then
    echo "PS_KS001_SSH_HOST (or --host) must be set; nothing copied" >&2
    exit 3
  fi
}

if [ "${check_only}" = 1 ]; then
  need_host
  ssh "${host}" "${check}"'
if [ -e "$file" ]; then
  echo "the settings file on the host would be accepted; nothing was changed"
else
  echo "there is no settings file on the host; nothing was changed"
fi' < /dev/null
  exit 0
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

# One plain value on one line: every reader of the host's file then sees what the laptop's file says.
plain='[A-Za-z0-9_./+=:@%,-]+'
for key in "${HOST_KEYS[@]}"; do
  if ! LC_ALL=C grep -E "^(export )?${key}=" "${ENV_FILE}" | tail -n 1 |
    LC_ALL=C grep -qE "^[^=]*=(${plain}|\"${plain}\"|'${plain}')"$'\r?$'; then
    echo "${key} in the laptop env file is not one plain value; nothing copied" >&2
    exit 3
  fi
done

need_host

# Runs on the host after the check. Any doubt ends before the mv.
IFS= read -r -d '' remote << 'REMOTE' || true
umask 077
mkdir -p "$dir" || exit 1
new=
sent=
edit=
trap 'rm -f "$new" "$sent" "$edit"' EXIT
trap 'exit 1' HUP INT TERM
new=$(mktemp "$dir/.portfoliosight.env.XXXXXX") || exit 1
sent=$(mktemp "$dir/.portfoliosight.env.XXXXXX") || exit 1
edit=$(mktemp "$dir/.portfoliosight.env.XXXXXX") || exit 1
cat > "$sent" || exit 1
lines=$(wc -l < "$sent") || exit 1
good=$(LC_ALL=C grep -cE "^($keys)=[A-Za-z0-9_./+=:@%,-]+\$" "$sent") || good=0
names=$(cut -d= -f1 "$sent" | tr '\n' '|') || exit 1
[ "$lines" -eq 4 ] && [ "$good" -eq 4 ] && [ "$names" = "$keys|" ] || {
  echo "the settings did not all arrive on the host; nothing copied" >&2
  exit 5
}
ours="[[:blank:]]*(export[[:blank:]]+)?"
old=/dev/null
if [ -e "$file" ] || [ -L "$file" ]; then
  # Two sed commands for each key, in a file: a value never stands on a command line. The line loses
  # its indent, because the small parsers in scripts/ read only "KEY=" and "export KEY=".
  sed -E -e h \
    -e 's/^([^=]*)=(.*)$/s|^[[:blank:]]*export[[:blank:]]+\1=.*|export \1=\2|/' -e p -e g \
    -e 's/^([^=]*)=(.*)$/s|^[[:blank:]]*\1=.*|\1=\2|/' "$sent" > "$edit" || exit 1
  LC_ALL=C sed -E -f "$edit" "$file" > "$new" || exit 1
  end=$(tail -c 1 "$new") || exit 1
  [ -z "$end" ] || echo >> "$new" || exit 1
  old=$file
fi
while IFS= read -r line; do
  LC_ALL=C grep -aqE "^(export )?${line%%=*}=" "$new"
  case "$?" in
    0) ;;
    1) printf '%s\n' "$line" >> "$new" || exit 1 ;;
    *) exit 1 ;;
  esac
done < "$sent"
# The finished file: every other line as before, and the four settings exactly as sent.
before=$(LC_ALL=C grep -avE "^$ours($keys)=" "$old" | cksum)
after=$(LC_ALL=C grep -avE "^$ours($keys)=" "$new" | cksum)
want=$(LC_ALL=C sort "$sent" | cksum)
got=$(LC_ALL=C grep -aE "^$ours($keys)=" "$new" | sed "s/^export //" | LC_ALL=C sort -u | cksum)
[ -n "$before" ] && [ "$before" = "$after" ] && [ -n "$want" ] && [ "$want" = "$got" ] || {
  echo "the new file would not be right; nothing copied" >&2
  exit 1
}
mv -f "$new" "$file"
REMOTE

# The values travel on stdin only; the remote command line holds no value.
for key in "${HOST_KEYS[@]}"; do
  printf '%s=%s\n' "${key}" "$(read_setting "${key}")"
done | ssh "${host}" "${check}${remote}"

echo "copied to the host: ${HOST_KEYS[*]}"
