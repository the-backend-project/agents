#!/usr/bin/env bash
# Gives a repository of the-backend-project the organization's standard pull request settings, rulesets and labels, or
# with --check, only compares the repository with the standard and fails where it differs.
#
#   bin/set-up-repository.sh [--check [--rulesets-only]] <repo>
#
# The standard is in repositories/ (see "Repository settings and rulesets" in the README):
#
# - settings.json: the pull request settings, set on repos/{owner}/{repo}.
# - rulesets/*.json: the rulesets, one per file, created in the repository or, where it has one of the same name,
#   updated. The required checks of main-require-status-checks-to-pass are left empty there.
# - required-checks.json: the checks each repository requires, put into main-require-status-checks-to-pass. A
#   repository that isn't listed there isn't set up.
# - labels.json: the labels every repository has, such as breaking, which the skill /fix puts on a pull request and the
#   workflow release.yml reads. Labels of the repository that aren't in the standard are left as they are.
#
# Setting up needs admin rights on the repository. Checking the rulesets and labels needs only read access, but GitHub
# shows the pull request settings only to a token that can push to the repository, so --rulesets-only leaves them out,
# as the workflow Check the repositories does. The bypass list of a ruleset is only shown to admins, so neither sets nor
# compares it: an existing ruleset keeps its own.
#
# With --check, the differences are printed as a Markdown list, for the issue that the workflow Check the repositories
# opens. The script exits with 1 when the repository differs, and with 2 when it fails, e.g. as GitHub can't be read.
set -euo pipefail
trap 'exit 2' ERR

OWNER=the-backend-project
# The fields of a ruleset that GitHub adds and that aren't part of the standard
VOLATILE='del(.id, .node_id, .source, .source_type, ._links, .created_at, .updated_at, .current_user_can_bypass, .bypass_actors)'

usage() {
  echo "usage: $0 [--check [--rulesets-only]] <repo>" >&2
  exit 2
}

check=false
rulesets_only=false
if [ "${1:-}" = --check ]; then
  check=true
  shift
  if [ "${1:-}" = --rulesets-only ]; then
    rulesets_only=true
    shift
  fi
fi
[ $# -eq 1 ] || usage
repo=$1
standard=$(cd "$(dirname "$0")/../repositories" && pwd)

if ! jq -e --arg repo "$repo" 'has($repo)' "$standard/required-checks.json" > /dev/null; then
  if $check; then
    echo "- \`$repo\` isn't in [repositories/required-checks.json](https://github.com/$OWNER/agents/blob/main/repositories/required-checks.json), so it hasn't been set up. Add it with the checks it requires, and set it up with \`bin/set-up-repository.sh $repo\`."
    exit 1
  fi
  echo "Add $repo to $standard/required-checks.json with the checks it requires, e.g. \"$repo\": [\"build\"]" >&2
  exit 2
fi

# Prints the standard ruleset in the file given, with the repository's required checks put in, in the form GitHub
# returns it, so that it can be compared with what GitHub returns.
expected_ruleset() {
  jq -S --argjson checks "$(jq --arg repo "$repo" '.[$repo]' "$standard/required-checks.json")" '
    .rules |= map(
      if .type == "required_status_checks"
      then .parameters.required_status_checks = ($checks | map({context: .}))
      else . end)
  ' "$1"
}

# Prints a ruleset as GitHub returns it, without the fields that aren't part of the standard and with the order of its
# rules and checks, which doesn't matter, made the same as in the standard.
normalized() {
  jq -S "$VOLATILE"' | .rules |= (sort_by(.type) | map(
    if .type == "required_status_checks"
    then .parameters.required_status_checks |= (map(del(.integration_id)) | sort_by(.context))
    else . end))'
}

# The rulesets the repository has, by name
existing=$(gh api "repos/$OWNER/$repo/rulesets" --paginate --jq '.[] | [.name, .id] | @tsv')
ruleset_id() {
  awk -F '\t' -v name="$1" '$1 == name { print $2 }' <<< "$existing"
}

if $check; then
  differs=false
  if ! $rulesets_only; then
    repository=$(gh api "repos/$OWNER/$repo")
    while IFS=$'\t' read -r field want; do
      have=$(jq -r --arg field "$field" '.[$field] | tostring' <<< "$repository")
      if [ "$have" = null ]; then
        echo "Can't read $field of $OWNER/$repo: GitHub shows it only to a token that can push to the repository." >&2
        echo "Check only the rulesets with --rulesets-only." >&2
        exit 2
      fi
      if [ "$have" != "$want" ]; then
        echo "- \`$repo\`: \`$field\` is \`$have\`, the standard is \`$want\`."
        differs=true
      fi
    done < <(jq -r 'to_entries[] | [.key, (.value | tostring)] | @tsv' "$standard/settings.json")
  fi

  names=()
  for file in "$standard"/rulesets/*.json; do
    name=$(jq -r .name "$file")
    names+=("$name")
    id=$(ruleset_id "$name")
    if [ -z "$id" ]; then
      echo "- \`$repo\` has no ruleset \`$name\`."
      differs=true
      continue
    fi
    want=$(expected_ruleset "$file" | normalized)
    have=$(gh api "repos/$OWNER/$repo/rulesets/$id" | normalized)
    if ! difference=$(diff -u --label standard --label "$repo" <(echo "$want") <(echo "$have")); then
      echo "- \`$repo\`: the ruleset \`$name\` differs from the standard:"
      echo
      echo '  ```diff'
      echo "  ${difference//$'\n'/$'\n'  }"
      echo '  ```'
      differs=true
    fi
  done
  while IFS=$'\t' read -r name _; do
    if [ -n "$name" ] && ! printf '%s\n' "${names[@]}" | grep -qxF "$name"; then
      echo "- \`$repo\` has a ruleset \`$name\` that isn't in the standard."
      differs=true
    fi
  done <<< "$existing"

  labels=$(gh label list --repo "$OWNER/$repo" --limit 1000 --json name,color,description)
  while IFS=$'\t' read -r name want; do
    have=$(jq -c --arg name "$name" '.[] | select(.name == $name) | {color: (.color | ascii_downcase), description}' \
      <<< "$labels")
    if [ -z "$have" ]; then
      echo "- \`$repo\` has no label \`$name\`."
      differs=true
    elif [ "$have" != "$want" ]; then
      echo "- \`$repo\`: the label \`$name\` is \`$have\`, the standard is \`$want\`."
      differs=true
    fi
  done < <(jq -r '.[] | [.name, ({color: (.color | ascii_downcase), description} | tojson)] | @tsv' \
    "$standard/labels.json")
  if $differs; then exit 1; fi
  exit 0
fi

# GitHub answers a change it doesn't allow with Not Found, which doesn't say why
permission=$(gh repo view "$OWNER/$repo" --json viewerPermission --jq .viewerPermission)
if [ "$permission" != ADMIN ]; then
  echo "Setting up $OWNER/$repo needs admin rights on it, and $(gh api user --jq .login) has $permission." >&2
  exit 2
fi
gh api -X PATCH "repos/$OWNER/$repo" --input "$standard/settings.json" > /dev/null
echo "Set the pull request settings of $OWNER/$repo"
for file in "$standard"/rulesets/*.json; do
  name=$(jq -r .name "$file")
  id=$(ruleset_id "$name")
  if [ -z "$id" ]; then
    expected_ruleset "$file" | gh api -X POST "repos/$OWNER/$repo/rulesets" --input - > /dev/null
    echo "Created the ruleset $name"
  else
    expected_ruleset "$file" | gh api -X PUT "repos/$OWNER/$repo/rulesets/$id" --input - > /dev/null
    echo "Updated the ruleset $name"
  fi
done
while IFS=$'\t' read -r name color description; do
  gh label create "$name" --repo "$OWNER/$repo" --color "$color" --description "$description" --force > /dev/null
  echo "Set the label $name"
done < <(jq -r '.[] | [.name, .color, .description] | @tsv' "$standard/labels.json")
"$0" --check "$repo"
