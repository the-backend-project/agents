# Coding agents in the-backend-project

A coding agent, such as Claude Code or Mistral Vibe, does the work of an issue from start to end: it reads the issue,
plans the change, writes the code and the documentation, runs the tests and opens a pull request. You decide what to
work on, confirm the plan when it isn't obvious, and review the pull request. Several agents can work at the same time,
each on its own issue.

This repository holds what the agents need in every repository of the organization:

- The skills [`/fix`](#the-fix-skill) and [`/release`](#the-release-skill), the conventions that every repository's
  agents follow, and the scripts that start the test databases, which each repository copies (see
  [Shared conventions and skills](#shared-conventions-and-skills)).
- The [kits](#sandboxing) for running the agents in a Docker Sandbox, in [docker-sbx](docker-sbx):
  [base](docker-sbx/base), which every sandbox has, [java](docker-sbx/java), with the toolchain of the repositories
  written in Java, [github-packages](docker-sbx/github-packages), for the
  repositories that build on the backend's libraries, [vibe](docker-sbx/vibe), which Vibe's sandboxes are created
  from, and [intellij-mcp](docker-sbx/intellij-mcp), [web](docker-sbx/web),
  [vibe-local-model](docker-sbx/vibe-local-model) and [claude-local-model](docker-sbx/claude-local-model), which you
  add when you want them.
- The [settings, rulesets and labels](#repository-settings-and-rulesets) that every repository of the organization
  has, in [repositories](repositories), with the script that sets a repository up and the workflow that checks them
  all.
- The [actions that set up Maven](#maven-in-ci) in the workflows of the repositories that build with it.
- The [workflow that deploys to Azure](#deploying-to-azure) a Pulumi program of a repository, such as one using
  [deploy-azure](https://github.com/the-backend-project/deploy-azure).
- The [workflow that releases](#releasing) the library of a repository, on a schedule or by hand.
- The [workflow that publishes](#publishing-a-release) what a release builds, images and libraries, with the tool of
  [publish](https://github.com/the-backend-project/publish).

What only one repository needs stays in that repository: how to build and test it in its `AGENTS.md`, its own skills,
and what its agents need besides the shared kits and scripts, such as how the agents of `backend` use the test
databases, described in
[Working with coding agents](https://the-backend-project.github.io/backend/coding-agents/) on its documentation site.

## The `/fix` skill

A skill is a set of instructions that an agent follows for a kind of task. The skill [`/fix`](.agents/skills/fix) takes
issue N from the [project board](https://github.com/orgs/the-backend-project/projects/1) to a pull request: run
`/fix N`, or say "Fix #N", in a worktree of its own (see [Worktrees](#worktrees)). Name an issue of another repository
as GitHub writes references, `<name>#N`, `the-backend-project/<name>#N` or with its URL. It works with
[Claude Code](https://claude.com/claude-code) and [Mistral Vibe](https://github.com/mistralai/mistral-vibe), and needs
the [GitHub CLI](https://cli.github.com) (`gh`), logged in with your account. It works on the issues of any repository
of the organization that has the skill, the one whose checkout the agent runs in: it takes the repository from the
remote of the checkout that points to `the-backend-project`, or from the repository a fork was made from, and uses the
organization's board. Steps that need what only some repositories have, such as `backend`'s architecture rules, its
docs site or its dependency updates issue, it skips where the repository doesn't have them.

[SKILL.md](.agents/skills/fix/SKILL.md) holds only the main path, starting with a checklist of its steps, so that a
small local model with a short context can follow it without losing its way among the rare cases. It has the agent read
the issue's body, and follow it, before any planning. The rare cases are in files next to it, which the agent reads only
when the case arises: working from a fork ([fork.md](.agents/skills/fix/fork.md)), why the skill may be out of date
([stale-skill.md](.agents/skills/fix/stale-skill.md)), the main checkout and where worktrees belong
([worktree.md](.agents/skills/fix/worktree.md)), an issue of another repository
([other-repository.md](.agents/skills/fix/other-repository.md)), earlier work on the issue
([continue.md](.agents/skills/fix/continue.md)), a breaking change ([breaking.md](.agents/skills/fix/breaking.md))
and issues labelled `dependencies` ([dependencies.md](.agents/skills/fix/dependencies.md)). Keep a new rare case out of
`SKILL.md` too, in a file of its own that a step points to.

The board is shared by all the repositories, so an issue on it may belong to another repository than the worktree, as
when JetBrains Air made the worktree from the project the session was started from. Before it changes anything, and
after checking that it runs in a worktree, the agent checks that the issue you named belongs to the worktree's
repository. If it doesn't, it tells you so and offers to move the issue to the worktree's repository, as for an issue
about the `/fix` skill opened in another repository. It warns that GitHub drops the labels and milestone the worktree's
repository doesn't have, and that work may have started in the issue's repository if it is assigned to someone else or
has linked pull requests. If you decline, it stops, and you start it in a worktree of the issue's repository. A bare
number, `N` or `#N`, means an issue of the worktree's repository, as GitHub reads it: name the repository, as in
`backend#N`, for an issue of another one.

A worktree made from an old commit has an old copy of the skill. So the agent first fetches `main` and, if it has
commits to the skill that the worktree doesn't and the skill there differs from the worktree's, follows the skill as it
is on `main`, as `/release` does too. Both conditions are needed: after a squash merge, the commit on `main` is never in
the history of the branch it came from, although the skill is the same, and a branch that changes the skill itself
differs from `main` without being behind it. The agent then:

1. Assigns the issue to you (the user `gh` is logged in as) and moves it to In Progress on the board. If someone else,
   such as another agent's account, is already assigned, it asks you first. Without write access to the repository it
   skips this step, and you work from a fork instead. Where the editor has a tool for it, it also names its
   session `N - <issue title>`, so you can tell the sessions apart in the editor's list of agent sessions, or tells you
   why it couldn't.
2. Names the worktree's branch `issue-N-<slug>` and bases it on `main`, if the branch has no commits or changes yet. If
   the issue was worked on before, in another worktree, on a branch or in a pull request, it shows you what it found and
   asks once whether to continue that work, start over or stop, since it may belong to another agent still working on
   the issue. To continue, it moves the earlier branch and its uncommitted changes into the worktree it runs in,
   removing the earlier worktree, and picks up what is left, review comments included. To start over, it begins again
   from `main` on a new branch and closes the earlier pull request once the new one is open.
3. Presents its plan. If the task is large or the plan is not obvious, it waits for you to confirm or correct the plan
   before starting the work; a trivial fix goes ahead right away.
4. Makes the change and runs the tests of the affected modules, checks it against the repository's architecture rules,
   where it has some, asking you first if it can't keep to them, and updates the documentation to match.
5. Merges or rebases what has landed on main, pushes the branch and opens a pull request that closes the issue. In a
   repository that publishes a library, it decides whether the change is breaking, that is whether a repository that
   uses the library has to change to take it. If it is, it puts `!` in the title and adds a section `## How to adapt`
   to the description, which the [release](#releasing) relies on. It lays the description out for the release notes
   (see [The description of a change](#the-description-of-a-change)). A reviewer can still change the title and the
   description before merging, but not after.

The agent tells you the worktree's path when it presents its plan and again with the pull request, so you can open
it in your editor; `git worktree list` lists them all. The worktree stays in place for review changes. Remove it once
the pull request is merged.

The skill runs commands that change things, such as `git push` and `gh pr create`. Each repository's settings for the
agents, `.claude/settings.json` and `.vibe/config.toml`, allow these without asking, as this repository's do. Vibe asks
for any command that uses shell variables or command substitution (`$(...)`), which is why the skill passes values
between commands literally.

## Releasing

A repository that publishes a library to GitHub Packages, such as `backend`, `transport-kafka` and `deploy-azure`,
releases it with the reusable workflow [release.yml](.github/workflows/release.yml), in batches rather than one release
per pull request: on a schedule, by hand from the Actions tab, or with [`/release`](#the-release-skill). The poms on
`main` keep the version `0-SNAPSHOT`, and a release takes its version from its tag only, so there is no version to raise
on `main` afterwards. The repository calls the workflow from a workflow of its own, `.github/workflows/release.yml`:

```yaml
name: Release

on:
  workflow_dispatch:
    inputs:
      version:
        description: The version to release, such as 0.7.0, or empty for the one the commits call for
        default: ''
      dry-run:
        description: Only show what would be released
        type: boolean
        default: false
  schedule:
    - cron: '0 6 * * 1'

jobs:
  release:
    uses: the-backend-project/agents/.github/workflows/release.yml@main
    permissions:
      contents: read
      packages: read
      pull-requests: read
      checks: read
      statuses: read
      actions: read
    with:
      version: ${{ inputs.version }}
      dry-run: ${{ inputs.dry-run || false }}
    secrets: inherit
```

The workflow runs [bin/release.py](bin/release.py), which you can also run yourself with `--dry-run` to see what a
release would do. It:

1. Reads the commits from the last release, the highest version among the releases, to the last commit of `main`,
   from a clone of the repository: their titles, their bodies, which are the descriptions of their pull requests (see
   [The description of a change](#the-description-of-a-change)), and the paths they change. It stops, releasing
   nothing, if there is none. Commits of the [sync of the shared files](#shared-conventions-and-skills) don't count,
   told apart by their title. So a scheduled run makes a release only when there is something to release.
2. Checks that the required checks of the pull request that made the last commit of `main` passed, and that no run on
   that commit failed, waiting for those still going.
3. Chooses the version from the commits: below 1.0.0 the next minor version if one of the commits since the last
   release marks a breaking change, with `!` after the type or scope of its title, as in `feat(api)!:`, or a footer
   `BREAKING CHANGE:`, and the next patch version otherwise. From 1.0.0 it is the next major or the next minor version,
   and with no release yet `0.1.0`. The input `version` overrides it. It warns of the commits that change a `pom.xml`
   without being marked breaking, since removing a version that a parent manages, for example, can break the build of
   a repository that uses the library.
4. Writes the notes from the commits, the breaking changes first, each with its title, its text and its section
   `## How to adapt`, then the other changes, and creates an annotated tag on that commit with them, and the release
   of the tag with the same notes.
5. Waits for the repository's own `maven-deploy.yml`, which the release starts, to publish the package, with
   [publish.yml](#publishing-a-release). It stops there if publishing fails.
6. Opens a pull request in each repository of the organization whose poms use what the release publishes, as parent,
   dependency, plugin or extension, from a branch such as `raise-backend-to-0.7.0`. It raises the version where the
   repository pins it, such as the property `backend.version` and the version of the parent `backend-parent`, and
   records the checksums in `.mvn/checksums/checksums.sha256` as the repository's `CONTRIBUTING.md` describes: it
   removes the lines of the library at the old version, runs
   `mvn verify -DskipTests -Daether.artifactResolver.postProcessor.trustedChecksums.record=true`, which records what
   Maven resolves now, including the versions that a new parent manages, and sorts the file with `LC_ALL=C sort`. The
   description says what the repository uses, and for a release with breaking changes quotes their sections
   `## How to adapt`, and names the commits that change poms without being marked breaking. Where the repository has to
   change its code, Maven fails, which the description shows, and so do the pull request's checks: adapt the code on
   the branch, record the checksums again, and push. Otherwise the pull request can be merged as it is. It isn't added
   to the board.

   Where the pull request of an earlier release is still open, the release updates it instead: it merges `main` into
   its branch, raises it to the new version, records again, pushes without force, retitles the pull request and says in
   a comment that the new version supersedes the old one. It closes the issues that releases opened in the repository
   before they opened pull requests. It can't see a repository that relies on the library's conventions without a
   Maven dependency, such as deploy-azure on `backend`'s
   [Deploying the applications](https://the-backend-project.github.io/backend/deployment/).

A release created with the job's own token wouldn't start `maven-deploy.yml`, and that token can't push to the other
repositories, nor open pull requests there whose checks start. So the tag, the release and the pull requests are made
with a token of the [GitHub App of the sync](#the-github-app-of-the-sync), which needs the permissions Contents, Pull
requests and Issues for it, Issues to close the issues of earlier releases. Maven reads the packages in GitHub Packages
with the job's own token, as a token of a GitHub App can't read a Maven package there, so the calling workflow grants
`packages: read`: without it the workflow doesn't start. The calling repository needs the App's client id as the
variable `SYNC_APP_CLIENT_ID` and its private key as the secret `SYNC_APP_PRIVATE_KEY`, best set once for the
organization. One release of a repository runs at a time. An owner of the organization sets them, with a private key
generated for the purpose in the App's settings, and the repositories that release named:

```shell
repos=backend,transport-kafka,deploy-azure
gh variable set SYNC_APP_CLIENT_ID --org the-backend-project --visibility selected --repos "$repos" --body <client-id>
gh secret set SYNC_APP_PRIVATE_KEY --org the-backend-project --visibility selected --repos "$repos" < <private-key.pem>
```

### The description of a change

The pull requests are squash-merged with their titles as the commits' titles and their descriptions as the commits'
bodies (see [Repository settings and rulesets](#repository-settings-and-rulesets)), so a commit on `main` says what the
change does, whether it is breaking and how to adapt to it. A release takes its version and its notes from the Git
history alone, as [bin/releasing.py](bin/releasing.py), which `bin/release.py` and `bin/release-app.py` share, reads it.
The shared part of [AGENTS.md](AGENTS.md) and [`/fix`](#the-fix-skill) lay a description out in this order:

1. What changed and why, for someone who uses the library or the app, with no heading: the text of the notes.
2. `## How to adapt`, for a breaking change: what a repository that uses it has to change.
3. What only a reviewer needs, such as which documentation was updated, under `## Review`.
4. `Closes #N` and the other trailers, such as the `Co-authored-by` that GitHub adds.

The notes of a release list the breaking changes first, each with its title, the text before its first heading and its
section `## How to adapt`, then the other changes, each with its title and text. They leave out every other section,
the trailers and the commits of the sync of the shared files. Make the description final before turning on
auto-merge, as the commit may get the description of that moment. A commit on `main` can't be changed, so a breaking
change merged without `!` is released with the version it calls for given by hand.

The commits merged before the descriptions became their bodies have none, so the notes give only their titles, and
the `!` of their titles marks the breaking ones. The first release after the switch takes its version from the titles,
or from the version given by hand, as `/release` asks.

### The `/release` skill

The skill [`/release`](.agents/skills/release) starts the workflow of the repository it runs in: run `/release V`, or
`/release` to take the version the commits call for. It needs write access to the repository. The agent then:

1. Checks that the repository has the workflow, and that the pull requests or issues you named are merged.
2. Starts a dry run, which creates nothing, and waits for it.
3. Reads the commits of the dry run that aren't marked breaking, and judges by the definition `/fix` uses whether they
   are, since the commits alone decide the version.
4. Shows you the version, the commit, the breaking changes, the commits that look breaking without being marked so, the
   notes and the pull requests it would open, and waits for you to confirm, or to give another version and start over
   with a new dry run, as a commit on `main` can't be changed to mark it breaking. A published version can't be
   replaced, which is why it waits for you here. Then it starts the workflow with that version, and waits for the
   release and the package.
5. Reports the release, the package and the pull requests, or why the run failed.

Like `/fix`, it first checks whether `main` has changes to the skill that the worktree it runs in doesn't have, as in a
worktree made from an old commit, and if so follows the skill as it is on `main`.

Outside a sandbox, the agent asks for your approval of `gh workflow run`, which this repository's
`.claude/settings.json` and `.vibe/config.toml` leave out of the commands allowed without asking, as it starts the
release as well as the dry run. Read what each prompt is for rather than approving them all. In a
[sandbox](#what-the-agents-can-do-in-the-sandbox), where neither agent asks before it runs a command, the skill's own
stop after the dry run is all that guards it.

## Shared conventions and skills

An agent reads only the `AGENTS.md` and the skills of the repository it works in. So each repository has a copy of
the shared ones, made with [bin/sync-shared-files.sh](bin/sync-shared-files.sh):

- The skills in [.agents/skills](.agents/skills), which Claude Code finds through the symbolic link `.claude/skills`.
- The part of [AGENTS.md](AGENTS.md) between the lines `<!-- BEGIN shared conventions ... -->` and
  `<!-- END shared conventions -->`: the Git and GitHub conventions and the rules for skills. The rest of a
  repository's `AGENTS.md` is its own, such as how to build and test it.
- The scripts that start the test databases for the tests, PostgreSQL and SQL Server, in the repository's own Docker,
  and the SQL that sets them up: [bin/start-postgres.sh](bin/start-postgres.sh),
  [bin/start-mssql.sh](bin/start-mssql.sh), the functions they share in [test/database.sh](test/database.sh),
  [test/postgres/init.sql](test/postgres/init.sql), and [test/mssql/init-server.sql](test/mssql/init-server.sql) and
  [init-database.sql](test/mssql/init-database.sql). Every repository that uses the shared files gets all of them,
  also one that uses only one of the databases or neither, so that the list of shared files is the same everywhere,
  and a repository can start using a database without a change here. Shared, they pin the images of the databases in
  one place, which the [Java kit's cache](#the-cache-of-the-test-databases-images) takes them from.

Change the shared files here. Once the change is on `main`, the workflow
[Sync the shared files](.github/workflows/sync-shared-files.yml) brings it into the other repositories, with
[bin/open-sync-pull-requests.sh](bin/open-sync-pull-requests.sh): in each repository that uses the shared files, which
it finds by their workflow `check-shared-files.yml` (see below), it runs `bin/sync-shared-files.sh` and, if anything
changed, pushes the branch `sync-shared-files` and opens a pull request from it, or updates the one that is open. The
pull request lists the commits of this repository that it brings, and merges itself, with auto-merge, once it is
approved, as the rulesets of `main` require. It is approved by a person, since conventions change what the agents do.
The branch isn't force-pushed: when it is there already, `main` is merged into it. When the copies on `main` are the
same as here again, such as after a sync by hand, the open pull request is closed. The workflow can be run by hand
too, for all repositories or those named.

Run the script yourself, with your own `gh` login, to sync without waiting for the workflow, or to set up a
repository that doesn't use the shared files yet, such as a new one:

```shell
cd ~/repos/agents
git pull
bin/sync-shared-files.sh ~/repos/worktrees/<repository>-<branch>
```

It sets up a repository by adding what is missing:

- `AGENTS.md`, or, in an `AGENTS.md` without the marker lines, the shared part at its end. Remove any older copy of the
  conventions above it, and add what only the repository needs, such as how to build and test it.
- `CLAUDE.md` with `@AGENTS.md`, through which Claude Code reads `AGENTS.md`.
- The symbolic link `.claude/skills` to `.agents/skills`.
- The workflow below.

The workflow [check-shared-files](.github/workflows/check-shared-files.yml) compares the copies with `main` of this
repository and fails where they differ, or where `CLAUDE.md` or `.claude/skills` is missing, with an annotation that
points to the open pull request from `sync-shared-files`. Each repository runs it on its pull requests, from a workflow
of its own, `.github/workflows/check-shared-files.yml`:

```yaml
name: Check the shared files

on:
  pull_request:
    branches: [ "main" ]

jobs:
  shared-files:
    uses: the-backend-project/agents/.github/workflows/check-shared-files.yml@main
```

Until the sync pull request is merged, the check fails in the other pull requests of the repository, which is why it
isn't a required check: approve the sync, then update their branches. Copies, rather than a kit that installs the
conventions and skills as the agents' user-level instructions, work outside a sandbox too, with both agents, and keep
the conventions with the code they apply to, so that a pull request changes both together.

### The GitHub App of the sync

The job's own token, `GITHUB_TOKEN`, can't push to other repositories, and the checks of a pull request it opens don't
start. So the workflow Sync the shared files works with a token of a GitHub App of the organization, as do the
workflows that [release a library](#releasing) and [release an app](#deploying-each-merged-pull-request), which isn't tied
to a person and expires after an hour. An owner of the organization sets it up once, on their own computer, since two
of the steps are in the browser. GitHub has no command that creates an App, so the first step goes through its
[manifest flow](https://docs.github.com/en/apps/sharing-github-apps/registering-a-github-app-from-a-manifest): a page
that posts the App's settings to GitHub, where you confirm them.

1. Create the App. The manifest gives it no webhook, keeps it private to the organization, and gives it the repository
   permissions Contents, Pull requests and Issues, all Read and write. Contents and Pull requests let the sync and the
   release workflow push branches and open pull requests, and the release workflow create releases. Issues lets that
   workflow close the issues that releases opened before they opened pull requests. It needs no other permission: the
   workflow syncs only repositories that have `check-shared-files.yml` already, and so doesn't change their workflows.
   For an App created before the release workflow, add Issues in its settings, under Permissions and events, and
   accept the new permissions for its installation. Organization projects, which the release workflow needed when it
   opened issues and added them to the board, can be removed there.

    ```shell
    cat > /tmp/sync-app.html <<'EOF'
    <form id="f" method="post" action="https://github.com/organizations/the-backend-project/settings/apps/new?state=sync">
    <input type="hidden" name="manifest" value='{
      "name": "the-backend-project-sync",
      "url": "https://github.com/the-backend-project/agents#the-github-app-of-the-sync",
      "hook_attributes": {"url": "https://github.com/the-backend-project/agents", "active": false},
      "redirect_url": "https://github.com/the-backend-project/agents",
      "public": false,
      "default_permissions": {"contents": "write", "pull_requests": "write", "issues": "write"},
      "default_events": []
    }'>
    </form>
    <script>document.getElementById("f").submit()</script>
    EOF
    open /tmp/sync-app.html
    ```

   Click Create GitHub App. GitHub then sends the browser to
   `https://github.com/the-backend-project/agents?code=<code>&state=sync`: copy the code, which expires after an hour.
   If the name is taken, choose another in the manifest.

2. Store the App's client id in the variable `SYNC_APP_CLIENT_ID` and its private key in the secret
   `SYNC_APP_PRIVATE_KEY` of this repository, then install the App, with the code in place of `<code>`:

    ```shell
    umask 077
    gh api -X POST app-manifests/<code>/conversions > ~/sync-app.json
    gh variable set SYNC_APP_CLIENT_ID --repo the-backend-project/agents --body "$(jq -r .client_id ~/sync-app.json)"
    jq -r .pem ~/sync-app.json | gh secret set SYNC_APP_PRIVATE_KEY --repo the-backend-project/agents
    open "https://github.com/apps/$(jq -r .slug ~/sync-app.json)/installations/new"
    rm ~/sync-app.json
    ```

   The answer holds the private key and the App's client secret, so the file is readable only by you and removed at
   the end. In the page that opens, install the App on the-backend-project for all repositories, so that a new
   repository is synced too.

3. Run the workflow once, to check that it works:

    ```shell
    gh workflow run sync-shared-files.yml --repo the-backend-project/agents
    gh run watch --repo the-backend-project/agents
    ```

The App's commits and pull requests are made as its bot account, `<app>[bot]`.

## Worktrees

To work on several issues at the same time, each agent needs its own copy of the code, on its own branch, and none of
them should touch the main checkout, where you may have work in progress. A
[Git worktree](https://git-scm.com/docs/git-worktree) gives each one that: another working directory with a branch
checked out, which shares the main checkout's repository. You create a worktree for the issue and start the agent in
it. Started in the main checkout, `/fix` stops and asks you to start it in a worktree. Started in a
worktree of another repository than the issue's, `/fix` offers to move the issue there if you can write to it, or
stops (see [The `/fix` skill](#the-fix-skill)).

Keep the worktrees in a directory outside the main checkout. One directory can hold the worktrees of several
repositories, as long as a worktree's name says which repository it belongs to.

**JetBrains Air:** in a new session, before the first prompt, open the menu above the prompt that says "Local", and
choose "New Local Worktree":

![The menu above Air's prompt, with "New Local Worktree" chosen](screenshots/air-new-local-worktree.png)

Air creates the worktree in its own worktree directory, `~/.air/worktrees` by default, and starts the session in it.
The agent names its branch after the issue. Air makes the worktree from the project the session belongs to, before it
sees the prompt, so start the session from a checkout of the issue's repository.

**Terminal:** create the worktree from the main checkout, in a directory for worktrees next to it, and start the agent
in it:

```shell
cd ~/repos/<repository>
git fetch origin
git worktree add --no-track -b issue-N-<slug> ../worktrees/<repository>-issue-N-<slug> origin/main
cd ../worktrees/<repository>-issue-N-<slug>
claude    # or vibe
```

Remove it with `git worktree remove ../worktrees/<repository>-issue-N-<slug>` and `git branch -D issue-N-<slug>`, from
the main checkout, once the pull request is merged.

The worktrees don't belong inside the main checkout, not even in an ignored directory such as `.worktrees`:

- IntelliJ IDEA's MCP tools (see [IntelliJ's tools in the sandbox](#intellijs-tools-in-the-sandbox)) only work on
  projects open in the IDE, and send a call to the open project that contains the path. A worktree under the main
  checkout gets answers from the main checkout, without a word, such as searches that miss classes only the branch has.
  Outside it, the tools fail with "Unable to determine the target project", which is better than a wrong answer. They
  work in a worktree only once it is open as a project of its own, which isn't done for the worktrees the agents work
  in, so the agent doesn't rely on them for the worktree's code.
- Everything that walks the main checkout also sees a copy of the code for every worktree in it: `grep -r` and `find`,
  the IDE's index and searches, and `git status`, unless each is told to leave the directory out, with `.gitignore`,
  by excluding it in the IDE, and so on.
- Git itself puts worktrees next to the main worktree, not in it: the examples of
  [git worktree](https://git-scm.com/docs/git-worktree) create them with `git worktree add ../hotfix` and `../temp`.

Claude Code and Mistral Vibe ask before they edit files outside the directory they were started in. Started in the
worktree, they don't ask for its files. If you start one elsewhere on the host, add the worktree directory to your own
settings, e.g. `permissions.additionalDirectories` in `~/.claude/settings.json`, since its path differs between
machines. In the sandbox, the agents don't ask.

## Working on a group of repositories

An agent can work on several repositories, and clone a repository it creates. In a [sandbox](#sandboxing) it can do
that only for the repositories in the directories the sandbox mounts, which are fixed when the sandbox is created. So
put the main checkouts of the repositories the agents work on, and their worktrees, in one directory, such as
`~/repos`, and mount that:

```text
~/repos/
├── <repository>/                        # a main checkout
├── <another>/                           # another main checkout
└── worktrees/                           # the worktrees of both
    ├── <repository>-issue-N-<slug>/
    └── <another>-issue-M-<slug>/
```

- A worktree's `.git` file holds the path of its main checkout's `.git`, and the main checkout's `.git` holds the path
  of each of its worktrees. The sandbox mounts directories at the same paths as on the host, so the paths resolve there
  only if the main checkout and its worktrees are all mounted. With one directory for both, they are.
- A repository added later, cloned by you or by the agent, is in the sandbox as soon as it is in the directory, with
  no need to create the sandbox again.
- Worktrees can be in another directory, such as one where an editor creates them, if the sandbox mounts that as
  well (see [Creating the sandbox](#creating-the-sandbox)).
- Everything in the directory is visible to the agent, and can be changed by it, also in repositories you give it no
  issues of: every checkout and worktree, with its unpushed branches and its untracked and ignored files, such as an
  `.env` or the IDE's settings. Keep secrets, and repositories the agents shouldn't see, out of the directory.

How much an agent can do in a repository depends on what the repository has:

- In any Git repository in the directory, the agent can read and change the code and commit. It can push and open pull
  requests where its GitHub account has access.
- It can build and test the code only with the tools the sandbox has, and the hosts it may reach. The base kit has
  neither: each toolchain needs a kit that adds it and allows its package registry, such as the
  [Java kit](#the-java-kit), or the [web kit](#letting-the-sandbox-reach-the-web).
- An `AGENTS.md` tells the agent the repository's conventions, and how to build and test it.
- [`/fix`](#the-fix-skill) works in a repository that has the skill and belongs to the organization, whose board it
  uses. It skips the steps for what the repository doesn't have, such as architecture rules, a documentation site or an
  issue for dependency updates. [`/release`](#the-release-skill) works in a repository of the organization that has the
  skill and [releases](#releasing) with the workflow `release.yml`, and stops in one that doesn't.

## Sandboxing

Claude Code and Mistral Vibe are given lists of allowed commands in each repository's settings. These lists are a
convenience, not a boundary: an allowed build tool runs whatever the build runs, and Vibe matches commands by their
beginning only. To limit what an agent can do, run it in a [Docker Sandbox](https://docs.docker.com/ai/sandboxes/), a
microVM of its own that can write only to the directories it is given and reach only the hosts that are allowed.

What goes into a sandbox is described by [kits](https://docs.docker.com/ai/sandboxes/customize/): packages of software
and configuration, such as the network rules, described in a YAML file. A sandbox is created from the kit of its agent,
and further kits can be added to it. Claude Code's sandboxes are created from Docker's kit, `claude`, and Vibe's from
[docker-sbx/vibe](docker-sbx/vibe), which is Docker's `sbx/vibe` with a newer Vibe: Docker pins the release of Vibe
in `sbx/vibe` and moves it by hand, and it was at 2.25.5 when Vibe was at 3.2.9. Our kit pins the release too, in
the default of its arg `version`, which a pull request moves to the latest on
[PyPI](https://pypi.org/project/mistral-vibe/). Both agents run the same way here, with these kits:

- [docker-sbx/base](docker-sbx/base), in every sandbox, allows GitHub, which `git`, `gh` and the skills need,
  and, while the sandbox is installed, the package sources of the agents' images, for the install hooks of the other
  kits. It makes auto mode Claude Code's default, see
  [What the agents can do in the sandbox](#what-the-agents-can-do-in-the-sandbox). It also keeps Claude Code from
  adding a `Co-Authored-By` trailer to commit messages, and git from committing before its user is set (see
  [Setting up the sandboxes](#setting-up-the-sandboxes)), as either would put a `Co-authored-by` trailer in
  the commit on `main` when the pull request is squash-merged.
- The kit of the toolchain of the repositories whose code the agent builds and tests, with the hosts their builds
  need, such as [docker-sbx/java](docker-sbx/java), with the JDK, Maven, and the registries of the images of the test
  databases, which run in the sandbox's own Docker (see [The Java kit](#the-java-kit)).
- [docker-sbx/github-packages](docker-sbx/github-packages), for the repositories that read the backend's libraries
  from GitHub Packages, such as `transport-kafka`, see [Reading from GitHub Packages](#reading-from-github-packages).
- [docker-sbx/intellij-mcp](docker-sbx/intellij-mcp), [docker-sbx/web](docker-sbx/web),
  [docker-sbx/vibe-local-model](docker-sbx/vibe-local-model) and
  [docker-sbx/claude-local-model](docker-sbx/claude-local-model), when you want them, as described below.

Each agent's own kit allows its own API.

## Initial setup

Docker Sandboxes run on macOS 14 or later on Apple silicon, Windows 11 and Ubuntu 24.04 or later, and need neither
Docker Desktop nor Docker Engine. Once per machine:

1. Install `sbx` and sign in with a Docker account, see
   [Install Docker Sandboxes](https://docs.docker.com/ai/sandboxes/install/) (on macOS: `brew trust docker/tap`,
   `brew install docker/tap/sbx`, `sbx login`). Local sandboxes are free, also for commercial work, but every sandbox
   needs a signed-in Docker account: Docker ties each sandbox to a person, which its paid organization governance
   builds on, and the sign-in authenticates the pulls of the agents' images from Docker Hub (see
   [Why do I need to sign in?](https://docs.docker.com/ai/sandboxes/faq/)). The CLI sends Docker which commands you
   run, whether they succeeded, how long they took and your Docker username, but not your prompts or code. Turn that
   off with `sbx settings set telemetry.disabled true` and `sbx daemon restart`.
2. Block every host that isn't allowed, and allow kits from the repositories of the organization:

    ```shell
    sbx policy init deny-all
    sbx settings set kit.allowedSources '["docker.io/","dhi.io/","git+https://github.com/the-backend-project/"]'
    ```

## Creating the sandbox

Create a sandbox for each agent, in one of the two ways below: for the agent's terminal UI only, or also for an editor
that talks to agents over ACP.

> [!NOTE]
> Either way the sandbox mounts these directories, at the same paths as on the host:
>
> - The directory with the main checkouts of the repositories and their worktrees, e.g. `~/repos`, laid out as in
>   [Working on a group of repositories](#working-on-a-group-of-repositories).
> - [With ACP](#with-acp), the directory where the editor creates its worktrees, if that is elsewhere, as the
>   editor starts its sessions there.
>
> Everything in these directories is visible to the agent, and can be changed by it. With the
> [web kit](#letting-the-sandbox-reach-the-web), the agent can send all of that to the web too.
>
> A sandbox's workspaces, kits and memory are fixed when it is created: `sbx kit add`, which added a kit to an existing
> sandbox, is deprecated since sbx 0.56, and refuses kits that declare a credential. To change them, remove the sandbox
> with `sbx rm`, create it again, with the kits it had, such as [intellij-mcp](#intellijs-tools-in-the-sandbox) and
> [web](#letting-the-sandbox-reach-the-web), and [set it up](#setting-up-the-sandboxes) again, with its secrets and git
> user. Approve again the credentials that kits such as [github-packages](#reading-from-github-packages) ask for. It
> starts with empty caches, such as Maven's repository, but for the volumes of kits, such as the
> [cache of the test databases' images](#the-cache-of-the-test-databases-images), which come back.

Set the directory and the kits for the commands below, with your own path and the kits of the repositories you work
on, here `backend`'s. The directory is created if it doesn't exist. `backend`'s test databases need the sandbox to
have 4K memory pages, which `--page-size 4k` gives it on Apple silicon, from sbx 0.55 (see
[The test databases](https://the-backend-project.github.io/backend/coding-agents/#the-test-databases)). The page size is
fixed when the sandbox is created, like its workspaces.

Set the sandbox's memory too, with `--memory`, which is also fixed when the sandbox is created. Without it a sandbox
gets half of the host's memory, at most 32 GiB, such as 17.5 GiB on a Mac with 36 GB. Everything in the sandbox
shares it, the containers of its own Docker daemon included, and half is too little to build a native image next to
the services of the tests: `native-image` alone needs up to 13.4 GiB, SQL Server about 2 GiB, and Kafka, Maven and
the test JVMs a few GiB more. With too little, the build fails with `cannot allocate memory`, or the test services
stop and the tests fail as if the change had broken them. 24 GiB is enough for both. `sbx` warns when a sandbox gets
more than three quarters of the host's memory, and sandboxes running at the same time share the host's, so on a
smaller host give less, and don't run native builds in both sandboxes at once. The sandbox takes all the host's CPUs,
at most 16 on Linux arm64, unless `--cpus` says otherwise.

```shell
repos=~/repos              # the main checkouts and their worktrees
memory=24g                 # the sandbox's memory
base='git+https://github.com/the-backend-project/agents.git#ref=main&dir=docker-sbx/base'
vibe='git+https://github.com/the-backend-project/agents.git#ref=main&dir=docker-sbx/vibe'
java='git+https://github.com/the-backend-project/agents.git#ref=main&dir=docker-sbx/java'
mkdir -p "$repos"
```

The kits are taken from `main` on GitHub rather than from a checkout, which the agent can change. A local path such as
`./docker-sbx/base` works too, e.g. to try a change to a kit, but then an agent in an earlier sandbox could have
changed it.

### Without ACP

For the agents' terminal UIs, which you start with `sbx run`, each sandbox needs only the base kit and the kits of the
repositories:

**Claude Code:**

```shell
sbx create --name backend-claude --page-size 4k --memory "$memory" --kit "$base" --kit "$java" claude "$repos"
```

**Mistral Vibe:**

```shell
sbx create --name backend-vibe --page-size 4k --memory "$memory" --kit "$base" --kit "$java" "$vibe" "$repos"
```

### With ACP

To use an agent in the sandbox from an editor that talks to agents over the
[Agent Client Protocol](https://agentclientprotocol.com), the editor starts the agent's ACP server in the sandbox with
`sbx exec -i`. Claude Code has a kit that adds its server, and Vibe's kit has it already. Create the sandbox with the
kits above and Claude Code's ACP kit, and mount the directory where the editor creates its worktrees as well, if it
isn't in `repos` (see [Worktrees](#worktrees)): the editor starts its sessions there, and the agent refuses to start in
a directory the sandbox doesn't have, with the error `cwd does not exist on the machine running the agent`.

```shell
editor_worktrees=<the editor's worktree directory>
mkdir -p "$editor_worktrees"
```

**Claude Code:** Docker's [`sbx/claude-acp`](https://hub.docker.com/r/sbx/claude-acp) adds Claude Code's adapter,
`claude-agent-acp`, and Node.js to run it. The adapter runs the sandbox's own `claude`, so ACP sessions have the same
version of Claude Code as the terminal UI. Don't pin a version: without a tag, `sbx` takes the latest, and Docker
publishes a release for each release of the adapter.

```shell
sbx create --name backend-claude --page-size 4k --memory "$memory" --kit "$base" --kit "$java" --kit sbx/claude-acp claude "$repos" "$editor_worktrees"
```

**Mistral Vibe:** the Vibe kit's release has Vibe's server, `vibe-acp`, next to the terminal UI, so the sandbox
needs no kit more, only the editor's worktree directory. The kit makes `auto-approve` Vibe's default agent, also for
`vibe-acp`, which has no option for it. Vibe reads a project's skills, its `.vibe/config.toml`, with the commands it
runs without asking, and its hooks only in a folder it trusts. The terminal UI trusts the folder it starts in, but
`vibe-acp` has no option for that either, so the kit trusts the directories given to `sbx create`, `repos` and the
editor's worktree directory, at every start, in `~/.vibe/trusted_folders.toml`. A worktree the editor creates
in them later is trusted with them. Without that, a session the editor starts has none of the repository's skills,
and `/fix` is unknown.

```shell
sbx create --name backend-vibe --page-size 4k --memory "$memory" --kit "$base" --kit "$java" "$vibe" "$repos" "$editor_worktrees"
```

The terminal UI works in these sandboxes too. To give a sandbox created without ACP its ACP kit or directory, remove it
with `sbx rm` and create it again as above (see the note in [Creating the sandbox](#creating-the-sandbox)).

## Setting up the sandboxes

Give each sandbox the GitHub token of the account its agent works as. The sandbox's proxy adds the token to requests to
GitHub, so `git` and `gh` work in the sandbox, but the token itself never enters it and your own login stays out of
reach. `--command` takes a command run on the host that prints the token, for example from a `gh` login of the agent's
account in a configuration directory of its own:

```shell
sbx secret set github --sandbox backend-claude --command 'GH_CONFIG_DIR=$HOME/.config/gh-claude gh auth token'
sbx secret set github --sandbox backend-vibe --command 'GH_CONFIG_DIR=$HOME/.config/gh-vibe gh auth token'
```

An agent works on every repository of the organization and can create new ones, so its token is for all of them: the
classic token of a `gh` login, which has the scopes `repo`, `workflow` and `project`, and `read:packages` for
[GitHub Packages](#reading-from-github-packages), or a fine-grained token with the
organization as resource owner, "All repositories", and Administration write besides what the `/fix` skill needs. The
token doesn't keep the agent from changing the rules of `main`; its role does. The agent's account is a member of the
organization with Write on every repository, which lets it push branches and open pull requests, but not change a
repository's rulesets or settings, nor delete or transfer a repository or change its visibility. Only a repository the
agent created itself is its own until an owner takes it over, see
[Repositories the agents create](#repositories-the-agents-create).

Each agent also needs access to its model:

**Claude Code:** with a Claude subscription, run `/login` in Claude Code the first time it starts in the sandbox, in
the terminal UI with `sbx run --name backend-claude`, also if you'll use it over ACP. The sign-in is done on the host,
and the sandbox doesn't get the token. With an API key instead:

```shell
sbx secret set anthropic --sandbox backend-claude
```

**Mistral Vibe:** create a key under Code > Vibe CLI in the [Mistral console](https://console.mistral.ai), which uses
your Mistral plan before any pay-as-you-go charges, and give it to the sandbox. Vibe's sign-in in the browser isn't used
in the sandbox.

```shell
sbx secret set mistral --sandbox backend-vibe
```

The commits are made as the user git is configured with in the sandbox, which starts out without one. The base kit
makes git refuse to commit until it is set, rather than make up an author, such as `agent@<hostname>`, which GitHub would
name in a `Co-authored-by` trailer when the pull request is squash-merged. Set the agent's account once, in each
sandbox, here Claude Code's:

```shell
sbx exec backend-claude git config --global user.name <account>
sbx exec backend-claude git config --global user.email <id>+<account>@users.noreply.github.com
```

## The Java kit

The kit [docker-sbx/java](docker-sbx/java) is for the repositories written in Java, such as `backend`,
`identity-provider` and `ncpeh-demo`. It adds the JDK (Temurin, as in CI) and Maven to the agent's image, Graphviz, and
the headless Chromium of [Playwright](https://playwright.dev/python/) in `/opt/playwright`, with which `backend`'s
`bin/render-diagram.sh` renders the diagrams of its docs, Mermaid and Graphviz, to PNG files for the agent to look at.
It imports the CA of the sandbox's proxy into Java's trust store, and allows the hosts that building and testing the
repositories needs: Maven Central, PyPI (for the docs), unpkg.com (for Mermaid, which the docs load from there) and the
registries of the test databases' images, Docker Hub and Microsoft's, which the repositories' `bin/start-postgres.sh`
and `bin/start-mssql.sh` pull from to run them in the sandbox's own Docker. While the sandbox is installed, it allows
PyPI and Playwright's CDN as well. It goes with the [base kit](docker-sbx/base), which allows GitHub and the package
sources that its install hooks use.

The kit pins the version of Playwright that `backend`'s `bin/render-diagram.sh` pins too, for where it installs
Playwright itself, outside the sandbox. Move both together: with another version in `/opt/playwright`, the script uses
that one, and warns. The kit is used only by its URL, as in [Creating the sandbox](#creating-the-sandbox), and not
copied into the repositories, as no repository's CI uses it.

What the kit lets an agent do with the test databases, and the page size they need, is described in
[Working with coding agents](https://the-backend-project.github.io/backend/coding-agents/) of `backend`.

### The cache of the test databases' images

A sandbox's own Docker keeps its images only as long as the sandbox: they are deleted with it, and a recreated sandbox
would pull them again, which through the sandbox's proxy takes long (the image of Azure SQL is 2.8 GB unpacked). The
kit keeps them in a [volume](https://docs.docker.com/sandboxes-cli/use-kits/#keep-kit-data-when-recreating-a-sandbox)
of 2 GB at `/var/cache/test-images`, which outlives the sandbox and comes back when a sandbox of the same name is
created. At every start, in the background, a hook loads from it each image that Docker doesn't have, and pulls each
image it doesn't hold yet and saves it there, which takes about 750 MB for both. It logs to
`/var/log/test-images.log`. A database started before the hook is done may still pull its image.

The hook doesn't keep the sandbox running: a sandbox stops once no session is attached to it, and the hook stops with
it, also in the middle of a pull, which for the image of Azure SQL can take the better part of an hour. The next start
logs where the last one was stopped, as `the last start was stopped while pulling …`, and goes on from there, as the
layers pulled so far stay in the sandbox's Docker until the sandbox is removed. So the first fill of the cache may take
a few sessions. To have it done in one, keep a session open until the log says `done`, or start the databases, whose
images the hook then saves at the next start.

The images are those that [bin/start-postgres.sh](bin/start-postgres.sh) and [bin/start-mssql.sh](bin/start-mssql.sh)
pin, by tag and digest, the only place they are pinned. Each prints its image when run with the argument `image`, as
in `bin/start-mssql.sh image`, without starting anything. The hook fetches both scripts from `main` of this repository,
like the kit itself, through GitHub's API, and runs them with `image`, as the user `nobody`. It doesn't use the
scripts of the sandbox's workspace, which may hold several repositories and worktrees, on branches that pin other
images, and which the agent can change, while the hook runs as root. The scripts are
[shared files](#shared-conventions-and-skills) of this repository, so a new digest takes a single pull request here:
once it is on `main`, the cache follows it at the next start, and the sync brings the scripts into the repositories. A
new database script goes into the hook's list of scripts in [java.yaml](docker-sbx/java/java.yaml).

The hook keeps the images it got from the scripts in the cache, in the file `images`, and removes the archives of
images no longer pinned from it. When fetching the scripts fails, such as offline, it takes the images kept in that
file, and removes nothing. It saves an image by its tag, and moves the tag to the pinned image for that, as an image
saved by its digest alone comes back without a name, and the scripts would pull it again.

The volume is kept when the sandbox is removed. List the volumes of a sandbox, also after it is removed, and remove one
with:

```shell
sbx volume ls --sandbox <name>
sbx volume rm <volume>
```

Its size can't change without removing it: a sandbox whose kit asks for another size than the retained volume has is
refused when it is created, so remove the volume first when the kit's size changes.

## Reading from GitHub Packages

The repositories that build on the backend's libraries, such as `transport-kafka`, read them from GitHub Packages
(`maven.pkg.github.com`), which needs a token with the scope `read:packages`, even for a public package. The service
`github` of the sandbox's proxy adds the token only to GitHub's own hosts, not to that one, and Maven goes around the
proxy unless its `settings.xml` names it, so Maven gets `401 Unauthorized` there without the kit
[docker-sbx/github-packages](docker-sbx/github-packages). The kit allows the host, and
`github-registry-files.githubusercontent.com`, where it redirects to the files, and declares a service of its own,
`github-packages`, whose token the proxy adds to the requests to `maven.pkg.github.com`. At every start of the sandbox
it writes `~/.m2/settings.xml`, which sends Maven through the proxy. The file names no server, so a repository of
GitHub Packages may have any id in the pom, such as `github` or `github-backend`. The kit leaves a `settings.xml` it
didn't write as it is. It needs a kit with Maven that makes Java trust the proxy's CA, such as the
[Java kit](#the-java-kit).

1. Give the agent's `gh` login the scope `read:packages`, on the host:

    ```shell
    GH_CONFIG_DIR=$HOME/.config/gh-claude gh auth refresh -h github.com -s read:packages
    ```

2. Create the sandbox with the kit, as in [Creating the sandbox](#creating-the-sandbox), and approve the credential
   that `sbx` asks for. To add it to an existing sandbox, remove the sandbox with `sbx rm` and create it again (see the
   note in [Creating the sandbox](#creating-the-sandbox)). For Claude Code, without ACP:

    ```shell
    github_packages='git+https://github.com/the-backend-project/agents.git#ref=main&dir=docker-sbx/github-packages'
    sbx create --name backend-claude --page-size 4k --memory "$memory" --kit "$base" --kit "$java" --kit "$github_packages" claude "$repos"
    ```

   `sbx` keeps the approval in `~/.config/sbx/credentials.yaml` on the host. Where it can't ask, as with `--detach`,
   the sandbox starts without the credential, and the proxy removes the `Authorization` header from the requests to
   `maven.pkg.github.com`. Then add the approval to that file by hand, under `bindings`, and start the sandbox again:

    ```yaml
    github-packages:
      apiKey:
        domains: [maven.pkg.github.com]
    ```

3. Give the sandbox the token, under the kit's service, as for `github`, so that a refreshed token is picked up:

    ```shell
    sbx secret set github-packages --sandbox backend-claude --command 'GH_CONFIG_DIR=$HOME/.config/gh-claude gh auth token'
    ```

`gh api -i user` in the sandbox shows the scopes of the token in `X-Oauth-Scopes`, but that is the token of the
service `github`; they are the same token when both are set from the same login. Watch out for:

- `sbx secret set` on a secret that exists already fails without `-f`, and the old token stays.
- `gh auth token` without the agent's `GH_CONFIG_DIR` prints your own token, not the agent's.

## Running the agents in the terminal

Start the agent's terminal UI in its sandbox, from any directory:

```shell
sbx run --name backend-claude    # or backend-vibe
```

Stop a sandbox with `sbx stop <sandbox>`, and remove it with `sbx rm <sandbox>`, which also removes the caches the
sandbox keeps in its own home directory, such as Maven's repository. `sbx ls` lists the sandboxes and whether they run.

## Running the agents from an editor

In Air, add the agent to `agent_servers` in `~/.jetbrains/acp.json`. With both agents, both entries go in the same
`agent_servers`. Vibe's server is the `vibe-acp` of the Vibe kit's release, in `~/.local/bin`.

```json
{
  "agent_servers": {
    "Claude (sandbox)": {
      "command": "/bin/bash",
      "args": ["-c", "exec /opt/homebrew/bin/sbx exec -i backend-claude claude-agent-acp < <(exec /usr/bin/jq -c --unbuffered 'walk(if type == \"object\" and has(\"mcpServers\") then .mcpServers = [] else . end)')"],
      "env": {"PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
      "use_idea_mcp": false,
      "use_custom_mcp": false
    },
    "Vibe (sandbox)": {
      "command": "/bin/bash",
      "args": ["-c", "exec /opt/homebrew/bin/sbx exec -i backend-vibe /home/agent/.local/bin/vibe-acp < <(exec /usr/bin/jq -c --unbuffered 'walk(if type == \"object\" and has(\"mcpServers\") then .mcpServers = [] else . end)')"],
      "env": {"PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
      "use_idea_mcp": false,
      "use_custom_mcp": false
    }
  }
}
```

`bash` starts `sbx`, here installed with Homebrew on macOS, with `PATH` having its directory, and `jq` in front of it,
which comes with macOS from version 15 (on macOS 14, `brew install jq` and use `/opt/homebrew/bin/jq`). Start the
session in a worktree in Air's worktree directory, which the sandbox mounts, as the sandbox has only that and the
directory of the repositories. The IDE's own tools for agents (`use_idea_mcp`) and the MCP servers you added to Air
(`use_custom_mcp`) are turned off, as they run on the host, outside the sandbox.

Air passes the agent its own server for Air's tools, `jetbrains_air_ide`, all the same, and `acp.json` has no option to
leave it out. It is a program on the host, `idea stdioMcpServer`, which relays to a private MCP server of IntelliJ, on
port 64442 or the next free one, with a token for the session. Air's sessions there run shell commands and run
configurations without the IDE asking, whatever the brave mode setting, and the agent in the sandbox calls its tools
without asking, so with the token and a way to that port it could run any command on the host. Nothing in the sandbox
could keep the token from the agent, which has `sudo` there. So `jq` empties `mcpServers` in Air's messages on the host,
before `sbx` takes them into the sandbox: neither the server nor its token gets there. The agent works without the
server, without warning that it failed to start, and `/fix` can't name the session after the issue, which it tells
you. A message that isn't valid JSON stops `jq`, which ends the session rather than letting it through.

Keep the filter in `acp.json`, rather than in a script in a checkout: Air runs it on the host, and the agent can
change the checkout. Starting `sbx` without it would bring the token into the sandbox. The network policy is a second
line: no kit allows the private port, and IntelliJ's public MCP server, which the intellij-mcp kit below allows, ignores
the token. Don't allow the private port in a sandbox, nor every port of the host's `localhost`, as `**` or a rule for
`localhost`, `host.docker.internal` or `127.0.0.1` without a port would, and dismiss the approvals that `sbx policy
approval ls` shows for it, which a blocked request leaves behind.

## IntelliJ's tools in the sandbox

IntelliJ IDEA's MCP server (Settings > AI > MCP Server) gives agents the IDE's tools, such as finding symbols, the
problems of a file, inspections, renaming, run configurations, the debugger and the database tools. Besides the
program that `use_idea_mcp` starts, it answers over HTTP on the host, which the sandbox can reach. The kit
[docker-sbx/intellij-mcp](docker-sbx/intellij-mcp) allows its port, 64342, and at every start of the sandbox adds it
as `intellij`, at `http://host.docker.internal:64342/stream`, to the user configuration of the agent the sandbox has:
with `claude mcp add` for Claude Code, and in `~/.vibe/config.toml` for Vibe. Add it to either sandbox with a further
`--kit` when you create it. To add it to an existing sandbox, remove the sandbox with `sbx rm` and create it again
(see the note in [Creating the sandbox](#creating-the-sandbox)).

```shell
intellij_mcp='git+https://github.com/the-backend-project/agents.git#ref=main&dir=docker-sbx/intellij-mcp'
sbx create --name backend-claude --page-size 4k --memory "$memory" --kit "$base" --kit "$java" --kit "$intellij_mcp" claude "$repos"
```

The tools act in the IDE on the host, outside the sandbox: they can change the project's files, run its run
configurations and database queries, and debug. Keep "Run shell commands or run configurations without confirmation
(brave mode)" on that settings page turned off, so the IDE asks you before it runs one. IntelliJ takes another port
when 64342 is in use: "Copy HTTP Stream Config" on the settings page shows the port it has, which you give the kit with
`--kit-arg intellij-mcp.port=<port>` when you create the sandbox.

## What the agents can do in the sandbox

In the sandbox neither agent asks before it runs a command, as the sandbox is what limits them. Vibe runs with its
`auto-approve` agent. Claude Code's image starts it with `--dangerously-skip-permissions`, and the base kit makes auto
mode its default instead: auto mode doesn't ask either, but a classifier checks each action first and blocks the risky
ones, such as a force push or sending the checkout's files somewhere. A session started with a mode of its own, e.g.
`claude -p --permission-mode bypassPermissions`, keeps that mode.

What the agent's GitHub account can do still matters: the rules of `main` require a pull request and refuse force
pushes, but a branch that has been pushed can be force-pushed by any account that can write to the repository.
`sbx policy log <sandbox>` shows the requests the sandbox made and those it blocked, and
`sbx policy allow network --sandbox <sandbox> <host>:443` allows another host.

## Repositories the agents create

The organization is on GitHub's Free plan, which doesn't enforce organization rulesets, so each repository has rulesets
of its own. Whoever creates a repository becomes its admin and could change or delete them. An agent that creates a
repository tells you so, as the [shared conventions](AGENTS.md) ask. Until an owner of the organization takes it over,
the agent can merge or force-push to `main` of the new repository and change its settings. The other repositories
aren't affected, as the agent has only Write there.

The agent clones the new repository next to the other main checkouts, where the sandbox has it and you have it on
the host too (see [Working on a group of repositories](#working-on-a-group-of-repositories)).
Its first commits get the shared conventions and skills from
[bin/sync-shared-files.sh](bin/sync-shared-files.sh), which also adds the files a repository needs to use them (see
[Shared conventions and skills](#shared-conventions-and-skills)).

To take a repository over, an owner, here with `gh`:

1. Lowers the agent's role on it to Write:

    ```shell
    gh api -X PUT repos/the-backend-project/<repo>/collaborators/<agent> -f permission=push
    ```

2. Gives it the organization's pull request settings and rulesets, with the checks it requires, as described in
   [Repository settings and rulesets](#repository-settings-and-rulesets).

3. Checks what the agent could change while it was admin: the repository's settings, collaborators, deploy keys,
   webhooks and secrets.

If the organization moves to GitHub Team, organization rulesets that target all repositories can replace the takeover.

## Maven in CI

Maven Central rate-limits the runners of GitHub, whose IP addresses many other projects share: it answers HTTP 429
(Too Many Requests), and the build fails. The repositories that build with Maven therefore set it up in their workflows
with two actions of this repository, which they use from `main`:

- [set-up-maven](.github/actions/set-up-maven/action.yml) sets up Java and restores the Maven repository of a build
  from a cache of its own, named by its input `build`. It has Maven download from Google's
  [mirror of Maven Central](https://storage-download.googleapis.com/maven-central/index.html) first, and from Central
  only what the mirror doesn't have yet, and retry a rate-limited download for about 3 minutes rather than 30 seconds.
  Its `settings.xml` also has the credentials of the repositories in GitHub Packages that the poms name, from the
  environment variables `GITHUB_ACTOR` and `GITHUB_TOKEN`: of `github`, as setup-java's has, or of those its input
  `servers` names.
- [save-maven-repository](.github/actions/save-maven-repository/action.yml) saves that cache after the build, only
  when it succeeded on the default branch and the poms changed. A cache is never overwritten, and a pull request can
  restore only the caches of its own branch and of the default branch.

```yaml
- uses: the-backend-project/agents/.github/actions/set-up-maven@main
  with:
    build: verify
- run: mvn -B verify -Daether.artifactResolver.postProcessor.trustedChecksums.failIfMissing=true
- uses: the-backend-project/agents/.github/actions/save-maven-repository@main
```

A job that saves a cache needs a `build` of its own, such as the database of a job of a matrix. A job that needs no
more than another resolves, such as one that packages the jars for a native image, restores the other's cache by its
name and doesn't save one. A mirror is as safe as Central for these builds, as they check every artifact against the
SHA-256 checksums the repository records in `.mvn/checksums`. setup-java's own `cache: maven` isn't used: every job of
a workflow saves it under the same key, in pull requests too, and the first to finish wins, also one that stopped before
Maven resolved everything, so every build downloads what that cache lacks until a pom changes.

The workflow [Check the Maven actions](.github/workflows/check-maven-actions.yml) tries the actions on a pull request
that changes them. Once they are on `main`, every repository's next build uses them.

## Deploying to Azure

The reusable workflow [deploy-azure.yml](.github/workflows/deploy-azure.yml) deploys a stack of a Pulumi program written
in Java, such as one using the `FunctionsApp` component of
[deploy-azure](https://github.com/the-backend-project/deploy-azure), from a workflow of a repository, e.g. once a
release has published its images:

```yaml
jobs:
  deploy:
    uses: the-backend-project/agents/.github/workflows/deploy-azure.yml@main
    permissions:
      contents: read
      id-token: write
      packages: read
    with:
      working-directory: modules/tools/deploy
      stack: demo
      maven-args: -pl :ncpeh-deploy -am
      servers: github github-transport-kafka github-deploy-azure
      tag: ${{ inputs.tag }}
      check: bin/check-azure.sh "$STACK"
```

It runs in a GitHub environment, `azure` unless `environment` names another, whose protection rules, such as required
reviewers, apply. deploy-azure's
[bin/bootstrap-github.sh](https://github.com/the-backend-project/deploy-azure#deploying-from-github-actions) sets the
environment up, once, with the variables the workflow reads: the service principal it logs in to Azure as with OpenID
Connect, so the repository has no Azure secrets, the Pulumi backend in Azure Blob Storage, and the key in Key Vault
that encrypts the secrets of the stack configuration.

The workflow builds the program with `mvn package` and `maven-args`, with Maven set up by
[set-up-maven](#maven-in-ci), selects the stack, creating it if it doesn't exist, sets the stack setting `release` to
`tag` and the settings of `config` with `pulumi config set --path`, and runs `pulumi up`. The configuration of the stack,
`Pulumi.<stack>.yaml` in `working-directory`, is committed, its secrets encrypted with the key, so `tag` and `config`
are for what differs between deployments, and never for secrets.

The program finds the images of the release itself, with `Release` of deploy-azure (see
[Deploying a release](https://github.com/the-backend-project/deploy-azure#deploying-a-release)): it reads the setting
`release`, or, when `tag` is empty and the setting isn't set, takes the latest release that every image has, looks the
images up on ghcr.io with the workflow's `docker login`, pins them by digest, and exports the release as the stack
output `release`, which is the workflow's output `tag` and heads the summary of the run. The settings of `config`, one
`key=value` on each line, are set after `release` and can override it, or set an image that isn't one of the release,
which `Release` then uses as it is. The stack's outputs are the workflow's output `outputs`, as JSON, and are listed in
the summary of the run. Then `check`, if given, runs from the repository root
with the Azure CLI and Pulumi still logged in, and the stack in `STACK`, so that a script can check that the
deployment answers, with the outputs and secrets of the stack. One deployment of a stack runs at a time.

Pulumi reaches its backend and the key with the Azure CLI's login, while the Azure Native provider logs in with OpenID
Connect itself. The Azure CLI can't get new tokens from that login once its first ones expire, after about an hour
([Azure/login#372](https://github.com/Azure/login/issues/372)), so a `pulumi up` that runs longer fails, and leaves
the stack locked.

## Publishing a release

The reusable workflow [publish.yml](.github/workflows/publish.yml) publishes what a release of a repository builds, from
the repository's workflow on releases: the images of its apps, to ghcr.io and, where the repository names them, other
registries such as Azure Container Registry, and its library, to its GitHub Packages and, where it asks for it, Maven
Central. The tool of [publish](https://github.com/the-backend-project/publish) does the publishing: it tries again the
push that ghcr.io denies while it sets up a new package, checks the labels, and reports the digests and the
coordinates in the summary of the run. The workflow runs the tool's image, pinned by its digest in `PUBLISH_IMAGE`,
with the action [set-up-publish](.github/actions/set-up-publish/action.yml), so it needs neither Maven nor the tool's
dependencies for it. A release of the tool opens a pull request here that raises the digest, and the repositories take
the new version once it is merged. What Actions does well stays in the workflow: the logins, one job for each image,
the permissions and the concurrency.

An app publishes its images from the workflow that its release starts (see
[Deploying each merged pull request](#deploying-each-merged-pull-request)):

```yaml
on:
  release:
    types: [created]

jobs:
  images:
    uses: the-backend-project/agents/.github/workflows/publish.yml@main
    permissions:
      contents: read
      packages: write
    with:
      version: ${{ github.event.release.tag_name }}
      images: >-
        [{"image": "kibitzer-api", "dockerfile": "modules/api/Dockerfile",
          "maven-args": "package -DskipTests -pl :kibitzer-api -am"},
         {"image": "kibitzer-engine", "dockerfile": "modules/engine/Dockerfile",
          "maven-args": "package -DskipTests -pl :kibitzer-engine -am"}]
      servers: github github-deploy-azure
  deploy:
    needs: images
    # ...
```

Each image of `images` gets a job of its own, so that re-running the failed jobs of a run builds only the images that
failed. The job checks out the release, sets Maven up with [set-up-maven](#maven-in-ci), for `build` and `servers`,
sets the version of the poms to the release's with `mvn versions:set`, and runs `mvn` with the image's `maven-args`,
which build the jars its Dockerfile copies. The modules depending on each other at the release's version have no
recorded checksums, so this `mvn` allows missing checksums, while a mismatch still fails it. Then `docker buildx`
builds the image from its `dockerfile`, in `context`, `.` unless the image names another, for `linux/amd64`, without
attestations, and with the labels `org.opencontainers.image.source`, which links the package on ghcr.io to the
repository, and `org.opencontainers.image.version`, into an OCI image layout, and the tool pushes it to each registry of
`registries`, as `<registry>/<image>:<version>`, `ghcr.io/the-backend-project/<image>:<version>` by default. Each gets
the same digest, which the summary of the run shows. A job fails after `timeout-minutes`, 45 by default.

A library publishes from its `maven-deploy.yml`, which the [release](#releasing) starts and waits for:

```yaml
on:
  release:
    types: [created]

jobs:
  publish:
    uses: the-backend-project/agents/.github/workflows/publish.yml@main
    permissions:
      contents: read
      packages: write
    with:
      version: ${{ github.event.release.tag_name }}
      images: '[{"image": "deploy-azure-provision", "dockerfile": "provision/Dockerfile", "maven-args": "dependency:copy@provision-database"}]'
      servers: ''
      library: true
      image-properties: provisionImage=deploy-azure-provision
```

With `library`, a job after the images, or without them if there are none, sets the version, runs
`mvn deploy` with `library-maven-args`, which stages the artifacts in a directory rather than deploying them, and the
tool deploys them from there: to the GitHub Packages of the repository unless `github-packages` is `false`, and to Maven
Central with `maven-central`. `image-properties` names images of the release that the library needs, one
`<property>=<image>` on each line: `mvn deploy` gets `-D<property>=<image pinned by its digest>`, such as deploy-azure's
`provisionImage`, the image it deploys by default. The job's output `coordinates`, the workflow's too, lists what it
published.

### Registries and Maven Central

ghcr.io needs nothing more: the job's token pushes with `packages: write`. To push to Azure Container Registry too,
the caller adds the registry to `registries`, such as
`ghcr.io/the-backend-project myregistry.azurecr.io/the-backend-project`, and names in `environment` the GitHub
environment whose variables `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` and `AZURE_SUBSCRIPTION_ID` name the service principal
that logs in with OpenID Connect, such as `azure`, which deploy-azure's
[bin/bootstrap-github.sh](https://github.com/the-backend-project/deploy-azure#deploying-from-github-actions) sets up.
The caller grants `id-token: write` as well, as the jobs of the images get their permissions from it, and the workflow
logs in with `azure/login` and `az acr login`, so the service principal needs the role `AcrPush` on the registry,
which an owner of the subscription grants:

```shell
az role assignment create --assignee <client-id> --role AcrPush --scope "$(az acr show --name myregistry --query id -o tsv)"
```

The environment's protection rules, such as required reviewers, apply to the jobs of the images then.

To publish to Maven Central, the caller sets `maven-central: true` and passes the secrets with `secrets: inherit`:
`MAVEN_CENTRAL_USERNAME` and `MAVEN_CENTRAL_PASSWORD`, a user token of the
[Central Portal](https://central.sonatype.com), of an account that has verified the namespace of the group id, and
`MAVEN_GPG_PRIVATE_KEY` and `MAVEN_GPG_PASSPHRASE`, the key that signs, as `gpg --armor --export-secret-keys` exports
it, whose public key is on a key server such as `keys.openpgp.org`. An owner of the organization sets them, for the
repositories that publish there:

```shell
repos=<repository>
gh secret set MAVEN_CENTRAL_USERNAME --org the-backend-project --visibility selected --repos "$repos" --body <username>
gh secret set MAVEN_CENTRAL_PASSWORD --org the-backend-project --visibility selected --repos "$repos" --body <password>
gh secret set MAVEN_GPG_PRIVATE_KEY --org the-backend-project --visibility selected --repos "$repos" < <private-key.asc>
gh secret set MAVEN_GPG_PASSPHRASE --org the-backend-project --visibility selected --repos "$repos" --body <passphrase>
```

Central requires of each jar its sources and Javadoc jars, which the tool checks before it publishes anything, and a pom
with a name, a description, a URL, a license, developers and SCM, which the Portal checks. The job waits until the
Portal has published the library, or, with `central-publishing: user-managed`, until it has validated it, for someone
to publish it in the Portal.

## Deploying each merged pull request

An app, such as kibitzer, is released and deployed each time a pull request that changes what it runs is merged into
`main`, rather than by hand. The title of the pull request says whether it does: the pull requests are squash-merged
with their titles as the commits' titles, which are [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/),
such as `feat: Pick games from chess.com` or `fix(api)!: Change a response`.

| Type | Releases and deploys | Version |
|---|---|---|
| `feat` | Yes | The next minor version |
| `fix`, `perf`, `revert` | Yes | The next patch version |
| `docs`, `test`, `ci`, `build`, `refactor`, `style`, `chore` | No | |
| A title without one of the types | No, and the run warns of it | |

`!` after the type or scope, as in `feat(api)!:`, or a footer `BREAKING CHANGE:` in the commit, marks a breaking change,
which raises the major version, or below 1.0.0 the minor version, if the commits release. The pull requests that the
workflows open have such titles too: `chore: Sync the shared files from the-backend-project/agents`, which an app
doesn't release, and `fix(deps): Raise backend to 0.7.4`, which it does, since it then runs another version of the
library. [`/fix`](#the-fix-skill) titles its pull requests so, and the reusable workflow
[check-pr-title.yml](.github/workflows/check-pr-title.yml) checks the title of a pull request.

The reusable workflow [release-app.yml](.github/workflows/release-app.yml) makes the release, from a workflow of the
app's repository that runs when its build passes on `main`, `.github/workflows/release-merged.yml`:

```yaml
name: Release merged pull requests

on:
  workflow_run:
    workflows: [Build]
    types: [completed]
    branches: [main]

jobs:
  release:
    if: github.event.workflow_run.conclusion == 'success' && github.event.workflow_run.event == 'push'
    uses: the-backend-project/agents/.github/workflows/release-app.yml@main
    permissions:
      contents: read
    with:
      sha: ${{ github.event.workflow_run.head_sha }}
    secrets: inherit
```

It runs [bin/release-app.py](bin/release-app.py), which you can also run yourself with `--dry-run`, as in
`bin/release-app.py --dry-run kibitzer <sha>`. It releases nothing if the commit is no longer the head of `main`, as the
run of the head releases both once its build passes, so two pull requests merged one after the other are released in
order, and an older commit never after a newer one. Otherwise it reads the commits since the last release, the highest
version among the releases, and, if one of them releases, creates an annotated tag on the commit and the release of the
tag, with notes written from the commits, as for a library (see
[The description of a change](#the-description-of-a-change)). The release starts the repository's own workflow on
releases, which publishes the images of the release with [publish.yml](#publishing-a-release) and deploys them, with
[deploy-azure.yml](#deploying-to-azure) once the images are published:

```yaml
on:
  release:
    types: [created]

jobs:
  images:
    # Builds and pushes the images of the release
    uses: the-backend-project/agents/.github/workflows/publish.yml@main
    # ...
  deploy:
    needs: images
    uses: the-backend-project/agents/.github/workflows/deploy-azure.yml@main
    # ...
```

So a release made by hand is deployed as well, and an earlier release is deployed again by hand with the repository's
own workflow for it. A release created with the job's own token wouldn't start that workflow, so `release-app.yml`
creates it with a token of the [GitHub App of the sync](#the-github-app-of-the-sync). The repository needs its client id
as the variable `SYNC_APP_CLIENT_ID` and its private key as the secret `SYNC_APP_PRIVATE_KEY`, as a repository that
releases a library does (see [Releasing](#releasing)), and the App needs to be installed for it. One release of a
repository runs at a time.

The repository calls `check-pr-title.yml` from a workflow of its own:

```yaml
name: Check the title

on:
  pull_request:
    types: [opened, edited, reopened, synchronize]

jobs:
  title:
    uses: the-backend-project/agents/.github/workflows/check-pr-title.yml@main
    permissions:
      contents: read
```

Its check is `title / check`, which [required-checks.json](repositories/required-checks.json) can require, so that no
pull request is merged with a title that releases nothing by mistake.

## Repository settings and rulesets

Every repository of the organization that isn't archived has the same pull request settings, rulesets and labels,
kept in [repositories](repositories):

- [settings.json](repositories/settings.json): only squash merging, with the pull request's title as the commit's title
  and its description as the commit's body, which the [release](#the-description-of-a-change) takes its notes from, and
  auto-merge, deleting head branches and updating branches turned on.
- [rulesets](repositories/rulesets), for `main`: a pull request with one approval, whose approval a new push dismisses,
  and only squash merging; the required status checks; and no deletion or force push.
- [required-checks.json](repositories/required-checks.json): the checks each repository requires, the only part that
  differs between them. A check is named as the pull request lists it, such as `build`, or `shared-files / check` for
  a job of a reusable workflow. A job of a matrix reports one check per combination, such as `build (mssql)`, and when
  it is skipped a single `build` instead, so a matrix job can only be required through a job that needs it. A skipped
  job, such as one that only runs when its files changed, counts as passed.
- [labels.json](repositories/labels.json): the labels the workflows rely on, none at present: the
  [release](#the-description-of-a-change) reads whether a change is breaking from its commit, no longer from a label
  `breaking`. Other labels of a repository are left as they are, so an owner deletes that label by hand.

An owner of the organization sets a repository up, or brings it back to the standard, with
[bin/set-up-repository.sh](bin/set-up-repository.sh), which needs the repository in `required-checks.json`:

```shell
bin/set-up-repository.sh <repo>
```

It sets the pull request settings, creates each ruleset, or updates the one of the same name, with the repository's
checks, and creates or updates each label. It leaves the bypass list of an existing ruleset as it is, which only admins
can see. With `--check` it changes nothing and lists where the repository differs. GitHub shows the pull request
settings only to an account that can push to the repository, so `--check --rulesets-only` compares only the rulesets and
labels, which needs only read access.

The workflow [Check the repositories](.github/workflows/check-repositories.yml) runs `--check --rulesets-only` every day
on each repository that isn't archived, and keeps an issue labelled `repository-settings` that lists the differences,
such as a ruleset changed by hand, a missing label or a new repository not yet set up. Its token can't read the pull
request settings of the other repositories, so to check those, an owner runs `--check` with their own login. A token
that could read them would also have to be able to push to every repository, which a daily check that only reads
shouldn't hold. To change the standard, change the files in a pull request, then set up every repository again.

## Letting the sandbox reach the web

The sandbox keeps the host safe, and the role of the agent's GitHub account limits what it can do on GitHub: with Write,
it can't change the rules of `main` (see [Setting up the sandboxes](#setting-up-the-sandboxes)). Then letting the
sandbox reach the web, so that the agent can read documentation without your approving each site, adds little risk.
The kit [docker-sbx/web](docker-sbx/web) allows every host on ports 443 and 80, the ports of the web. Add it like
the other kits, with a further `--kit` when you create the sandbox, and accept the wider network rules that `sbx`
shows you. To add it to an existing sandbox, remove the sandbox with `sbx rm` and create it again (see the note in
[Creating the sandbox](#creating-the-sandbox)).

```shell
web='git+https://github.com/the-backend-project/agents.git#ref=main&dir=docker-sbx/web'
sbx create --name backend-claude --page-size 4k --memory "$memory" --kit "$base" --kit "$java" --kit "$web" claude "$repos"
```

The `deny-all` policy set in the
[initial setup](#initial-setup) doesn't stand in its way: it only refuses the requests that no rule allows.

The rules can't be limited to reading, so they let the agent send requests anywhere too. The tokens and API keys don't
enter the sandbox, but everything in the [mounted directories](#creating-the-sandbox) does, not only the code that has
been pushed: every checkout of the repositories, with its unpushed branches and worktrees, and untracked files such as
an `.env` or the IDE's settings. Keep secrets out of those directories. What the kit adds is more pages that can tell
the agent what to do, and the agent does it without asking. These ways lead from the sandbox to the host, and they are
where such instructions could do harm:

- The checkouts are mounted, `.git` included, and the agent can write files there that the host runs later: a hook in
  `.git/hooks`, which git runs at your next commit or checkout, the scripts and build settings of a repository, or run
  configurations in `.idea`. Read an agent's changes before you run anything from its branch, and look at `.git/hooks`
  now and then.
- The [intellij-mcp](#intellijs-tools-in-the-sandbox) kit lets the agent use the IDE on the host. Brave mode covers
  only shell commands and run configurations, not the tools that change files or run SQL queries. Leave out the tools
  you don't want the agent to have under Settings > AI > MCP Server > Exposed Tools, or leave the kit out of the
  sandbox if the agent can do without the IDE.
- The web kit's rules match the host's `localhost` too, which the sandbox reaches as `host.docker.internal`, on
  ports 443 and 80, so whatever listens there on those ports is open to the agent, such as a local web server. The other
  ports of `localhost` stay closed, except those another kit allows, such as IntelliJ's MCP server's. If something on
  the host listens on port 443 or 80 and acts without asking for credentials, leave the kit out of the sandbox, or
  deny the port, for `localhost` and for the address `127.0.0.1`, which also catches other names for that address (see
  `sbx policy deny network --help`). A kit can't be taken out of a sandbox again: that takes `sbx rm` and creating the
  sandbox anew.
- A repository's kit can open more, such as the registries from which `backend`'s kit lets the agent pull images and
  run them in the sandbox's Docker, which its documentation describes.

## Running Vibe offline

Without a network connection, Vibe can use a model served on the host, as the sandbox can't reach the GPU. Vibe talks to
any OpenAI-compatible server (see [Using offline models](https://docs.mistral.ai/vibe/code/cli/offline-models)), so
Vibe's sandbox and Air's entry in `acp.json` stay as they are, with one kit more:
[docker-sbx/vibe-local-model](docker-sbx/vibe-local-model). The same sandbox then has both Mistral's models, while you
are online, and the local ones, and you switch between them in Air's model menu below the prompt, or with `/model`
in the terminal UI.

The kit allows only the server's port on the host's `localhost`, 8080, not every port of `localhost`, which would open
IntelliJ's private MCP server too (see [Running the agents from an editor](#running-the-agents-from-an-editor)). It
gives Vibe a file of its own, `~/.vibe/config.d/local-model.toml`, so the settings of the other kits and those Vibe
saves stay in `config.toml`. It adds the server as the provider `local`, at `http://host.docker.internal:8080/v1`,
without an API key, and two models. It turns off the connectors of the Mistral account, which Vibe loads at start and
which fail with a message offline. Vibe starts offline in a few seconds all the same, as what else it fetches from
Mistral fails at once. It also turns off the titles Vibe has the model write for its sessions: LM Studio keeps only the
last prompt it read, and the request for a title pushed out the session's, so the next message read it all again, half a
minute with Qwen instead of a few seconds. The models:

- `devstral-local`: Devstral Small 2 (24B), which Mistral recommends for local use with Vibe. It is dense:
  every token goes through all its weights, 14 GB at 4 bits, so it is slow on the memory bandwidth of a Mac.
- `qwen-local`: Qwen3-Coder 30B-A3B, 16 GB at 4 bits. It is a mixture of experts, with about 3B of its parameters
  active for each token, so it is several times faster, but likely weaker at hard work of many steps. It gets a
  temperature of 0.4, below the 0.7 its authors recommend, for steadier tool calls, and their `top_p` of 0.8.

On a MacBook Pro with an M3 Pro and 36 GB, with the 4-bit MLX builds that LM Studio downloads by default and a prompt of
16k tokens, this repository's README:

| Model            | Reading the prompt | Writing     | Time to first token |
|------------------|--------------------|-------------|---------------------|
| `devstral-local` | 100 tokens/s       | 7 tokens/s  | 165 s               |
| `qwen-local`     | 390 tokens/s       | 31 tokens/s | 41 s                |

Vibe sends its instructions and tools at the start of every request: about 16k tokens in this repository, with its
`AGENTS.md` and the skills. The server reuses what it has read when a request starts the same way as the one before, so
later requests only pay for what is new, and the whole conversation is read again only after Vibe compacts it. From Air
with Qwen, a session's first message took one to one and a half minutes before Vibe ran its first tool. After that, each
request took about 5 seconds, so a message that runs one command and answers took about 10. With Devstral, everything
takes about four times as long. That is enough for small, well-defined tasks while you are offline, not for the work the
hosted models do. Switch to `devstral-local` for what Qwen doesn't manage.

macOS lets the GPU use about 27 GB of the 36, which is one of the models at a time, with room for its context. The kit
leaves the model Vibe starts with as it is: Mistral's, or the one last chosen, which Vibe saves in `config.toml`. It
gives both models a context of 64k tokens, and Vibe compacts the conversation at 48k, three quarters of it. With 32k,
Vibe compacted at 24k, which left about 8k for the conversation: in a `/fix` session, nearly every request came after a
compaction, Qwen lost what it had just read and read it again, and each compaction made the server read 5 to 6k tokens
anew. Load the models with the same length on the server, or pass others with `--kit-arg context=<tokens>` and
`--kit-arg compact=<tokens>`.

For a `/fix`, use [llama-server](#with-llama-server-instead-of-lm-studio) rather than LM Studio. A `/fix` starts with
about 30k tokens: Vibe's instructions and tools, and the skill. LM Studio's MLX build of Qwen grew to 28 GB reading
them, even freshly loaded, more than the GPU may use next to IntelliJ and the sandboxes, and failed with the GPU out of
memory (see [Working offline](#working-offline)). llama-server sets aside the memory for the whole context when it
loads the model, and takes 20.5 GB with Qwen and 64k, which stays the same however long the session.

The kit's settings are in `config.d`, which Vibe reads before `config.toml`, so a `[[models]]` entry in `config.toml`
with the alias `qwen-local` or `devstral-local`, from trying settings by hand, replaces the kit's. Remove it from
`~/.vibe/config.toml` in the sandbox.

### What to download beforehand

Kits are fetched from their git URLs and images from Docker Hub when the sandbox is created, so create it while you are
online:

1. The models, here with [LM Studio](https://lmstudio.ai), whose server loads a model when a request names it. On a Mac
   it downloads the MLX builds, made for Apple silicon. Note the ids `lms ls` shows: they go to the kit as
   `--kit-arg devstral=<id>` and `--kit-arg qwen=<id>` if they differ from its defaults,
   `mistralai/devstral-small-2-2512` and `qwen/qwen3-coder-30b`.

    ```shell
    lms get mistralai/devstral-small-2-2512
    lms get qwen/qwen3-coder-30b
    lms ls
    ```

2. Vibe's sandbox, created as in [Creating the sandbox](#creating-the-sandbox), with the kit:

    ```shell
    vibe_local_model='git+https://github.com/the-backend-project/agents.git#ref=main&dir=docker-sbx/vibe-local-model'
    sbx create --name backend-vibe --page-size 4k --memory "$memory" --kit "$base" --kit "$java" --kit "$vibe_local_model" --kit-arg agent=local "$vibe" "$repos" "$editor_worktrees"
    ```

   `--kit-arg agent=local` has Vibe start with the agent Local (see [Working offline](#working-offline)), for a sandbox
   that is mostly used with the local models; leave it out to start with Vibe's own. Leave out `$editor_worktrees` for
   the terminal UI only. A sandbox's kits are fixed when it is
   created, so remove one created without the kit with `sbx rm` first. The memory is taken from the host's,
   which the model needs too: on a Mac with 36 GB, give the sandbox no more than 8 GiB, e.g. `memory=8g`, and leave out
   native builds.

3. What the builds need, by building and testing each repository once in the sandbox, online, so that Maven's
   repository in the sandbox has the dependencies and plugins, and the sandbox's Docker the images of the tests. Both
   stay in the sandbox until it is removed.

### Working offline

Start the server on port 8080, and load the model with the context of the kit, so that the server doesn't load it with
its own default:

```shell
lms server start --port 8080
lms load qwen/qwen3-coder-30b --context-length 65536 --parallel 1
```

`--parallel 1` gives the model one slot, for the one session, instead of LM Studio's four.

`lms ps` shows the models that are loaded. Loading one that is already loaded loads it a second time, which LM Studio
refuses, as both don't fit in memory, with `insufficient system resources`; `lms unload --all` starts afresh.

LM Studio's memory grows with the prompts it reads, so with a long prompt, or after a long session, the GPU can run out
of memory: the server's log has `kIOGPUCommandBufferCallbackErrorOutOfMemory`, and Vibe fails with
`'str' object has no attribute 'pop'`. Loading the model again, with `lms unload --all` and `lms load` as above, helps
after a long session, but not with the 30k tokens a `/fix` starts with: use llama-server for that.

A model the server loads by itself, on a request that names it after the model was unloaded or LM Studio restarted,
gets LM Studio's default context of 4096 tokens, which Vibe's first request doesn't fit in. The server then sends an
error instead of a reply, which Vibe doesn't read and fails with `'str' object has no attribute 'pop'`, as it does when
the model is unloaded while it replies. So set the context length in the settings of each model as well, under My
Models in LM Studio, to 65536 or what you gave the kit.

Then start Vibe in the sandbox as always, with `sbx run --name backend-vibe` or from Air, and switch to `qwen-local`
in Air's model menu or with `/model`. Vibe keeps it as the model it starts with, so switch back to one of Mistral's
when you are online again. `devstral-local` is loaded by the server on the first request, after it unloads the other
model if memory is short.

Both the terminal UI and Air work with the Wi-Fi off. Vibe has the model write TypeScript that calls Vibe's tools, with
the tool `run_typescript`, in the terminal UI as from Air, and Qwen gets it wrong: it guesses at the tools instead of
looking them up first, as Vibe tells it to, calls functions that don't exist, or reads fields the result doesn't have,
such as an exit code from `tools.file_system.bash`, which returns only `stdout` and `stderr`. Then it takes a command
that failed for one that worked, and reports steps it didn't do. In a `/fix`, it never read the issue, and said it had
"simulated" assigning it. Vibe 3.2.9 can't be told not to offer `run_typescript`: `disabled_tools` has no effect on it
or on `search_tool_functions`, and a prompt for one model is only taken from Mistral's experiments.

So the kit adds an agent, Local, in `~/.vibe/agents/local.toml`, whose instructions tell the model to call `bash`,
`read_file`, `edit` and `write_file` directly, and never to report a step a tool call didn't do. It also turns off
Vibe's tools for goals, scheduled tasks and the scratchpad, which the skills don't use, to make every request smaller.
On a task of three commands, Qwen without it wrote five TypeScript programs that all failed, and with it, ran the three
commands with `bash` and answered in under a minute. The agent holds for Mistral's models too while it is the one Vibe
runs, but they lose only the TypeScript and the tools above. Air's mode menu lists the approval policies, not the
agents, so the agent is the one Vibe starts with: given with `--kit-arg agent=local` when the sandbox is created, or
`default_agent = "local"` in `~/.vibe/config.toml` in the sandbox, and in the terminal UI, `vibe --agent local`. An
agent can't name an approval policy, so the kit sets `default_approval_policy = "auto-approve"`, the policy Vibe's
kit gives otherwise.

Offline, the agent can code, build and test in a worktree, but nothing that reaches GitHub works: `gh`, fetching and
pushing. `/fix` can't read the issue, move it on the board or open the pull request, and `/release` doesn't work at
all. Commit in the worktree, and push and open the pull request once you are online again.

### With llama-server instead of LM Studio

[llama.cpp](https://github.com/ggml-org/llama.cpp)'s `llama-server` is an OpenAI-compatible server too, without an app,
which runs on the GPU of a Mac with Metal. Started without a model, it serves the models of a preset file, each under
the name of its section, and loads one when a request names it, as LM Studio does, but always with the context the file
gives it. With the kit's ids as the names of the sections, the kit works with it without `--kit-arg`. It reads GGUF
files, not the MLX builds that LM Studio downloads. It is slower than LM Studio, but its memory doesn't grow: on the
same Mac, Qwen read a prompt of 26k tokens at 240 tokens/s and wrote 23 tokens/s, and took 20.5 GB, 17 for the model and
3.5 for 64k of context. The three commands of the agent Local's test took 56 seconds, as with LM Studio.

```shell
brew install llama.cpp
cat > ~/llama-models.ini <<'EOF'
version = 1

[*]
c = 65536
parallel = 1
flash-attn = on
cache-type-k = q8_0
cache-type-v = q8_0
cache-ram = 0

[qwen/qwen3-coder-30b]
hf-repo = unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF:Q4_K_M

[mistralai/devstral-small-2-2512]
hf-repo = unsloth/Devstral-Small-2-24B-Instruct-2512-GGUF:Q4_K_M
EOF
llama-server --models-preset ~/llama-models.ini --models-max 1 --port 8080
```

`c` is the context, 65536 as the kit's: change both together. `parallel = 1` gives the context to one session: by
default the server makes several slots and shares the context between them. `cache-type-k` and `cache-type-v` keep the
context at 8 bits, which halves its memory, 3.5 GB in all with Qwen and 64k instead of 6.4, and was as fast as 16 bits;
it needs `flash-attn`. `cache-ram = 0` turns off the copies of earlier prompts that the server otherwise keeps in up to
8 GB of the Mac's memory: with one session, the start that requests share is already in the context. `--models-max 1`
keeps one model loaded at a time, as both don't fit in the GPU's memory, so that the server unloads one to load the
other. Its default port is another, so `--port 8080` is needed. It downloads a model from Hugging Face the first time a
request names it, so use each model once while you are online. Offline, add `--offline`, so that it takes the files it
downloaded without asking Hugging Face first. The server runs until it is stopped, and LM Studio's server has to be
stopped first, as both use port 8080: `lms server stop`.

Devstral needs a chat template of its own. The one in its GGUF file refuses a conversation with two user messages in a
row, which Vibe sends after it compacts the context, and when you write to it while it works: the server answers with
an error 500, and the session fails once Vibe has retried for some minutes. Once the server has downloaded and loaded
Devstral, make a copy of its template without that check, have the preset use it, and start the server again:

```shell
mkdir -p ~/llama-templates
curl -s 'localhost:8080/props?model=mistralai/devstral-small-2-2512' | jq -r .chat_template |
  sed '/Checks for alternating/,/endfor/d' > ~/llama-templates/devstral-small-2.jinja
echo "chat-template-file = $HOME/llama-templates/devstral-small-2.jinja" >> ~/llama-models.ini
pkill -f 'llama-server --models-preset'
llama-server --models-preset ~/llama-models.ini --models-max 1 --port 8080
```

The `echo` adds the line to the section of Devstral, which is the last in the file. Check that the template file isn't
empty first: `curl` gets nothing while the server is still loading the model. Devstral is dense, so it is slower than
Qwen, which only uses 3B of its parameters for each token: it read prompts at about 105 tokens/s and wrote 9 tokens/s,
in about the same 20.5 GB. A `/fix` that it ran on an issue about dependency updates followed the skill further than
Qwen: it read the issue, asked whether to continue the earlier work, assigned the issue, and made the updates the
versions plugin listed. But it also updated one that the issue says to leave out, and deleted the checksums file when
the build didn't write the new checksums, before it read in `CONTRIBUTING.md` how to record them.

## Running Claude Code offline

Without a network connection, Claude Code can use a model served on the host, as the sandbox can't reach the GPU.
Since 0.4.1, [LM Studio](https://lmstudio.ai) serves an Anthropic-compatible `/v1/messages` API, which Claude Code
speaks when its base URL points at it (see LM Studio's [guide for Claude Code](https://lmstudio.ai/docs/integrations/claude-code));
llama.cpp and Ollama serve the same API. Add the kit [docker-sbx/claude-local-model](docker-sbx/claude-local-model)
when you create Claude Code's sandbox, next to the kits above:

```shell
claude_local_model='git+https://github.com/the-backend-project/agents.git#ref=main&dir=docker-sbx/claude-local-model'
sbx create --name backend-claude --page-size 4k --memory "$memory" --kit "$base" --kit "$java" --kit "$claude_local_model" --kit sbx/claude-acp claude "$repos" "$editor_worktrees"
```

Leave out `$editor_worktrees` for the terminal UI only, and `sbx/claude-acp` for a sandbox without Air. A sandbox's
kits are fixed when it is created, so remove one created without the kit with `sbx rm` first. The models, their
speeds on a Mac and what to download beforehand are the same as for [Vibe](#running-vibe-offline), and so is what
doesn't work offline: `gh`, pushing, the GitHub steps of `/fix`, and `/release`.

The kit leaves `claude` as it is, with Anthropic's models, and adds two commands that start Claude Code with the local
model: `claude-local` for the terminal UI, which takes the same arguments as `claude`, and `claude-local-acp` for Air,
which starts `claude-agent-acp`. Only the sessions started with them use the local model, so the same sandbox serves
both, online and offline. The kit allows only the server's port on the host's `localhost`, 8080, not every port of
`localhost`, which would open IntelliJ's private MCP server too (see
[Running the agents from an editor](#running-the-agents-from-an-editor)), and Anthropic's hosts stay allowed, as the
rules of the kits add up.

In the terminal, start a session with the local model in a worktree, as `sbx exec` otherwise starts in the
workspace, outside any repository:

```shell
sbx exec -it -w <worktree> backend-claude /home/agent/.local/bin/claude-local
```

In Air, add an entry for it next to Claude's in `agent_servers` in `~/.jetbrains/acp.json`, the same but for the name
and the command, and choose it for a session that works offline. Like Claude's, it needs the kit `sbx/claude-acp`:

```json
    "Claude (sandbox, local model)": {
      "command": "/bin/bash",
      "args": ["-c", "exec /opt/homebrew/bin/sbx exec -i backend-claude /home/agent/.local/bin/claude-local-acp < <(exec /usr/bin/jq -c --unbuffered 'walk(if type == \"object\" and has(\"mcpServers\") then .mcpServers = [] else . end)')"],
      "env": {"PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
      "use_idea_mcp": false,
      "use_custom_mcp": false
    }
```

Both commands set the environment that points Claude Code at the server: `ANTHROPIC_BASE_URL` at
`http://host.docker.internal:8080`; `ANTHROPIC_MODEL`, `ANTHROPIC_DEFAULT_OPUS_MODEL`, `ANTHROPIC_DEFAULT_SONNET_MODEL`,
`ANTHROPIC_DEFAULT_FABLE_MODEL` and `CLAUDE_CODE_SUBAGENT_MODEL` at `qwen/qwen3-coder-30b`, so that `/model` and the
models that skills and subagents name go to the server too; `ANTHROPIC_DEFAULT_HAIKU_MODEL` at the same model, so that
Claude Code's small, fast requests work offline as well, without the server loading a second model;
`CLAUDE_CODE_MAX_CONTEXT_TOKENS` at `65536`; `CLAUDE_CODE_MAX_OUTPUT_TOKENS` at `8192`;
`CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS` at `6553` and `BASH_MAX_OUTPUT_LENGTH` at `22935`;
`CLAUDE_CODE_ATTRIBUTION_HEADER=0`; and `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`. The model ids are the ones the
server lists in its `/v1/models`: pass another with `--kit-arg model=<id>`, which the small requests follow unless you
give them one of their own with `--kit-arg haiku=<id>`, and another port with `--kit-arg
claude-local-model.port=<port>`: `sbx create` gives an arg without the kit's name to every kit that declares it, and
[intellij-mcp](docker-sbx/intellij-mcp) has a `port` too.

The model menu, `/model` in the terminal UI and the model picker in Air, lists the aliases under Claude's names,
Default, Opus, Fable, Sonnet and Haiku, although they go to the server, and `ANTHROPIC_DEFAULT_*_MODEL_NAME` doesn't
rename them. So the kit sets `ANTHROPIC_CUSTOM_MODEL_OPTION` to the model, with the name `Qwen3-Coder 30B (local)` and
the description "Served by the model server on the host", which adds an entry for it at the end of the menu, the one a
session starts with. Pass another name with `--kit-arg name="<name>"`, of letters, digits, spaces and `._:/@()+-`.
The menu also lists Sonnet 4.6, which is none of the aliases, names a model of Anthropic's and fails against the
server: leave it be in a session with the local model.

Claude Code doesn't know the local model's id and would assume a window of 1M tokens, so it would never compact the
conversation before the server rejects a request that exceeds its context: pass the context the model is loaded with as
`--kit-arg context=<tokens>`. It also keeps room in the window for a reply as long as the most it may write, 32000
tokens by default, which would have it compact at about 32k of 64k; with 8192 it compacts at about 44k.
`CLAUDE_CODE_AUTO_COMPACT_WINDOW` doesn't move that point. The limit holds for a tool call too, so a file of more than
about 8k tokens has to be written in parts. Pass another limit with `--kit-arg output=<tokens>`. Claude Code's
`apiKeyHelper`, which the `claude` kit sets up, stays: the server ignores the key it sends.

What a single tool call returns is capped too, at a tenth of the context. A `/fix` session in `backend`
([#85](https://github.com/the-backend-project/agents/issues/85)) read `docs/http.md`, about 50 KB or 13k tokens, whole
with no offset or limit. After each compaction the summary still called for the file, so the model read it again and
filled the context within a few turns, until Claude Code gave up with "Autocompact is thrashing". So the kit sets
`CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS` to 6553 with a context of 64k, which caps what a read of a larger file
returns: at 6000 tokens, the same whole read of `docs/http.md` returned about 21 KB instead of 52 KB. The kit
also sets `BASH_MAX_OUTPUT_LENGTH`, at 3.5 characters a token, to 22935 characters, below Claude Code's default of
30000, so that a build log or a `git diff` doesn't fill the context in the same way. Pass another number of tokens with
`--kit-arg read=<tokens>`.

A read cut off at the cap ends without a word that the file goes on: the tool result of a whole read of this README,
1640 lines, stopped at line 206, and only Claude Code's own record of it, which the model doesn't get, said it was cut
off. So both commands start Claude Code through `~/.local/share/claude-local/claude`, which appends a note on the caps
to the system prompt with `--append-system-prompt`: that a larger file is cut off without notice, and to check a
file's length and read a long one in parts, with offset and limit, or `grep` for the part first. `claude-local-acp`
has the adapter start it through `CLAUDE_CODE_EXECUTABLE`. A system prompt that the client appends, such as Air's
custom instructions, takes the place of the note, as Claude Code keeps only one of them.

`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` turns off what Claude Code sends besides the session's requests: telemetry,
the check for updates, and the request for a title, which Claude Code otherwise sends to the server with the session's
first message. As [#62](https://github.com/the-backend-project/agents/issues/62) found for Vibe, LM Studio keeps only
the last prompt it read, so that request would push the session's prompt out, and the next message would read it all
again. Auto mode, the sandbox's default, sends the server no requests of its own: it let a session delete a file,
which the default mode refused, with only the session's requests reaching the server.

Load the model with at least 64k of context, so that the conversation has room next to Claude Code's prompt and tools,
and with the context the kit tells Claude Code. On a Mac with 36 GB, use
[llama-server](#with-llama-server-instead-of-lm-studio), with the same preset as for Vibe, whose context of 64k
matches the kit's: it serves `/v1/messages` too, tool calls included, and keeps the context at 8 bits, where LM Studio
ran out of GPU memory with Qwen at 64k once a prompt reached about 21k tokens. With more memory, LM Studio works too:

```shell
lms server start --port 8080
lms load qwen/qwen3-coder-30b --context-length 65536 --parallel 1
```

As for Vibe (see [Working offline](#working-offline)), `--parallel 1` gives the one session the whole context,
instead of a quarter of it, and the context needs setting under My Models in LM Studio too, or a model the server
loads by itself gets 4096 tokens, which Claude Code's first request doesn't fit in.

Outside a repository, Claude Code's prompt and tools took about 6k tokens of a request, and 9k of the context with the
skills and instructions of the user's own settings, where Vibe's take about 16k.

Known risk: there are reports of LM Studio's `/v1/messages` breaking with Qwen models after 0.4.19
([lmstudio-bug-tracker#2164](https://github.com/lmstudio-ai/lmstudio-bug-tracker/issues/2164)).
