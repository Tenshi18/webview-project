# Repository structure and Git rules

This project consists of two independent Git repositories:

- `webview-project`: orchestration, Ansible, scripts, documentation, reports and tests.
- `cromite/`: Git submodule pointing to the user's Cromite fork, development branch `webview158`.

## Mandatory rules

- Preserve the Git submodule structure.
- Never delete or recreate the `cromite/` directory.
- Never remove or modify its `.git` metadata manually.
- Never convert the submodule into ordinary tracked files.
- Never modify Git remotes without explicit authorization.
- Do not commit generated Chromium sources, build artifacts, downloaded dependencies, caches or signing keys.
- Do not execute `git push` without explicit authorization.
- Do not execute destructive Git operations.
- Preserve existing uncommitted user changes.

## Working with Cromite

Before modifying Cromite, inspect its current branch, commit and working tree status.

The expected development branch is `webview158`.

Changes to Cromite patches and build infrastructure belong inside the `cromite/` submodule.

Research reports, Ansible configuration, helper scripts, reference manifests and project documentation belong to the parent repository.

Treat the parent repository and the submodule as independent Git working trees.

When reporting changes, distinguish between files modified in the parent repository and files modified in the Cromite submodule.

Do not update the recorded submodule commit in the parent repository unless explicitly requested.

## Local resource restrictions

The local machine has less than 100 GB of free SSD space.

Do not download the full Chromium source tree or its build dependencies.

The current local research and preparation task has a target disk budget of 10 GiB and a maximum budget of 15 GiB.

Full Chromium checkout, dependency synchronization and compilation must be performed on the VDS.
