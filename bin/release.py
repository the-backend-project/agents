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
   with no release yet. --version overrides it. It stops if the repository has no label breaking, which
   bin/set-up-repository.sh creates, since without it every release would take the next patch version. It names the
   pull requests that change a pom.xml but aren't labelled breaking, as such a change can break the build of a
   repository that uses the library.
4. Creates the release on the commit, with notes that GitHub generates from the last release, which
   .github/release.yml of the repository groups by label.
5. Waits for the run of the repository's maven-deploy.yml that the release starts, which publishes the package.
6. Opens a pull request in each other repository of the organization whose poms use what the release publishes, on a
   branch from main such as raise-backend-to-0.7.0. It raises the version where the poms pin it, as a property, or the
   version of a parent, dependency, plugin or extension, and records the checksums in .mvn/checksums/checksums.sha256:
   it removes the lines of the library's artifacts at the versions it raised from, runs
   mvn verify -DskipTests -Daether.artifactResolver.postProcessor.trustedChecksums.record=true, which records what
   Maven resolves now, also what was removed but is still resolved, and sorts the file as LC_ALL=C sort does. The
   description says what the repository uses and, for a release with breaking pull requests, quotes their sections
   "How to adapt", and names the pull requests that change poms without the label. If the pull request of an earlier
   release is still open, it merges main into its branch, raises it to the new version, pushes without force, retitles
   the pull request and comments on it instead. It closes the issues that earlier versions of the script opened instead
   of pull requests. It goes on with the other repositories when one fails, and exits with 1 at the end.

With --dry-run it does the checks and prints the release and the pull requests it would make, with the change to the
poms, but pushes and creates nothing, records no checksums, as the version isn't published, and doesn't wait for runs.

It runs gh with the token in GH_TOKEN for what it reads of the repository, and in WRITE_TOKEN, where set, for the rest:
creating the release, generating the notes of a dry run, which takes write access too, and reading and writing the other
repositories, also with git, which needs gh as its credential helper (gh auth setup-git) and a committer. The workflow
passes the job's token and a token of the organization's GitHub App, as a release created with the job's token wouldn't
start maven-deploy.yml. Run by hand, both are your own gh login. Maven reads the packages in GitHub Packages with the
credentials of ~/.m2/settings.xml, to which it adds, for each repository of GitHub Packages that a pom names without
credentials there, those in the environment variables GITHUB_ACTOR and GITHUB_TOKEN. GITHUB_WORKFLOW, which Actions
sets, names the workflow whose runs on the commit are not waited for, since this is one of them.

The report is printed, and added to GITHUB_STEP_SUMMARY and GITHUB_OUTPUT (version, release-url) where those are set.
"""

import argparse
import collections
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ElementTree

ORG = 'the-backend-project'
BREAKING = 'breaking'
# The branch the workflow Sync the shared files opens its pull requests from
SYNC_BRANCH = 'sync-shared-files'
# Marks the pull requests this script opens in a repository that uses the library, so that a later release finds them
PULL_REQUEST_MARKER = '<!-- release-pull-request: {repo} -->'
# Marked the issues that earlier versions of this script opened instead, which a release closes
ISSUE_MARKER = '<!-- release-issue: {repo} -->'
# The checksums of the artifacts that Maven resolves, which the repositories record as their CONTRIBUTING.md describes
CHECKSUMS = '.mvn/checksums/checksums.sha256'
RECORD_PROPERTY = 'aether.artifactResolver.postProcessor.trustedChecksums.record'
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


def check_breaking_label(repo):
    """Fails if the repository has no label breaking, as then no pull request can have it."""
    if gh('api', f'repos/{ORG}/{repo}/labels/{BREAKING}', check=False).returncode != 0:
        raise Failure(f'{ORG}/{repo} has no label {BREAKING}, so no pull request can be labelled breaking and every '
                      'release would take the next patch version. An owner of the organization sets the repository up '
                      f'with bin/set-up-repository.sh {repo} of {ORG}/agents. Then label the breaking pull requests '
                      'since the last release, and run the release again.')


def changes_poms(repo, pull):
    """Whether the pull request changes a pom.xml, which can break the build of a repository that uses the library,
    as when it removes a version that a parent manages."""
    files = gh_lines('api', '--paginate', f'repos/{ORG}/{repo}/pulls/{pull["number"]}/files?per_page=100',
                     '--jq', '.[].filename')
    return any(os.path.basename(f) == 'pom.xml' for f in files)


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
                              'uploaded. No pull requests were opened in the repositories that use it.')
            return runs[0]['url']
        if not runs and time.time() > start + 300:
            raise Failure(f'The release {version} started no run of maven-deploy.yml within 5 minutes.')
        if time.time() > start + RUN_TIMEOUT:
            raise Failure(f'Publishing {version} is still going: {runs[0]["url"]}')
        log(f'Waiting for {runs[0]["url"]}' if runs else 'Waiting for the run of maven-deploy.yml to start')
        time.sleep(POLL_INTERVAL)


# 6. The repositories that use the library


# Where a pom pins the version of an artifact of the library: kind is 'property', for a property, whose name is name, or
# the element, parent, dependency, plugin or extension, whose artifactId is name. value is the version pinned.
Pin = collections.namedtuple('Pin', 'path kind name value')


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


def local_poms(directory):
    """The poms of a checkout, by path, leaving out what a build writes in target."""
    result = {}
    for parent, dirs, files in os.walk(directory):
        dirs[:] = [d for d in dirs if d not in ('.git', 'target')]
        if 'pom.xml' in files:
            path = os.path.relpath(os.path.join(parent, 'pom.xml'), directory)
            with open(os.path.join(directory, path)) as file:
                root = parse_pom(file.read())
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


def uses(repo_poms, artifacts):
    """Where the poms name one of the artifacts: the kinds of element that name each, by artifactId, and the pins of
    their versions. A version that a parent manages, or that a property of a pom outside the repository gives, has no
    pin."""
    properties = {}
    for path, root in repo_poms.items():
        for element in root.iter():
            if local(element.tag) == 'properties':
                for prop in element:
                    name = local(prop.tag)
                    properties.setdefault(name, set()).add(Pin(path, 'property', name, (prop.text or '').strip()))
    used, pins = {}, set()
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
            used.setdefault(key[1], set()).add(kind)
            if match:
                pins |= properties.get(match.group(1), set())
            elif version:
                pins.add(Pin(path, kind, key[1], version))
    return used, pins


def describe(pin):
    if pin.kind == 'property':
        return f'the property `{pin.name}`, `{pin.value}` in `{pin.path}`'
    return f'the version of the {pin.kind} `{pin.name}`, `{pin.value}` in `{pin.path}`'


def to_raise(pins, version):
    """The pins of a version lower than the one released. A pin that isn't a version of the form 1.2.3 is left."""
    lower = {pin for pin in pins if parse_version(pin.value) and parse_version(pin.value) < parse_version(version)}
    for pin in sorted(pins - lower):
        if not parse_version(pin.value):
            warn(f'Not raising {describe(pin)}, which isn\'t a version of the form 1.2.3')
    return lower


def raise_pin(directory, pin, version):
    """Raises the version of a pin in the text of its pom, which keeps the pom's layout and comments."""
    name, value = re.escape(pin.name), re.escape(pin.value)
    if pin.kind == 'property':
        pattern = re.compile(rf'(<{name}>\s*){value}(\s*</{name}>)')
    else:
        # The element's artifactId and then its version, not past its end tag
        inside = rf'(?:(?!</{pin.kind}>).)*?'
        pattern = re.compile(rf'(<{pin.kind}>{inside}<artifactId>\s*{name}\s*</artifactId>{inside}<version>\s*)'
                             rf'{value}(\s*</version>)', re.DOTALL)
    path = os.path.join(directory, pin.path)
    with open(path) as file:
        text = file.read()
    text, count = pattern.subn(lambda m: m.group(1) + version + m.group(2), text)
    if not count:
        raise Failure(f'Could not find {describe(pin)} in the text of the pom.')
    with open(path, 'w') as file:
        file.write(text)


def maven_servers(repo_poms):
    """The ids of the repositories in GitHub Packages that the poms name."""
    ids = set()
    for root in repo_poms.values():
        for element in root.iter():
            if local(element.tag) in ('repository', 'pluginRepository') and \
                    'maven.pkg.github.com' in (child_text(element, 'url') or ''):
                ids.add(child_text(element, 'id'))
    return ids - {None, ''}


def maven_settings(repo_poms, work_dir):
    """A settings file with credentials for each repository in GitHub Packages that the poms name, from the environment
    variables GITHUB_ACTOR and GITHUB_TOKEN as set-up-maven gives them, added to those of ~/.m2/settings.xml. None if
    that has them all."""
    path = os.path.expanduser('~/.m2/settings.xml')
    text = open(path).read() if os.path.exists(path) else '<settings>\n</settings>\n'
    root = parse_pom(text)
    if root is None:
        raise Failure(f'Could not read {path}.')
    have = {child_text(server, 'id') for server in root.iter() if local(server.tag) == 'server'}
    missing = sorted(maven_servers(repo_poms) - have)
    if not missing:
        return None
    servers = ''.join(f'    <server>\n      <id>{server}</id>\n      <username>${{env.GITHUB_ACTOR}}</username>\n'
                      f'      <password>${{env.GITHUB_TOKEN}}</password>\n    </server>\n' for server in missing)
    if '</servers>' in text:
        text = re.sub(r'\n?[ \t]*</servers>', lambda m: f'\n{servers}  </servers>', text, count=1)
    else:
        text = re.sub(r'(<settings\b[^>]*>)', lambda m: f'{m.group(1)}\n  <servers>\n{servers}  </servers>', text,
                      count=1)
    settings = os.path.join(work_dir, 'settings.xml')
    with open(settings, 'w') as file:
        file.write(text)
    return settings


def record_checksums(directory, settings):
    """Records the checksums of what Maven resolves, as CONTRIBUTING.md of the repositories describes. Returns None, or
    the first errors of Maven if it failed, as when the release breaks the code of the repository. Maven goes on with
    the modules that don't depend on one that failed, and records what it resolved."""
    args = ['mvn', '-B', '-fae', 'verify', '-DskipTests', f'-D{RECORD_PROPERTY}=true', *(['-s', settings] if settings
                                                                                       else [])]
    log(f'Running {" ".join(args)}')
    result = subprocess.run(args, cwd=directory, capture_output=True, text=True)
    if result.returncode == 0:
        return None
    lines = result.stdout.splitlines()
    errors = '\n'.join([line for line in lines if line.startswith('[ERROR]')][:30] or lines[-30:])
    warn(f'Maven failed in {directory}:\n{errors}')
    return errors


def prune_checksums(directory, artifacts, old_versions):
    """Removes the lines of the artifacts at the old versions from the checksums file. Maven records them again if
    something still resolves them, as another library built with the old version can."""
    path = os.path.join(directory, CHECKSUMS)
    prefixes = tuple(f'{group.replace(".", "/")}/{artifact}/{old}/' for group, artifact in artifacts
                     for old in old_versions)
    with open(path) as file:
        lines = file.read().splitlines()
    kept = [line for line in lines if line.strip() and not line.split(maxsplit=1)[-1].startswith(prefixes)]
    write_checksums(path, kept)


def sort_checksums(directory):
    """Sorts the checksums file as LC_ALL=C sort does, by the bytes of each line, which is their code points."""
    path = os.path.join(directory, CHECKSUMS)
    with open(path) as file:
        lines = [line for line in file.read().splitlines() if line.strip()]
    write_checksums(path, sorted(lines))


def write_checksums(path, lines):
    with open(path, 'w') as file:
        file.write(''.join(f'{line}\n' for line in lines))


def how_to_adapt(body):
    """The section "How to adapt" of a pull request's description, or None."""
    match = re.search(r'^##\s+How to adapt\s*$(.*?)(?=^##\s|\Z)', body or '', re.MULTILINE | re.DOTALL)
    return match.group(1).strip() if match and match.group(1).strip() else None


def pull_request_text(repo, version, release_url, used, raised, branch, checksums, maven_failure, breaking_pulls,
                      pom_pulls):
    lines = [f'[{repo} {version}]({release_url}) has been released. This repository uses it:', '']
    for artifact, kinds in sorted(used.items()):
        lines.append(f'- `{artifact}`, as {", ".join(sorted(kinds))}')
    lines += ['', f'This pull request raises its version to `{version}` where this repository pins it:', '']
    lines += [f'- {describe(pin)}' for pin in sorted(raised)]
    lines.append('')
    if checksums:
        lines += [f'It records the checksums of what Maven resolves now in `{CHECKSUMS}`, and removes those of '
                  f'{repo} at the versions it raised from.', '']
    if maven_failure:
        lines += ['Maven failed while recording them, so the checksums of the modules that it didn\'t build may be '
                  'missing:', '', '```', maven_failure, '```', '']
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
        lines += ['None of its pull requests is labelled breaking.', '']
    if pom_pulls:
        lines.append('These pull requests of the release change its poms but aren\'t labelled breaking. If Maven or '
                     'the checks fail, look at them first, as for a version that a parent no longer manages:')
        lines.append('')
        lines += [f'- [{pull["title"]}]({pull["url"]})' for pull in pom_pulls]
        lines.append('')
    lines += [f'If the checks fail, the release changed something this repository uses: adapt the code on the branch '
              f'`{branch}`, as the sections `How to adapt` of the breaking pull requests say, record the checksums '
              'again as `CONTRIBUTING.md` describes, and push.', '',
              f'The [notes of the release]({release_url}) list all its pull requests. The workflow Release of {repo} '
              f'opened this pull request with `bin/release.py` of {ORG}/agents, and updates it when it releases '
              'another version before this one is merged.']
    return '\n'.join(lines)


def git(directory, *args, check=True):
    """Runs git in a clone, with the write token for gh as credential helper."""
    env = dict(os.environ)
    if os.environ.get('WRITE_TOKEN'):
        env['GH_TOKEN'] = os.environ['WRITE_TOKEN']
    result = subprocess.run(['git', '-C', directory, *args], env=env, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise Failure(f'git {" ".join(args)} failed in {directory}: {result.stderr.strip()}')
    return result


def open_pull_requests(repo, version, release_url, artifacts, breaking_pulls, pom_pulls, dry_run):
    """Opens or updates a pull request in each repository that uses the artifacts. Returns the report's lines and
    whether it failed for any of them."""
    report, failed = [], False
    names = gh_lines('repo', 'list', ORG, '--no-archived', '--limit', '1000', '--json', 'name', '--jq', '.[].name',
                     write=True)
    with tempfile.TemporaryDirectory() as work_dir:
        for name in sorted(names):
            if name == repo or not uses(poms(name, 'HEAD'), artifacts)[0]:
                continue
            log(f'::group::{name}' if os.environ.get('GITHUB_ACTIONS') else f'\n--- {name} ---')
            try:
                report.append(f'- {name}: ' + raise_in(name, repo, version, release_url, artifacts, breaking_pulls,
                                                       pom_pulls, os.path.join(work_dir, name), dry_run))
            except Failure as failure:
                print(f'::error::{name}: {failure}' if os.environ.get('GITHUB_ACTIONS') else f'Error: {failure}',
                      file=sys.stderr, flush=True)
                report.append(f'- {name}: failed: {failure}')
                failed = True
            if os.environ.get('GITHUB_ACTIONS'):
                log('::endgroup::')
    if not report:
        report.append('- No other repository of the organization uses what the release publishes.')
    return report, failed


def raise_in(name, repo, version, release_url, artifacts, breaking_pulls, pom_pulls, directory, dry_run):
    """Opens or updates the pull request of a repository that uses the artifacts, and closes the issues that earlier
    releases opened there. Returns what it did, for the report."""
    marker = PULL_REQUEST_MARKER.format(repo=f'{ORG}/{repo}')
    issue_marker = ISSUE_MARKER.format(repo=f'{ORG}/{repo}')
    existing = [p for p in gh_json('pr', 'list', '--repo', f'{ORG}/{name}', '--state', 'open', '--limit', '1000',
                                   '--json', 'number,title,body,url,headRefName', write=True)
                if marker in (p['body'] or '')]
    issues = [i for i in gh_json('issue', 'list', '--repo', f'{ORG}/{name}', '--state', 'open', '--limit', '1000',
                                 '--json', 'number,body,url', write=True)
              if issue_marker in (i['body'] or '')]
    pull = existing[0] if existing else None
    branch = pull['headRefName'] if pull else f'raise-{repo}-to-{version}'

    gh('repo', 'clone', f'{ORG}/{name}', directory, '--', '--quiet', write=True)
    # Lines that both main and the branch added to the checksums file are kept, and sorted again below
    with open(os.path.join(directory, '.git', 'info', 'attributes'), 'a') as attributes:
        attributes.write(f'/{CHECKSUMS} merge=union\n')
    if git(directory, 'rev-parse', '--verify', '--quiet', f'refs/remotes/origin/{branch}', check=False).returncode == 0:
        # The branch of an earlier release, or of an earlier run that failed, gets main merged into it, so that it is
        # never force-pushed
        git(directory, 'switch', '--quiet', branch)
        if git(directory, 'merge', '--no-edit', 'origin/main', check=False).returncode != 0:
            raise Failure(f'Merging main into {branch} failed. Resolve the conflicts on the branch, or close its pull '
                          'request and delete the branch, and run the release again.')
    else:
        git(directory, 'switch', '--quiet', '-c', branch, 'origin/main')

    repo_poms = local_poms(directory)
    used, pins = uses(repo_poms, artifacts)
    raised = to_raise(pins, version)
    for pin in sorted(raised):
        raise_pin(directory, pin, version)
    if not raised and not pull:
        return f'pins no version of {repo} lower than {version}: nothing to raise'
    # A Conventional Commit, as the titles of the pull requests are, of the type fix: raising a library changes what an
    # app that uses it runs, which the app then releases and deploys (see bin/release-app.py)
    title = (f'fix(deps): Raise {repo} to {version} and adapt to its breaking changes' if breaking_pulls
             else f'fix(deps): Raise {repo} to {version}')
    checksums = os.path.exists(os.path.join(directory, CHECKSUMS))
    if dry_run:
        diff = git(directory, 'diff', 'origin/main', '--', '*pom.xml').stdout
        action = f'update {pull["url"]}' if pull else f'open a pull request from {branch}'
        log(f'Would {action}, "{title}", recording the checksums with Maven' if checksums else
            f'Would {action}, "{title}"')
        log(diff or f'The poms on {branch} pin no version of {repo} lower than {version}.')
        closing = f', and close {", ".join(i["url"] for i in issues)}' if issues else ''
        return f'would {action}, "{title}"{closing}'

    maven_failure = None
    if checksums:
        prune_checksums(directory, artifacts, {pin.value for pin in raised})
        maven_failure = record_checksums(directory, maven_settings(repo_poms, os.path.dirname(directory)))
        sort_checksums(directory)
    git(directory, 'add', '--update')
    if git(directory, 'diff', '--cached', '--quiet', check=False).returncode != 0:
        git(directory, 'commit', '--quiet', '-m', f'fix(deps): Raise {repo} to {version}',
            '-m', f'Released in {release_url}. The checksums were recorded with Maven.' if checksums else
            f'Released in {release_url}.')
    git(directory, 'push', '--quiet', 'origin', branch)

    text = f'{marker}\n' + pull_request_text(repo, version, release_url, used, raised or pins, branch, checksums,
                                             maven_failure, breaking_pulls, pom_pulls)
    if pull:
        run_with_input(['pr', 'edit', str(pull['number']), '--repo', f'{ORG}/{name}', '--title', title,
                        '--body-file', '-'], text)
        run_with_input(['pr', 'comment', str(pull['number']), '--repo', f'{ORG}/{name}', '--body-file', '-'],
                       f'{version} supersedes the version this pull request raised to: it raises to {version} now.')
        url, did = pull['url'], 'updated'
    else:
        url = run_with_input(['pr', 'create', '--repo', f'{ORG}/{name}', '--base', 'main', '--head', branch,
                              '--title', title, '--body-file', '-'], text)
        did = 'opened'
    for issue in issues:
        gh('issue', 'close', str(issue['number']), '--repo', f'{ORG}/{name}', '--comment',
           f'Superseded by {url}, which raises {repo} to {version}.', write=True)
    closed = f', and closed {", ".join(i["url"] for i in issues)}' if issues else ''
    return f'{did} {url}' + (' (Maven failed while recording the checksums)' if maven_failure else '') + closed


def run_with_input(args, text):
    env = dict(os.environ)
    if os.environ.get('WRITE_TOKEN'):
        env['GH_TOKEN'] = os.environ['WRITE_TOKEN']
    result = subprocess.run(['gh', *args], env=env, input=text, capture_output=True, text=True)
    if result.returncode != 0:
        raise Failure(f'gh {" ".join(args)} failed: {result.stderr.strip()}')
    return result.stdout.strip()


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
    check_breaking_label(repo)

    breaking_pulls = [p for p in pulls if is_breaking(p)]
    pom_pulls = [p for p in counted if not is_breaking(p) and changes_poms(repo, p)]
    for pull in pom_pulls:
        warn(f'#{pull["number"]} changes poms but isn\'t labelled {BREAKING}: check that a repository that uses the '
             f'library doesn\'t have to change to take it ({pull["url"]})')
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
    pulls_report, failed = open_pull_requests(repo, version, release_url, artifacts, breaking_pulls, pom_pulls,
                                              dry_run)
    report = [f'### {"Dry run: would release" if dry_run else "Released"} {repo} {version}', '',
              f'- Release: {release_url}', f'- Commit: {sha}',
              f'- Package: {deploy_url or "not published in a dry run"}',
              f'- Breaking pull requests: {", ".join(p["url"] for p in breaking_pulls) or "none"}',
              f'- Pull requests that change poms without the label {BREAKING}: '
              f'{", ".join(p["url"] for p in pom_pulls) or "none"}', '',
              'Pull requests in the repositories that use it:', '', *pulls_report]
    return version, release_url, report, failed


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
    # The release stays, but a repository that uses it didn't get its pull request
    return 1 if result and result[3] else 0


if __name__ == '__main__':
    sys.exit(main())
