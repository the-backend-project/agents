# Conventions for coding agents

This file holds the conventions every contributor's coding agent follows in this repository, which holds what the
agents need in every repository of the-backend-project: the Docker Sandbox kits in `docker-sbx`, the skills `/fix` and
`/release`, and the conventions below. Mistral Vibe reads it directly, and Claude Code reads it through
[CLAUDE.md](CLAUDE.md). How the agents are set up is described in the [README](README.md). Keep personal setup out of
this file, such as the GitHub account an agent uses, how tools get on the PATH, or Podman instead of Docker. It belongs
in the agent's user-level instructions or memory.

## This repository

- The part of this file between the markers below, the skills in [.agents/skills](.agents/skills), and the scripts that
  start the test databases, `bin/start-*.sh` and the files in `test`, are copied into every repository of the
  organization by [bin/sync-shared-files.sh](bin/sync-shared-files.sh), and a workflow in each repository checks that
  its copies are the same (see [Shared conventions and skills](README.md#shared-conventions-and-skills)). Once a change
  to them is on `main`, the workflow Sync the shared files opens a pull request with the new copies in each of the other
  repositories. Tell the user that these need to be approved.
- The images of the test databases are pinned only in `bin/start-*.sh`, whose argument `image` prints the image. The
  Java kit's cache of the images runs them from `main` to know which images to keep, and a new database script goes into
  its list of scripts in [docker-sbx/java/java.yaml](docker-sbx/java/java.yaml).
- Keep what only one repository needs out of the shared part and the skills, or let a skill skip it where the
  repository doesn't have it, as `/fix` does.
- The actions in [.github/actions](.github/actions) are used from `main` by the workflows of the other repositories, so
  a change to them takes effect there once it is merged (see [Maven in CI](README.md#maven-in-ci)).
- Keep the [README](README.md) in line with a change to a kit, a skill or the conventions, in the same pull request.
- A kit has to work in the sandboxes of both agents: Claude Code's image is Debian, and Vibe's is Ubuntu. A change to a
  kit can only be tried with `sbx` on the host, so ask the user to try it, with the commands to do so.

<!-- BEGIN shared conventions: copied from the-backend-project/agents, change them there -->
## Git and GitHub

- Work on an issue in a worktree of its own, outside the main checkout, never by switching branches in the main
  checkout. The user creates the worktree, by hand or with an editor, and starts the agent in it. The branch is
  named `issue-N-<slug>` after the issue.
- Don't rely on IntelliJ's MCP tools for code in a worktree: they only work on projects open in the IDE, which a
  worktree isn't, and answer from the main checkout or fail.
- Rebase onto `main` before the first push, and merge `main` into the branch after that. Don't force-push a branch that
  has been pushed.
- Don't add `Co-Authored-By` trailers for coding agents to commit messages.
- Title a pull request as a [Conventional Commit](https://www.conventionalcommits.org/en/v1.0.0/), such as
  `feat: Add a page` or `fix(api)!: Change a response`, as it is squash-merged with its title as the commit's title.
  `!` after the type or scope marks a breaking change, which the release takes its version from. In an app, merging a
  `feat`, `fix`, `perf` or `revert` releases and deploys it, and other types don't (see
  [Deploying each merged pull request](https://github.com/the-backend-project/agents#deploying-each-merged-pull-request)).
- The description of a pull request becomes the body of its commit on `main`, which the release takes its notes from
  (see [Releasing](https://github.com/the-backend-project/agents#releasing)). Lay it out in this order:
  1. What changed and why, for someone who uses the library or the app, with no heading: the text of the notes.
  2. `## How to adapt`, for a breaking change: what a repository that uses it has to change.
  3. What only a reviewer needs, such as which documentation was updated, or why none needed to change, under
     `## Review`. The notes leave out every heading but `## How to adapt`.
  4. `Closes #N`, for a pull request that resolves issue N, and other trailers, which the notes leave out too.

  Make the description final before turning on auto-merge, as the commit may get the description of that moment.
- When you create a repository in the organization, tell the user, so that an owner can take it over: until then you
  are its admin, and it has no rules for `main` (see
  [Repositories the agents create](https://github.com/the-backend-project/agents#repositories-the-agents-create)).
  Clone it next to the main checkout of this repository, in the directory the sandbox mounts.
- Add issues you create to the [project board](https://github.com/orgs/the-backend-project/projects/1), as Todo, if you
  have access to it.
- Pass the text of an issue, pull request or comment to `gh` with `--body-file`, from a file or from a quoted heredoc
  (`--body-file - <<'EOF'`), never with `--body`. Inside double quotes the shell runs whatever is in backticks, so
  Markdown code spans would be executed as commands and dropped from the text.
- Write a bare `@name` in issues, pull requests and comments only to notify that user. Put code and placeholders such as
  `@me` in backticks.

## Skills

The skills are in `.agents/skills`, which Claude Code finds through the symbolic link `.claude/skills`. Keep them free
of features only one agent has, such as argument placeholders or tool names. A tool that the environment gives every
agent, such as a tool of the editor the agents run in, may be named, if the skill also says what to do where the tool
is missing.

- `/fix N` takes issue N from the board to a pull request, following the conventions above. See
  [The `/fix` skill](https://github.com/the-backend-project/agents#the-fix-skill).
- `/fix` marks a pull request breaking, with `!` in its title and a section `## How to adapt`, when a repository that
  uses the library or the app has to change to take it, since the release chooses its version by the commits.
- `/release [V]` starts the repository's workflow Release, which releases the library to GitHub Packages, as version V
  or the one the commits since the last release call for, and opens a pull request in each repository that uses it,
  which raises the version and records the checksums. The workflow also runs on a schedule. The poms on `main` keep
  the version `0-SNAPSHOT`, which a release doesn't change. See
  [Releasing](https://github.com/the-backend-project/agents#releasing) and
  [The `/release` skill](https://github.com/the-backend-project/agents#the-release-skill).
- `/fix`, `/release` and this part of `AGENTS.md` are copied from
  [the-backend-project/agents](https://github.com/the-backend-project/agents), and a check fails when a copy differs.
  Change them there, not in a copy.
<!-- END shared conventions -->
