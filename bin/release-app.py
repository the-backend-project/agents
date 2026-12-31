#!/usr/bin/env python3
"""Releases an app of the-backend-project once a pull request is merged, if its title calls for it, as the reusable
workflow release-app.yml does, so that the release's images are built and deployed.

    bin/release-app.py [--dry-run] <repo> <sha>
    bin/release-app.py --check-title <title>

<repo> is the repository's name, such as kibitzer, and <sha> a commit of its main branch whose build passed. The
pull requests are squash-merged with their titles as the commits' titles, which are Conventional Commits
(https://www.conventionalcommits.org/en/v1.0.0/), such as "feat: Pick games from chess.com" or "fix(deps)!: ...". The
script:

1. Stops, releasing nothing, if <sha> is no longer the head of main, as the run of the commit that is will release
   what this one would have, once its build passes. Two pull requests merged one after the other are so released
   once, in order, and an older commit is never released after a newer one.
2. Reads the titles of the commits since the last release, the highest version among the releases, compared as
   numbers, up to <sha>.
3. Stops, releasing nothing, if none of them calls for a release: only the types feat, fix, perf and revert do, and not
   build, chore, ci, docs, refactor, style or test. A title that isn't a Conventional Commit doesn't either, and is
   warned of.
4. Chooses the version by SemVer: the next major version if a title marks a breaking change, with ! after its type or
   scope, or a commit has a footer BREAKING CHANGE, and below 1.0.0 the next minor version instead; the next minor
   version for a feat; and the next patch version otherwise. With no release yet it is 0.1.0.
5. Creates the release on <sha>, with notes that GitHub generates from the last release. The release starts the
   repository's own workflows on releases, such as one that builds the images and deploys them.

With --dry-run it prints the release it would make and creates nothing. With --check-title it only checks that the
title is a Conventional Commit of one of the types, as the reusable workflow check-pr-title.yml does, and exits with 1
if it isn't.

It runs gh with the token in GH_TOKEN for what it reads, and in WRITE_TOKEN, where set, to create the release. The
workflow passes the job's token and a token of the organization's GitHub App, as a release created with the job's
token wouldn't start the repository's workflows. Run by hand, both are your own gh login.

The report is printed, and added to GITHUB_STEP_SUMMARY and GITHUB_OUTPUT (version, release-url) where those are set.
"""

import argparse
import json
import os
import re
import subprocess
import sys

ORG = 'the-backend-project'
# The types of Conventional Commits that release and deploy an app, and those that don't
RELEASING_TYPES = ('feat', 'fix', 'perf', 'revert')
OTHER_TYPES = ('build', 'chore', 'ci', 'docs', 'refactor', 'style', 'test')
TITLE_PATTERN = re.compile(r'^(?P<type>[A-Za-z]+)(\([^()\s][^()]*\))?(?P<breaking>!)?: \S')
BREAKING_FOOTER = re.compile(r'^BREAKING[ -]CHANGE: ', re.MULTILINE)
VERSION_PATTERN = re.compile(r'^(\d+)\.(\d+)\.(\d+)$')
MAJOR, MINOR, PATCH = 3, 2, 1


class Failure(Exception):
    """Stops the release, with a message for the user."""


def gh(*args, write=False):
    env = dict(os.environ)
    if write and os.environ.get('WRITE_TOKEN'):
        env['GH_TOKEN'] = os.environ['WRITE_TOKEN']
    result = subprocess.run(['gh', *args], capture_output=True, text=True, env=env)
    if result.returncode != 0:
        raise Failure(f'gh {" ".join(args)} failed: {result.stderr.strip()}')
    return result.stdout


def gh_json(*args):
    return json.loads(gh(*args))


def kind(message):
    """The type of the commit's title, lowercased, and whether the commit marks a breaking change, or None for a title
    that isn't a Conventional Commit of one of the types."""
    title = message.split('\n', 1)[0].strip()
    match = TITLE_PATTERN.match(title)
    if not match:
        return None
    commit_type = match.group('type').lower()
    if commit_type not in RELEASING_TYPES + OTHER_TYPES:
        return None
    return commit_type, bool(match.group('breaking')) or bool(BREAKING_FOOTER.search(message))


def bump(messages):
    """The part of the version the commits raise, MAJOR, MINOR, PATCH or None, and the titles that aren't Conventional
    Commits of one of the types."""
    raised, untyped = None, []
    for message in messages:
        k = kind(message)
        if k is None:
            untyped.append(message.split('\n', 1)[0].strip())
            continue
        commit_type, breaking = k
        if commit_type not in RELEASING_TYPES:
            continue
        part = MAJOR if breaking else MINOR if commit_type == 'feat' else PATCH
        raised = max(raised or 0, part)
    return raised, untyped


def next_version(last, part):
    """The version after the last, by SemVer, with a breaking change raising the minor version below 1.0.0."""
    if last is None:
        return '0.1.0'
    major, minor, patch = (int(n) for n in VERSION_PATTERN.match(last).groups())
    if part == MAJOR and major == 0:
        part = MINOR
    if part == MAJOR:
        return f'{major + 1}.0.0'
    if part == MINOR:
        return f'{major}.{minor + 1}.0'
    return f'{major}.{minor}.{patch + 1}'


def last_release(repo):
    """The tag of the release of the highest version, compared as numbers, or None if there is none."""
    tags = [r['tagName'] for r in gh_json('release', 'list', '--repo', f'{ORG}/{repo}', '--limit', '1000',
                                          '--json', 'tagName')]
    versions = [t for t in tags if VERSION_PATTERN.match(t)]
    return max(versions, key=lambda t: tuple(int(n) for n in t.split('.')), default=None)


def messages_since(repo, last, sha):
    """The messages of the commits after the release up to the commit, or of the last 100 up to it with no release."""
    if last is None:
        commits = gh_json('api', f'repos/{ORG}/{repo}/commits?sha={sha}&per_page=100')
        return [c['commit']['message'] for c in commits]
    comparison = gh_json('api', f'repos/{ORG}/{repo}/compare/{last}...{sha}')
    if comparison['status'] not in ('ahead', 'identical'):
        raise Failure(f'{sha} is not after the release {last} ({comparison["status"]}).')
    return [c['commit']['message'] for c in comparison['commits']]


def release(repo, sha, dry_run):
    """Releases the commit if the commits since the last release call for it, and returns the report and the
    version and URL of the release, which are empty if there is none."""
    head = gh_json('api', f'repos/{ORG}/{repo}/commits/main')['sha']
    if head != sha:
        return [f'Nothing released: main has moved on from {sha[:7]} to {head[:7]}, whose run releases both.'], '', ''
    last = last_release(repo)
    messages = messages_since(repo, last, sha)
    report = []
    part, untyped = bump(messages)
    if untyped:
        report.append('These titles are not Conventional Commits, and so release nothing:')
        report += [f'- {title}' for title in untyped]
    since = f'since {last}' if last else 'with no release yet'
    if not messages:
        return report + [f'Nothing released: no commit {since}.'], '', ''
    if part is None:
        return report + [f'Nothing released: none of the {len(messages)} commits {since} is a '
                         f'{", ".join(RELEASING_TYPES)}.'], '', ''
    version = next_version(last, part)
    reason = {MAJOR: 'a breaking change', MINOR: 'a feat', PATCH: 'a fix, perf or revert'}[part]
    if dry_run:
        return report + [f'Would release {version} on {sha[:7]}, for {reason} among the {len(messages)} commits '
                         f'{since}.'], version, ''
    url = gh('release', 'create', version, '--repo', f'{ORG}/{repo}', '--target', sha, '--title', version,
             '--generate-notes', write=True).strip()
    return report + [f'Released [{version}]({url}) on {sha[:7]}, for {reason} among the {len(messages)} commits '
                     f'{since}.'], version, url


def check_title(title):
    if kind(title) is not None:
        print(f'"{title}" is a Conventional Commit.')
        return 0
    print(f'"{title}" is not a Conventional Commit of one of the types '
          f'{", ".join(RELEASING_TYPES + OTHER_TYPES)}, such as "feat: Add a page" or "fix(api)!: Change a response". '
          f'Only {", ".join(RELEASING_TYPES)} release and deploy an app; a title without a type releases nothing. See '
          f'https://github.com/{ORG}/agents#deploying-each-merged-pull-request', file=sys.stderr)
    return 1


def append(variable, text):
    path = os.environ.get(variable)
    if path:
        with open(path, 'a', encoding='utf-8') as f:
            f.write(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n', 1)[0])
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--check-title', metavar='TITLE')
    parser.add_argument('repo', nargs='?')
    parser.add_argument('sha', nargs='?')
    args = parser.parse_args()
    if args.check_title is not None:
        return check_title(args.check_title)
    if not args.repo or not args.sha:
        parser.error('the repository and the commit are required')
    try:
        report, version, url = release(args.repo, args.sha, args.dry_run)
    except Failure as e:
        print(e, file=sys.stderr)
        append('GITHUB_STEP_SUMMARY', f'{e}\n')
        return 1
    print('\n'.join(report))
    append('GITHUB_STEP_SUMMARY', '\n'.join(report) + '\n')
    append('GITHUB_OUTPUT', f'version={version}\nrelease-url={url}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
