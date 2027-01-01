"""What bin/release.py and bin/release-app.py share: reading the commits of a release from the Git history of the
repository, and writing its notes into an annotated tag and a release.

The pull requests are squash-merged with their titles as the commits' titles and their descriptions as the commits'
bodies (squash_merge_commit_message: PR_BODY in repositories/settings.json). So a commit on main says what the change
does, whether it is breaking and how to adapt to it, and a release needs nothing but the commits. A description, and so
a commit's body, is laid out as AGENTS.md describes:

1. What changed and why, for someone who uses the library or the app: the text of the release notes.
2. A section "## How to adapt", for a breaking change.
3. What a reviewer needs and a reader of the notes doesn't, under headings of its own, such as "## Review".
4. The trailers, such as "Closes #N", and the Co-authored-by trailers that GitHub adds.

The notes take a commit's title, the text before its first heading, without the trailers, and its section How to adapt.

The scripts run with python3 -I, which leaves the directory of the script out of sys.path, so they add it themselves
before they import this module.
"""

import collections
import os
import re
import subprocess
import tempfile

ORG = 'the-backend-project'
# The types of Conventional Commits (https://www.conventionalcommits.org/en/v1.0.0/)
RELEASING_TYPES = ('feat', 'fix', 'perf', 'revert')
OTHER_TYPES = ('build', 'chore', 'ci', 'docs', 'refactor', 'style', 'test')
TITLE_PATTERN = re.compile(r'^(?P<type>[A-Za-z]+)(\([^()\s][^()]*\))?(?P<breaking>!)?: \S')
BREAKING_FOOTER = re.compile(r'^BREAKING[ -]CHANGE: ', re.MULTILINE)
# The title of the pull requests of the sync of the shared files (bin/open-sync-pull-requests.sh), which had no type
# before the titles were Conventional Commits. GitHub adds the number of the pull request to the commit's title.
SYNC_TITLE = re.compile(rf'^(chore: )?Sync the shared files from {ORG}/agents( \(#\d+\))?$')
HEADING = re.compile(r'^#{1,6}\s')
HOW_TO_ADAPT = re.compile(r'^##\s+How to adapt\s*$(.*?)(?=^#{1,2}\s|\Z)', re.MULTILINE | re.DOTALL)
# A line that closes an issue, such as "Closes #N", or that a coding agent adds to say it wrote the description
CLOSING = re.compile(r'^((Close[sd]?|Fix(e[sd])?|Resolve[sd]?) (\S+)?#\d+\.?|🤖 Generated with .*)$', re.IGNORECASE)
LEADING_CLOSING = re.compile(r'^(Close[sd]?|Fix(e[sd])?|Resolve[sd]?) (\S+)?#\d+\.\s+', re.IGNORECASE)
# A line of the trailers, "Key: value", as Git and GitHub write them, such as Co-authored-by
TRAILER = re.compile(r'^[A-Za-z][\w-]*: \S')

# A commit on main: its full sha, the first line of its message, the rest of it and the paths it changes
Commit = collections.namedtuple('Commit', 'sha title body files')


class Failure(Exception):
    """Stops the release, with a message for the user."""


def write_env():
    """The environment for gh and git with the write token, where it is set, as GH_TOKEN, which gh also gives git as
    its credential helper."""
    env = dict(os.environ)
    if os.environ.get('WRITE_TOKEN'):
        env['GH_TOKEN'] = os.environ['WRITE_TOKEN']
    return env


def gh(*args, write=False, check=True, input=None):
    """Runs gh, with the write token for writes and other repositories, and returns its result."""
    result = subprocess.run(['gh', *args], env=write_env() if write else dict(os.environ), input=input,
                            capture_output=True, text=True)
    if check and result.returncode != 0:
        raise Failure(f'gh {" ".join(args)} failed: {result.stderr.strip()}')
    return result


def git(directory, *args, check=True):
    """Runs git in a clone, with the write token for gh as credential helper."""
    result = subprocess.run(['git', '-C', directory, *args], env=write_env(), capture_output=True, text=True)
    if check and result.returncode != 0:
        raise Failure(f'git {" ".join(args)} failed in {directory}: {result.stderr.strip()}')
    return result


def clone(repo, directory):
    """Clones the repository with its tags, without the content of its files, which git fetches when it needs it."""
    gh('repo', 'clone', f'{ORG}/{repo}', directory, '--', '--quiet', '--filter=blob:none', write=True)


def commits(directory, last_tag, sha):
    """The commits after the tag up to sha, or up to sha with no tag, oldest first. Fails if sha isn't after the tag."""
    if last_tag and git(directory, 'merge-base', '--is-ancestor', last_tag, sha, check=False).returncode != 0:
        raise Failure(f'{sha} is not after the release {last_tag}.')
    revisions = f'{last_tag}..{sha}' if last_tag else sha
    log = git(directory, 'log', '--reverse', '--format=%H%x00%B%x1e', revisions).stdout
    result = []
    for entry in log.split('\x1e'):
        if not entry.strip():
            continue
        commit, message = entry.strip('\n').split('\x00', 1)
        title, _, body = message.strip().partition('\n')
        files = git(directory, 'diff-tree', '--root', '--no-commit-id', '--name-only', '-r', commit).stdout.split()
        result.append(Commit(commit, title.strip(), body.strip(), files))
    return result


def kind(title, body=''):
    """The type of the commit's title, lowercased, and whether the commit marks a breaking change, with ! after the
    type or scope or a footer BREAKING CHANGE, or None for a title that isn't a Conventional Commit of one of the
    types."""
    match = TITLE_PATTERN.match(title.strip())
    if not match:
        return None
    commit_type = match.group('type').lower()
    if commit_type not in RELEASING_TYPES + OTHER_TYPES:
        return None
    return commit_type, bool(match.group('breaking')) or bool(BREAKING_FOOTER.search(body or ''))


def is_breaking(commit):
    k = kind(commit.title, commit.body)
    return bool(k and k[1])


def is_sync(commit):
    return bool(SYNC_TITLE.match(commit.title))


def how_to_adapt(body):
    """The section "How to adapt" of a commit's body, or None."""
    match = HOW_TO_ADAPT.search(body or '')
    return match.group(1).strip() if match and match.group(1).strip() else None


def demote(markdown, levels):
    """The Markdown with its headings that many levels lower, so that they sit under a heading of the notes."""
    return re.sub(r'^(#{1,6})(?=\s)', lambda m: '#' * min(6, len(m.group(1)) + levels), markdown, flags=re.MULTILINE)


def text(body):
    """The text of a commit's body for the release notes: what comes before its first heading, without the trailers."""
    lines = []
    for line in (body or '').splitlines():
        if HEADING.match(line):
            break
        lines.append(line)
    paragraphs = [p for p in re.split(r'\n\s*\n', '\n'.join(lines).strip()) if p.strip()]

    def only(pattern, paragraph):
        return all(pattern.match(line.strip()) or CLOSING.match(line.strip()) for line in paragraph.splitlines())

    # A paragraph that only closes issues may stand anywhere, as "Closes #N." at the start of older descriptions, and
    # the trailers are the last paragraphs
    paragraphs = [p for p in paragraphs if not only(CLOSING, p)]
    while paragraphs and only(TRAILER, paragraphs[-1]):
        paragraphs.pop()
    # and older descriptions also begin a paragraph with it, as in "Closes #N. The change ..."
    paragraphs = [LEADING_CLOSING.sub('', p) for p in paragraphs]
    return '\n\n'.join(p for p in paragraphs if p.strip())


def notes(commits_):
    """The release notes of the commits: the breaking changes first, each with its title, its text and its section
    How to adapt, then the other changes, each with its title and text. The syncs of the shared files are left out.
    GitHub links the short shas and the numbers of the pull requests in the titles."""
    shown = [c for c in commits_ if not is_sync(c)]
    breaking = [c for c in shown if is_breaking(c)]
    other = [c for c in shown if not is_breaking(c)]
    lines = []
    for heading, group in (('Breaking changes', breaking), ('Other changes', other)):
        if not group:
            continue
        lines += [f'## {heading}', '']
        for commit in group:
            lines += [f'### {commit.title} ({commit.sha[:7]})', '']
            if text(commit.body):
                lines += [text(commit.body), '']
            if commit in breaking:
                # The section's own headings, ### and lower, go under #### How to adapt
                adapt = how_to_adapt(commit.body)
                lines += ['#### How to adapt', '',
                          demote(adapt, 2) if adapt else 'The commit doesn\'t say how to adapt.', '']
    return '\n'.join(lines).strip() + '\n' if lines else 'No changes but the syncs of the shared files.\n'


def tag_and_release(repo, directory, version, sha, release_notes):
    """Creates the annotated tag of the version on sha with the notes, pushes it, and creates the release of the tag
    with the same notes, with the write token, so that the release starts the repository's workflows. Returns the URL
    of the release."""
    with tempfile.NamedTemporaryFile('w', suffix='.md', delete=False) as file:
        file.write(f'{repo} {version}\n\n{release_notes}')
    try:
        # verbatim, as the default would take the headings of the notes for comments and drop them
        git(directory, 'tag', '--annotate', '--cleanup=verbatim', '--file', file.name, version, sha)
        git(directory, 'push', '--quiet', 'origin', f'refs/tags/{version}')
    finally:
        os.unlink(file.name)
    return gh('release', 'create', version, '--repo', f'{ORG}/{repo}', '--verify-tag', '--title', version,
              '--notes-file', '-', write=True, input=release_notes).stdout.strip()
