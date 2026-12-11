#!/usr/bin/env bash
# Copies the files that every repository of the-backend-project shares from this checkout into the checkout of another
# repository, or with --check, only checks that the other checkout's copies are the same and fails where they aren't.
#
#   bin/sync-shared-files.sh [--check] <checkout>
#
# The shared files are the skills in SKILLS, copied whole, and the part of AGENTS.md between the markers BEGIN and END,
# which replaces the same part of the other checkout's AGENTS.md. The rest of that AGENTS.md is the repository's own.
set -euo pipefail

SKILLS=(fix)
BEGIN='<!-- BEGIN shared conventions: copied from the-backend-project/agents, change them there -->'
END='<!-- END shared conventions -->'

usage() {
  echo "usage: $0 [--check] <checkout>" >&2
  exit 2
}

check=false
if [ "${1:-}" = --check ]; then
  check=true
  shift
fi
[ $# -eq 1 ] || usage
source_dir=$(cd "$(dirname "$0")/.." && pwd)
target_dir=$(cd "$1" && pwd)

# Prints the lines of a file from the BEGIN marker to the END marker, both included. Fails unless each marker is in the
# file exactly once, in that order.
shared_part() {
  awk -v begin="$BEGIN" -v end="$END" '
    $0 == begin { b++; inside = 1 }
    inside { print }
    $0 == end { e++; if (!inside) bad = 1; inside = 0 }
    END { exit (b == 1 && e == 1 && !bad) ? 0 : 1 }
  ' "$1"
}

# Prints the file named by the first argument with its shared part replaced by the file named by the second.
with_shared_part() {
  awk -v begin="$BEGIN" -v end="$END" -v shared="$2" '
    $0 == begin { while ((getline line < shared) > 0) print line; skip = 1; next }
    $0 == end { skip = 0; next }
    !skip { print }
  ' "$1"
}

source_agents="$source_dir/AGENTS.md"
target_agents="$target_dir/AGENTS.md"
shared=$(mktemp)
trap 'rm -f "$shared"' EXIT
if ! shared_part "$source_agents" > "$shared"; then
  echo "$source_agents must have each of these lines once, in this order:" >&2
  printf '%s\n%s\n' "$BEGIN" "$END" >&2
  exit 1
fi
if [ ! -f "$target_agents" ] || ! shared_part "$target_agents" > /dev/null; then
  echo "$target_agents must have each of these lines once, in this order, around the shared conventions:" >&2
  printf '%s\n%s\n' "$BEGIN" "$END" >&2
  exit 1
fi

differs=false
for skill in "${SKILLS[@]}"; do
  source_skill="$source_dir/.agents/skills/$skill"
  target_skill="$target_dir/.agents/skills/$skill"
  if $check; then
    if ! diff -r "$source_skill" "$target_skill"; then
      echo "The skill $skill in .agents/skills/$skill differs from the one in the-backend-project/agents." >&2
      differs=true
    fi
  elif [ "$source_skill" != "$target_skill" ]; then
    rm -rf "$target_skill"
    mkdir -p "$(dirname "$target_skill")"
    cp -R "$source_skill" "$target_skill"
  fi
done

if $check; then
  if ! diff <(shared_part "$target_agents") "$shared"; then
    echo "The shared conventions in AGENTS.md differ from those in the-backend-project/agents." >&2
    differs=true
  fi
  if $differs; then
    echo "Change the shared files in the-backend-project/agents, and copy them into this repository with its" >&2
    echo "bin/sync-shared-files.sh <checkout of this repository>." >&2
    exit 1
  fi
elif [ "$source_agents" != "$target_agents" ]; then
  updated=$(mktemp)
  with_shared_part "$target_agents" "$shared" > "$updated"
  cat "$updated" > "$target_agents"
  rm "$updated"
fi
