#!/usr/bin/env python3
"""Releases the library of a repository of the-backend-project, as the reusable workflow release.yml does.

    bin/release.py [--version V] [--dry-run] <repo>

<repo> is the repository's name, such as backend. The script releases the last commit of its main branch:

1. Stops, releasing nothing, if no pull request was merged into main since the last release, the highest version among
   the releases, compared as numbers. The pull requests of the sync of the shared files don't count.
2. Checks that the required checks of the pull request that made the commit passed, and that no run on the commit
   failed, waiting for those still going.
3. Chooses the version: below 1.0.0 the next minor version if a pull request since the last release has the label
   breaking, and the next patch version otherwise; from 1.0.0 the next major version or the next minor version; 0.1.0
   with no release yet. --version overrides it.
4. Creates the release on the commit, with notes that GitHub generates from the last release, which
   .github/release.yml of the repository groups by label.
5. Waits for the run of the repository's maven-deploy.yml that the release starts, which publishes the package.
6. Opens an issue in each other repository of the organization whose poms use what the release publishes, or comments
   on the one it opened before if that is still open, and adds new issues to the board as Todo. For a release with
   breaking pull requests it quotes their sections "How to adapt".

With --dry-run it does the checks and prints the release and the issues it would make, but creates nothing and doesn't
wait for runs.

It runs gh with the token in GH_TOKEN for what it reads of the repository, and in WRITE_TOKEN, where set, for the rest:
creating the release, generating the notes of a dry run, which takes write access too, and reading and writing the other
repositories and the board. The workflow passes the job's token and a token of the organization's GitHub App, as a
release created with the job's token wouldn't start maven-deploy.yml. Run by hand, both are your own gh login.
GITHUB_WORKFLOW, which Actions sets, names the workflow whose runs on the commit are not waited for, since this is one
of them.

The report is printed, and added to GITHUB_STEP_SUMMARY and GITHUB_OUTPUT (version, release-url) where those are set.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ElementTree

ORG = 'the-backend-project'
BREAKING = 'breaking'
# The branch the workflow Sync the shared files opens its pull requests from
SYNC_BRANCH = 'sync-shared-files'
# Marks the issues this script opens in a repository that uses the library, so that a later release finds them
MARKER = '<!-- release-issue: {repo} -->'
# The board, its Status field and the field's option Todo, as in the skill /fix
PROJECT_ID = 'PVT_kwDOCtCyDc4An_-_'
STATUS_FIELD_ID = 'PVTSSF_lADOCtCyDc4An_-_zgfpLXU'
TODO_OPTION_ID = 'f75ad846'
# The longest wait for the runs on the commit and for the deploy, in seconds
RUN_TIMEOUT = 90 * 60
POLL_INTERVAL = 20
VERSION_PATTERN = re.compile(r'^(\d+)\.(\d+)\.(\d+)$')


class Failure(Exception):
    """Stops the release, with a message for the user."""


def gh(*args, write=False, check=True):
    """Runs gh, with the write token for writes and other repositories, and returns its output."""
    env = dict(os.environ)
    if write and os.environ.get('WRITE_TOKEN'):
        env['GH_TOKEN'] = os.environ['WRITE_TOKEN']
    result = subprocess.run(['gh', *args], env=env, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise Failure(f'gh {" ".join(args)} failed: {result.stderr.strip()}')
    return result


def gh_json(*args, write=False):
    return json.loads(gh(*args, write=write).stdout)


def gh_lines(*args, write=False):
    return [line for line in gh(*args, write=write).stdout.splitlines() if line]


def raw_file(repo, path, ref):
    """The content of a file of a repository at a ref, or None if it isn't there."""
    result = gh('api', f'repos/{ORG}/{repo}/contents/{path}?ref={ref}', '-H', 'Accept: application/vnd.github.raw',
                write=True, check=False)
    return result.stdout if result.returncode == 0 else None


def parse_version(tag):
    match = VERSION_PATTERN.match(tag)
    return tuple(int(part) for part in match.groups()) if match else None


def format_version(version):
    return '.'.join(str(part) for part in version)


def log(message=''):
    print(message, flush=True)


def warn(message):
    print(f'::warning::{message}' if os.environ.get('GITHUB_ACTIONS') else f'Warning: {message}', flush=True)


# 1. What is to be released


def last_release(repo):
    """The tag of the highest release, compared as numbers, or None. Drafts and pre-releases don't count."""
    releases = gh_json('release', 'list', '--repo', f'{ORG}/{repo}', '--exclude-drafts', '--exclude-pre-releases',
                       '--limit', '1000', '--json', 'tagName')
    versions = [(parse_version(r['tagName']), r['tagName']) for r in releases if parse_version(r['tagName'])]
    return max(versions)[1] if versions else None


def pull_requests_since(repo, last_tag, sha):
    """The pull requests merged into main whose merge commit is among the commits from last_tag to sha."""
    if last_tag:
        compare = f'repos/{ORG}/{repo}/compare/{last_tag}...{sha}'
        since = gh('api', compare, '--jq', '.merge_base_commit.commit.committer.date').stdout.strip()
        commits = set(gh_lines('api', '--paginate', f'{compare}?per_page=100', '--jq', '.commits[].sha'))
        search = ['--search', f'merged:>={since}']
    else:
        commits = set(gh_lines('api', '--paginate', f'repos/{ORG}/{repo}/commits?sha={sha}&per_page=100',
                               '--jq', '.[].sha'))
        search = []
    merged = gh_json('pr', 'list', '--repo', f'{ORG}/{repo}', '--base', 'main', '--state', 'merged', *search,
                     '--limit', '1000', '--json', 'number,title,url,labels,mergeCommit,headRefName,body')
    pulls = [p for p in merged if p['mergeCommit'] and p['mergeCommit']['oid'] in commits]
    return sorted(pulls, key=lambda p: p['number'])


def is_breaking(pull):
    return any(label['name'] == BREAKING for label in pull['labels'])


# 2. The build of the commit


def check_build(repo, sha, dry_run):
    """Fails unless the required checks of the pull request that made sha passed and no run on sha failed."""
    pulls = gh_json('api', f'repos/{ORG}/{repo}/commits/{sha}/pulls')
    made_by = [p for p in pulls if p.get('merge_commit_sha') == sha]
    if not made_by:
        raise Failure(f'No pull request made {sha}, as when someone pushed to main past the rules, so its build is '
                      'unknown. Release it with /release, which asks you.')
    number = made_by[0]['number']
    result = gh('pr', 'checks', str(number), '--repo', f'{ORG}/{repo}', '--required', '--json', 'name,bucket',
                check=False)
    checks = json.loads(result.stdout) if result.stdout.strip() else []
    if not checks:
        raise Failure(f'Pull request #{number}, which made {sha}, has no required checks, so its build is unknown.')
    failed = [c['name'] for c in checks if c['bucket'] not in ('pass', 'skipping')]
    if failed:
        raise Failure(f'The required checks {", ".join(failed)} of pull request #{number}, which made {sha}, '
                      "didn't pass.")
    log(f'The required checks of #{number}, which made {sha}, passed: {", ".join(c["name"] for c in checks)}')

    # A run on main can still show that something is wrong with the commit. The runs of this workflow are left out,
    # since this is one of them, and another one waits for this one.
    own = os.environ.get('GITHUB_WORKFLOW')
    deadline = time.time() + RUN_TIMEOUT
    while True:
        runs = [r for r in gh_json('run', 'list', '--repo', f'{ORG}/{repo}', '--commit', sha, '--limit', '100',
                                   '--json', 'databaseId,workflowName,status,conclusion,url')
                if r['workflowName'] != own]
        failed = [r for r in runs if r['conclusion'] in ('failure', 'timed_out', 'startup_failure')]
        if failed:
            raise Failure('Runs on the commit failed: ' + ', '.join(f'{r["workflowName"]} ({r["url"]})'
                                                                     for r in failed))
        going = [r for r in runs if r['status'] != 'completed']
        if not going or dry_run:
            for r in going:
                log(f'Not waiting for the run {r["workflowName"]} ({r["url"]}) in a dry run')
            return
        if time.time() > deadline:
            raise Failure('Runs on the commit are still going: ' + ', '.join(r['url'] for r in going))
        log(f'Waiting for {", ".join(r["workflowName"] for r in going)}')
        time.sleep(POLL_INTERVAL)


# 3. The version


def next_version(last_tag, breaking):
    if not last_tag:
        return (0, 1, 0)
    major, minor, patch = parse_version(last_tag)
    if major == 0:
        return (0, minor + 1, 0) if breaking else (0, minor, patch + 1)
    return (major + 1, 0, 0) if breaking else (major, minor + 1, 0)


def check_version(repo, version, last_tag, proposed):
    if not parse_version(version):
        raise Failure(f'The version {version} isn\'t of the form 1.2.3.')
    if last_tag and parse_version(version) <= parse_version(last_tag):
        raise Failure(f'The version {version} isn\'t higher than the last release, {last_tag}.')
    if parse_version(version) < proposed:
        warn(f'{version} is lower than {format_version(proposed)}, which the pull requests call for.')
    if gh('api', f'repos/{ORG}/{repo}/git/ref/tags/{version}', check=False).returncode == 0:
        raise Failure(f'The tag {version} exists already.')
    # A draft is seen only with a token that can write
    if gh('release', 'view', version, '--repo', f'{ORG}/{repo}', write=True, check=False).returncode == 0:
        raise Failure(f'A release {version} exists already, maybe as a draft.')


# 5. The package


def wait_for_deploy(repo, version):
    """Waits for the run of maven-deploy.yml that the release started, and returns its URL."""
    start = time.time()
    while True:
        runs = gh_json('run', 'list', '--repo', f'{ORG}/{repo}', '--workflow', 'maven-deploy.yml', '--event',
                       'release', '--branch', version, '--limit', '1', '--json', 'status,conclusion,url')
        if runs and runs[0]['status'] == 'completed':
            if runs[0]['conclusion'] != 'success':
                raise Failure(f'Publishing {version} failed ({runs[0]["url"]}). The release stays: GitHub Packages '
                              'refuses to replace what was published, so a rerun helps only if nothing of it was '
                              'uploaded. No issues were opened in the repositories that use it.')
            return runs[0]['url']
        if not runs and time.time() > start + 300:
            raise Failure(f'The release {version} started no run of maven-deploy.yml within 5 minutes.')
        if time.time() > start + RUN_TIMEOUT:
            raise Failure(f'Publishing {version} is still going: {runs[0]["url"]}')
        log(f'Waiting for {runs[0]["url"]}' if runs else 'Waiting for the run of maven-deploy.yml to start')
        time.sleep(POLL_INTERVAL)


# 6. The repositories that use the library


def local(tag):
    return tag.rsplit('}', 1)[-1]


def child_text(element, name):
    for child in element:
        if local(child.tag) == name:
            return (child.text or '').strip()
    return None


def parse_pom(text):
    try:
        return ElementTree.fromstring(text)
    except ElementTree.ParseError:
        return None


def poms(repo, ref):
    """The poms of a repository at a ref, by path."""
    tree = gh_json('api', f'repos/{ORG}/{repo}/git/trees/{ref}?recursive=1', write=True)
    paths = [e['path'] for e in tree['tree'] if e['type'] == 'blob' and e['path'].split('/')[-1] == 'pom.xml']
    result = {}
    for path in paths:
        root = parse_pom(raw_file(repo, path, ref) or '')
        if root is not None:
            result[path] = root
    return result


def published_artifacts(repo, sha):
    """The groupId and artifactId of each pom of the repository, which the release publishes."""
    artifacts = set()
    for root in poms(repo, sha).values():
        parent = next((c for c in root if local(c.tag) == 'parent'), None)
        group = child_text(root, 'groupId') or (child_text(parent, 'groupId') if parent is not None else None)
        artifact = child_text(root, 'artifactId')
        if group and artifact:
            artifacts.add((group, artifact))
    return artifacts


def uses(repo, artifacts):
    """Where the poms of repo name one of the artifacts, as (what, version) pairs, version describing where the version
    is pinned, or None where the pom names no version, as when a parent manages it."""
    found = {}
    repo_poms = poms(repo, 'HEAD')
    properties = {}
    for path, root in repo_poms.items():
        for element in root.iter():
            if local(element.tag) == 'properties':
                for prop in element:
                    properties.setdefault(local(prop.tag), (path, (prop.text or '').strip()))
    for path, root in repo_poms.items():
        for element in root.iter():
            kind = local(element.tag)
            if kind not in ('parent', 'dependency', 'plugin', 'extension'):
                continue
            key = (child_text(element, 'groupId'), child_text(element, 'artifactId'))
            if key not in artifacts:
                continue
            version = child_text(element, 'version')
            match = re.fullmatch(r'\$\{([^}]+)\}', version or '')
            if match and match.group(1) in ('project.version', 'project.parent.version'):
                continue
            if match and match.group(1) in properties:
                prop_path, value = properties[match.group(1)]
                pin = f'the property `{match.group(1)}`, `{value}` in `{prop_path}`'
            elif version:
                pin = f'the version of the {kind} `{key[1]}`, `{version}` in `{path}`'
            else:
                pin = None
            found.setdefault(key[1], set()).add((kind, pin))
    return found


def how_to_adapt(body):
    """The section "How to adapt" of a pull request's description, or None."""
    match = re.search(r'^##\s+How to adapt\s*$(.*?)(?=^##\s|\Z)', body or '', re.MULTILINE | re.DOTALL)
    return match.group(1).strip() if match and match.group(1).strip() else None


def issue_text(repo, version, release_url, used, breaking_pulls):
    lines = [f'[{repo} {version}]({release_url}) has been released. This repository uses it:', '']
    pins = set()
    for artifact, places in sorted(used.items()):
        kinds = ', '.join(sorted({kind for kind, _ in places}))
        lines.append(f'- `{artifact}`, as {kinds}')
        pins |= {pin for _, pin in places if pin}
    lines.append('')
    if pins:
        lines.append(f'Raise its version to `{version}` where this repository pins it:')
        lines.append('')
        lines += [f'- {pin}' for pin in sorted(pins)]
        lines.append('')
    if breaking_pulls:
        lines.append('These pull requests of the release are breaking: a repository that uses the library may have to '
                     'change to take it. Check whether they touch what this repository uses.')
        lines.append('')
        for pull in breaking_pulls:
            lines.append(f'### [{pull["title"]}]({pull["url"]})')
            lines.append('')
            lines.append(how_to_adapt(pull['body']) or 'The pull request doesn\'t say how to adapt: read it.')
            lines.append('')
    else:
        lines.append('None of its pull requests is labelled breaking.')
        lines.append('')
    lines.append(f'The [notes of the release]({release_url}) list all its pull requests.')
    return '\n'.join(lines)


def open_issues(repo, version, release_url, artifacts, breaking_pulls, dry_run):
    """Opens or comments on an issue in each repository that uses the artifacts, and returns the report's lines."""
    report = []
    marker = MARKER.format(repo=f'{ORG}/{repo}')
    names = gh_lines('repo', 'list', ORG, '--no-archived', '--limit', '1000', '--json', 'name', '--jq', '.[].name',
                     write=True)
    for name in sorted(names):
        if name == repo:
            continue
        used = uses(name, artifacts)
        if not used:
            continue
        title = (f'Raise {repo} to {version} and adapt to its breaking changes' if breaking_pulls
                 else f'Raise {repo} to {version}')
        text = issue_text(repo, version, release_url, used, breaking_pulls)
        existing = [i for i in gh_json('issue', 'list', '--repo', f'{ORG}/{name}', '--state', 'open', '--limit',
                                       '1000', '--json', 'number,title,body,url', write=True)
                    if marker in (i['body'] or '')]
        if dry_run:
            action = f'comment on {existing[0]["url"]}' if existing else 'open an issue'
            report.append(f'- {name}: would {action}, "{title}"')
            log(f'\n--- {name}: {action}, "{title}" ---\n{text}\n')
            continue
        if existing:
            issue = existing[0]
            comment(name, issue['number'], f'{version} supersedes the version this issue names.\n\n{text}')
            if issue['title'] != title:
                gh('issue', 'edit', str(issue['number']), '--repo', f'{ORG}/{name}', '--title', title, write=True)
            report.append(f'- {name}: commented on {issue["url"]}')
        else:
            url = create_issue(name, title, f'{marker}\n{text}')
            report.append(f'- {name}: opened {url}')
            add_to_board(url)
    if not report:
        report.append('- No other repository of the organization uses what the release publishes.')
    return report


def run_with_input(args, text):
    env = dict(os.environ)
    if os.environ.get('WRITE_TOKEN'):
        env['GH_TOKEN'] = os.environ['WRITE_TOKEN']
    result = subprocess.run(['gh', *args], env=env, input=text, capture_output=True, text=True)
    if result.returncode != 0:
        raise Failure(f'gh {" ".join(args)} failed: {result.stderr.strip()}')
    return result.stdout.strip()


def comment(repo, number, text):
    run_with_input(['issue', 'comment', str(number), '--repo', f'{ORG}/{repo}', '--body-file', '-'], text)


def create_issue(repo, title, text):
    return run_with_input(['issue', 'create', '--repo', f'{ORG}/{repo}', '--title', title, '--body-file', '-'], text)


def add_to_board(url):
    result = gh('project', 'item-add', '1', '--owner', ORG, '--url', url, '--format', 'json', '--jq', '.id',
                write=True, check=False)
    item = result.stdout.strip()
    if result.returncode != 0 or not item:
        warn(f'Could not add {url} to the board: {result.stderr.strip()}')
        return
    result = gh('project', 'item-edit', '--id', item, '--project-id', PROJECT_ID, '--field-id', STATUS_FIELD_ID,
                '--single-select-option-id', TODO_OPTION_ID, write=True, check=False)
    if result.returncode != 0:
        warn(f'Could not set {url} to Todo on the board: {result.stderr.strip()}')


# The release


def release(repo, version_input, dry_run):
    sha = gh('api', f'repos/{ORG}/{repo}/commits/main', '--jq', '.sha').stdout.strip()
    log(f'The last commit of main of {ORG}/{repo} is {sha}')
    for path in ('pom.xml', '.github/workflows/maven-deploy.yml'):
        if raw_file(repo, path, sha) is None:
            raise Failure(f'{ORG}/{repo} has no {path} at {sha}, so it publishes no library the way this expects.')

    last_tag = last_release(repo)
    pulls = pull_requests_since(repo, last_tag, sha)
    counted = [p for p in pulls if p['headRefName'] != SYNC_BRANCH]
    log(f'The last release is {last_tag or "none"}. Pull requests merged since:')
    for pull in pulls:
        flags = [f for f, on in ((BREAKING, is_breaking(pull)), ('sync, not counted', pull not in counted)) if on]
        log(f'  #{pull["number"]} {pull["title"]}' + (f' ({", ".join(flags)})' if flags else ''))
    if not counted:
        log('Nothing to release: no pull request other than the sync of the shared files was merged since '
            f'{last_tag}.' if last_tag else 'Nothing to release: no pull request was merged.')
        return None

    check_build(repo, sha, dry_run)

    breaking_pulls = [p for p in pulls if is_breaking(p)]
    proposed = next_version(last_tag, bool(breaking_pulls))
    version = version_input or format_version(proposed)
    check_version(repo, version, last_tag, proposed)
    if version_input:
        log(f'The version is {version}, as given')
    elif breaking_pulls:
        log(f'The version is {version}, as {len(breaking_pulls)} pull requests are labelled {BREAKING}')
    else:
        log(f'The version is {version}, as no pull request is labelled {BREAKING}')

    if dry_run:
        notes = gh('api', f'repos/{ORG}/{repo}/releases/generate-notes', '-f', f'tag_name={version}', '-f',
                   f'target_commitish={sha}', *(['-f', f'previous_tag_name={last_tag}'] if last_tag else []),
                   '--jq', '.body', write=True).stdout
        log(f'\nWould create the release {version} on {sha}, with these notes:\n\n{notes}')
        release_url = f'https://github.com/{ORG}/{repo}/releases/tag/{version}'
        deploy_url = None
    else:
        release_url = gh('release', 'create', version, '--repo', f'{ORG}/{repo}', '--target', sha, '--title', version,
                         '--generate-notes', *(['--notes-start-tag', last_tag] if last_tag else []),
                         write=True).stdout.strip()
        log(f'Created the release {release_url}')
        deploy_url = wait_for_deploy(repo, version)
        log(f'Published the package: {deploy_url}')

    artifacts = published_artifacts(repo, sha)
    issues = open_issues(repo, version, release_url, artifacts, breaking_pulls, dry_run)
    report = [f'### {"Dry run: would release" if dry_run else "Released"} {repo} {version}', '',
              f'- Release: {release_url}', f'- Commit: {sha}',
              f'- Package: {deploy_url or "not published in a dry run"}',
              f'- Breaking pull requests: {", ".join(p["url"] for p in breaking_pulls) or "none"}', '',
              'Issues in the repositories that use it:', '', *issues]
    return version, release_url, report


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('repo', help='the name of the repository, such as backend')
    parser.add_argument('--version', default='', help='the version to release, instead of the one proposed')
    parser.add_argument('--dry-run', action='store_true', help='create nothing, only print what would be done')
    args = parser.parse_args()
    try:
        result = release(args.repo, args.version.strip(), args.dry_run)
    except Failure as failure:
        print(f'::error::{failure}' if os.environ.get('GITHUB_ACTIONS') else f'Error: {failure}', file=sys.stderr)
        return 1
    report = result[2] if result else ['Nothing to release.']
    log('\n' + '\n'.join(report))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
            summary.write('\n'.join(report) + '\n')
    if os.environ.get('GITHUB_OUTPUT') and result:
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            output.write(f'version={result[0]}\nrelease-url={result[1]}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
