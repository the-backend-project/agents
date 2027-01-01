#!/usr/bin/env bash
# Brings the shared files of this checkout into the other repositories of the-backend-project through pull requests:
# for each repository that uses them, it runs bin/sync-shared-files.sh on a clone, and, if that changes anything, pushes
# the branch sync-shared-files and opens a pull request from it, or updates the one that is open, with auto-merge on.
#
#   bin/open-sync-pull-requests.sh [<repository>...]
#
# Without arguments it does so for every repository of the organization that isn't archived and has
# .github/workflows/check-shared-files.yml, other than agents itself. The workflow Sync the shared files runs it on
# each push to main of agents that changes the shared files, with the token of the organization's GitHub App; run by
# hand, it uses your own gh login. git needs gh as its credential helper (gh auth setup-git) and a committer.
#
# The branch is never force-pushed: an existing branch gets main merged into it before the new copies are committed.
# The pull request lists the commits of agents that changed the shared files since the repository's copies on main.
set -euo pipefail

ORG=the-backend-project
BRANCH=sync-shared-files
# A Conventional Commit of a type that doesn't release an app (see bin/release-app.py), as the copies change nothing it runs
TITLE='chore: Sync the shared files from the-backend-project/agents'
# The paths of agents whose changes the copies follow: the same as the paths of the workflow Sync the shared files.
SHARED_PATHS=(
  .agents/skills
  AGENTS.md
  bin/sync-shared-files.sh
  bin/start-postgres.sh
  bin/start-mssql.sh
  test/database.sh
  test/postgres/init.sql
  test/mssql/init-server.sql
  test/mssql/init-database.sql
)

source_dir=$(cd "$(dirname "$0")/.." && pwd)
work_dir=$(mktemp -d)
trap 'git -C "$source_dir" worktree remove --force "$work_dir/agents" 2> /dev/null || true; rm -rf "$work_dir"' EXIT

if [ $# -gt 0 ]; then
  repos=("$@")
else
  repos=()
  for repo in $(gh repo list "$ORG" --no-archived --limit 1000 --json name --jq '.[].name' | sort); do
    if [ "$repo" != agents ] &&
      gh api "repos/$ORG/$repo/contents/.github/workflows/check-shared-files.yml" --silent 2> /dev/null; then
      repos+=("$repo")
    fi
  done
fi

# Prints, as a Markdown list, the commits of agents up to HEAD that changed the shared files since the newest commit
# whose copies are the ones in the checkout given as argument: the newest one whose sync-shared-files.sh --check
# passes there. Prints every such commit, up to a limit, if none does.
commits_since_copies() {
  local target=$1 old=$work_dir/agents commits=() commit
  [ -d "$old" ] || git -C "$source_dir" worktree add --quiet --detach "$old" HEAD
  mapfile -t commits < <(git -C "$source_dir" log --format=%H -n 30 HEAD -- "${SHARED_PATHS[@]}")
  for commit in "${commits[@]}"; do
    git -C "$old" checkout --quiet --detach "$commit"
    if "$old/bin/sync-shared-files.sh" --check "$target" > /dev/null 2>&1; then
      break
    fi
    # An issue or pull request named as #N in a subject is one of agents, which in another repository needs its name
    git -C "$source_dir" log -1 --format="- $ORG/agents@%h %s" "$commit" | sed -E "s|([^/a-z])#([0-9]+)|\1$ORG/agents#\2|g"
  done
}

# Prints the description of the pull request for the checkout given as argument.
description() {
  local commits
  commits=$(commits_since_copies "$1")
  cat <<EOF
Copies the shared files, the skills in \`.agents/skills\`, the scripts and SQL that start the test databases and set
them up, and the shared conventions in \`AGENTS.md\`, from \`main\` of $ORG/agents
($ORG/agents@$(git -C "$source_dir" rev-parse --short HEAD)), with its \`bin/sync-shared-files.sh\`. The workflow
[Sync the shared files](https://github.com/$ORG/agents/blob/main/.github/workflows/sync-shared-files.yml) opens and
updates this pull request when the shared files change there. Change them there, not here.

The commits of agents that changed the shared files since the copies on \`main\`:

${commits:-(none found among the last 30)}

Until this is merged, the check \`shared-files / check\` fails on the other pull requests of this repository: approve
this one, which then merges itself, and update their branches.
EOF
}

# Opens or updates the pull request of a repository. Fails where that fails, after saying why where it knows. Run it
# in a process of its own, as below, so that errexit applies in it.
sync() {
  local repo=$1 dir=$work_dir/$1 number
  echo "::group::$repo"
  gh repo clone "$ORG/$repo" "$dir" -- --quiet
  # The copies on main, before the sync, for the description
  git -C "$dir" worktree add --quiet --detach "$work_dir/$repo-main" origin/main
  if git -C "$dir" ls-remote --exit-code --heads origin "$BRANCH" > /dev/null; then
    git -C "$dir" fetch --quiet origin "$BRANCH"
    git -C "$dir" switch --quiet -c "$BRANCH" FETCH_HEAD
    if ! git -C "$dir" merge --quiet --no-edit origin/main; then
      echo "::error::$repo: merging main into $BRANCH failed: resolve the conflicts on the branch, or delete it"
      echo "::endgroup::"
      return 1
    fi
  else
    git -C "$dir" switch --quiet -c "$BRANCH" origin/main
  fi
  if ! "$source_dir/bin/sync-shared-files.sh" "$dir"; then
    echo "::error::$repo: bin/sync-shared-files.sh failed"
    echo "::endgroup::"
    return 1
  fi
  git -C "$dir" add --all
  if ! git -C "$dir" diff --cached --quiet; then
    git -C "$dir" commit --quiet -m "$TITLE" -m "Copied from $ORG/agents@$(git -C "$source_dir" rev-parse HEAD)."
  fi
  number=$(gh pr list --repo "$ORG/$repo" --head "$BRANCH" --state open --json number --jq '.[0].number // empty')
  if git -C "$dir" diff --quiet origin/main HEAD; then
    echo "$repo has the shared files of agents"
    if [ -n "$number" ]; then
      # shellcheck disable=SC2016 # Markdown
      gh pr close "$number" --repo "$ORG/$repo" --comment 'The copies on `main` are the same as in agents now.'
    fi
    echo "::endgroup::"
    return 0
  fi
  git -C "$dir" push --quiet origin "$BRANCH"
  description "$work_dir/$repo-main" > "$work_dir/$repo.md"
  if [ -z "$number" ]; then
    gh pr create --repo "$ORG/$repo" --base main --head "$BRANCH" --title "$TITLE" --body-file "$work_dir/$repo.md"
  else
    gh pr edit "$number" --repo "$ORG/$repo" --body-file "$work_dir/$repo.md"
  fi
  # Without a body of its own, GitHub's squash commit gets a Co-authored-by trailer naming the app itself
  if ! gh pr merge "$BRANCH" --repo "$ORG/$repo" --auto --squash \
    --body "Copied from $ORG/agents@$(git -C "$source_dir" rev-parse --short HEAD)."; then
    echo "::warning::$repo: auto-merge could not be turned on for the pull request from $BRANCH"
  fi
  echo "::endgroup::"
}

failed=()
for repo in "${repos[@]}"; do
  sync "$repo" &
  wait $! || failed+=("$repo")
done
if [ ${#failed[@]} -gt 0 ]; then
  echo "Failed for: ${failed[*]}" >&2
  exit 1
fi
