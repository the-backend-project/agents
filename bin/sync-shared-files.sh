#!/usr/bin/env bash
# Copies the files that every repository of the-backend-project shares from this checkout into the checkout of another
# repository, or with --check, only checks that the other checkout's copies are the same and fails where they aren't.
#
#   bin/sync-shared-files.sh [--check] <checkout>
#
# The shared files are the skills in SKILLS, copied whole, the scripts and SQL in DATABASE_FILES, which start the test
# databases and set them up, and the part of AGENTS.md between the markers BEGIN and END, which replaces the same part
# of the other checkout's AGENTS.md. The rest of that AGENTS.md is the repository's own.
#
# Without --check, it also sets up what a repository needs to use the shared files, where it is missing, so that a new
# repository needs nothing else:
#
# - AGENTS.md, with a heading, or the shared part added at the end of an AGENTS.md that doesn't have it yet.
# - CLAUDE.md, with @AGENTS.md, through which Claude Code reads AGENTS.md.
# - The symbolic link .claude/skills to .agents/skills, through which Claude Code finds the skills.
# - The workflow .github/workflows/check-shared-files.yml, which runs the check on the repository's pull requests.
#
# With --check, it also fails where CLAUDE.md or .claude/skills is missing.
set -euo pipefail

SKILLS=(fix release)
# The same paths as in the workflow Sync the shared files and SHARED_PATHS in bin/open-sync-pull-requests.sh
DATABASE_FILES=(
  bin/start-postgres.sh
  bin/start-mssql.sh
  test/database.sh
  test/postgres/init.sql
  test/mssql/init-server.sql
  test/mssql/init-database.sql
)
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
if ! $check && [ ! -f "$target_agents" ]; then
  { echo '# Conventions for coding agents'; echo; cat "$shared"; } > "$target_agents"
  echo "Created $target_agents. Add what only this repository needs above the shared conventions."
elif ! $check && ! grep -qxF -e "$BEGIN" -e "$END" "$target_agents"; then
  { echo; cat "$shared"; } >> "$target_agents"
  echo "Added the shared conventions at the end of $target_agents. Remove any older copy of them above it."
fi
if [ ! -f "$target_agents" ] || ! shared_part "$target_agents" > /dev/null; then
  echo "$target_agents must have each of these lines once, in this order, around the shared conventions:" >&2
  printf '%s\n%s\n' "$BEGIN" "$END" >&2
  exit 1
fi

differs=false
target_claude="$target_dir/CLAUDE.md"
if [ ! -e "$target_claude" ] && ! $check; then
  echo '@AGENTS.md' > "$target_claude"
  echo "Created $target_claude"
fi
if ! grep -qxF '@AGENTS.md' "$target_claude" 2> /dev/null; then
  echo "$target_claude must have the line @AGENTS.md, for Claude Code to read AGENTS.md." >&2
  differs=true
fi
target_link="$target_dir/.claude/skills"
if [ ! -e "$target_link" ] && [ ! -L "$target_link" ] && ! $check; then
  mkdir -p "$(dirname "$target_link")"
  ln -s ../.agents/skills "$target_link"
  echo "Created the symbolic link $target_link"
fi
if [ "$(readlink "$target_link")" != ../.agents/skills ]; then
  echo "$target_link must be a symbolic link to ../.agents/skills, for Claude Code to find the skills." >&2
  differs=true
fi
target_workflow="$target_dir/.github/workflows/check-shared-files.yml"
if [ ! -e "$target_workflow" ] && ! $check; then
  mkdir -p "$(dirname "$target_workflow")"
  cat > "$target_workflow" <<'EOF'
# Checks that the copies of the files shared by the repositories of the organization, the skills, the scripts that start
# the test databases and the shared conventions in AGENTS.md, are the same as in the-backend-project/agents, where they
# are changed.
name: Check the shared files

on:
  pull_request:
    branches: [ "main" ]

permissions:
  contents: read

jobs:
  shared-files:
    uses: the-backend-project/agents/.github/workflows/check-shared-files.yml@main
EOF
  echo "Created $target_workflow"
fi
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
for file in "${DATABASE_FILES[@]}"; do
  source_file="$source_dir/$file"
  target_file="$target_dir/$file"
  if $check; then
    if ! diff "$source_file" "$target_file"; then
      echo "$file differs from the one in the-backend-project/agents." >&2
      differs=true
    elif [ -x "$source_file" ] && [ ! -x "$target_file" ]; then
      echo "$file must be executable, as in the-backend-project/agents." >&2
      differs=true
    fi
  elif [ "$source_file" != "$target_file" ]; then
    mkdir -p "$(dirname "$target_file")"
    rm -f "$target_file"
    cp -p "$source_file" "$target_file"
  fi
done

if $check; then
  if ! diff <(shared_part "$target_agents") "$shared"; then
    echo "The shared conventions in AGENTS.md differ from those in the-backend-project/agents." >&2
    differs=true
  fi
  if $differs; then
    echo "Change the shared files in the-backend-project/agents. Once the change is on main there, a pull request" >&2
    echo "from the branch sync-shared-files brings the copies into this repository, or copy them with its" >&2
    echo "bin/sync-shared-files.sh <checkout of this repository>." >&2
    exit 1
  fi
else
  if [ "$source_agents" != "$target_agents" ]; then
    updated=$(mktemp)
    with_shared_part "$target_agents" "$shared" > "$updated"
    cat "$updated" > "$target_agents"
    rm "$updated"
  fi
  if $differs; then
    exit 1
  fi
fi
