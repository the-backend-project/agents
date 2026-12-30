# An issue labelled dependencies

In a repository with a Dependency updates workflow, such as `backend`, an issue
labelled `dependencies` lists newer versions of dependencies and plugins, found daily
by that workflow.

- Look for updates again with the versions plugin (see `AGENTS.md`), since the list
  may be out of date, and plan to update them all, **except those the issue says are
  ignored**.
- Raising a dependency or plugin to a new major version, or one that needs code
  changes, needs confirmation in step 6; the rest doesn't.
- An update the user decides not to make now goes into `IGNORED` in
  `.github/workflows/dependency-updates.yml`, with the reason, in the same pull
  request, so the next issue doesn't list it again.
- Record the checksums and sort the checksums file as `AGENTS.md` describes.
- Run the tests of every module, not only the affected ones.
