# actions

What my repositories share: a workflow that merges Dependabot's pull requests, `lint-repo`,
which holds them all to one standard, and `run-checks`, which runs their checks.

## Dependabot auto-merge

[`dependabot-automerge.yml`](.github/workflows/dependabot-automerge.yml) squash-merges a
Dependabot PR once the caller's own checks are green.

### Usage

Add a job to the workflow that runs on `pull_request`, gated on the jobs that define "green"
for that repo:

```yaml
jobs:
  check:
    # ...

  auto-merge:
    needs: [check]
    uses: hsin19/actions/.github/workflows/dependabot-automerge.yml@v1
    secrets:
      token: ${{ secrets.AUTOMERGE_TOKEN }}
```

`needs:` is the whole policy on the caller side: the job starts only when every needed job
succeeded. The called workflow does nothing for a PR that is not from the repo's own Dependabot,
so no `if:` is needed either — and adding `if: ${{ !cancelled() }}` would run it after a failed
check too, merging a red PR.

### Token

`AUTOMERGE_TOKEN` is a fine-grained PAT scoped to the calling repository with **Contents** and
**Pull requests** set to read and write, created with **no expiration** — with an expired one, `Decide`
turns red on every PR and none is merged.

- It must not be the default `GITHUB_TOKEN`: a push made with `GITHUB_TOKEN` never starts another
  workflow, so the merge would not trigger the repo's `push` workflows (deploys included).
- It must be a **Dependabot** secret (Settings → Secrets and variables → Dependabot), not an
  Actions secret — Dependabot-triggered runs only see the Dependabot secret store.
- It has to be a person's token, not a GitHub App's: Dependabot ignores `@dependabot rebase` from
  a bot ("only users with push access can use that command").

### What it does

A PR whose **group name ends in `-manual`** is left for a human. Any other is merged or rebased,
depending on what the base branch has got since the caller's checks ran. They tested the PR merged
into the base as it stood then (`GITHUB_SHA`'s first parent):

| What the base has got since                            | A PR for images or actions | Any other PR |
| ------------------------------------------------------ | -------------------------- | ------------ |
| Nothing, or other updates by Dependabot in other files | is merged                  | is merged    |
| Other updates by Dependabot in a file of the PR        | is merged                  | is rebased   |
| Anything by a person, a force-push included            | is rebased                 | is rebased   |

- **Merged** means squashed, pinned to the head commit that was checked, and the branch deleted.
- **Rebased** means that it comments `@dependabot rebase`, and the PR goes through the caller's checks
  again. Each can be fine alone and the two broken together: a person's code can use what the update
  changes, and two bumps of the same transitive package can merge as clean text into a broken lockfile.
  Images and actions have no lockfile, each is a line of its own.

What someone pushed to one of Dependabot's PRs counts as a person's too, although GitHub names Dependabot
as the author once it is squashed.

The PRs of a repository are handled one at a time, because two that turn green at the same moment would
both find the base unchanged, and be merged without having been checked together. So one that waits for
Dependabot holds the others up, for up to about ten minutes. What a person pushes in the second or two before
a merge still slips through, and is left to the checks on the base branch.

Dependabot drops [about every other one](https://github.com/dependabot/dependabot-core/issues/16596)
of these comments without a word. It gives those it takes a thumbs-up within seconds, so without one
the workflow asks again: five times at most, waiting twice as long before each.

It leaves alone a PR that conflicts with the base, because Dependabot rebases those on its own, and one
that has been merged, closed, or pushed to meanwhile. A red Dependabot PR never gets this far, and is
left for a human.

What became of the PR shows in its checks:

| `Decide` | `Merged` | The PR                                                                                 |
| -------- | -------- | -------------------------------------------------------------------------------------- |
| green    | green    | is merged.                                                                             |
| green    | skipped  | is about to be rebased, or left for a human. The summary of `Decide` says which.       |
| red      | skipped  | is stuck: its log says why. "Re-run failed jobs" tries again.                          |
| skipped  | skipped  | is not Dependabot's, or someone else has pushed to it, which makes it theirs to merge. |

Rebasing relies on Dependabot's default `rebase-strategy`; a repo that sets it to `disabled` would
leave a conflicting PR sitting until someone asks for a rebase.

An earlier version tried to save CI runs by rebasing only one PR at a time, but Dependabot rebases every
PR that conflicts after a merge on its own, so it could not hold most of them back.

### `-manual` groups

Use a `-manual` group for updates the PR's checks cannot exercise, such as an action that only
runs in the deploy after merge — a green PR proves nothing about it, so merging it automatically
would ship it straight to the deploy untested:

```yaml
# .github/dependabot.yml
groups:
  deploy-actions-manual:
    patterns:
      - "cloudflare/wrangler-action"
```

A single dependency that needs a human look gets a group of its own.

A group only covers version updates unless it says otherwise, so a security update for that
dependency arrives ungrouped and is merged like any other. To keep those manual too, add a second
group for them:

```yaml
groups:
  deploy-actions-security-manual:
    applies-to: security-updates
    patterns:
      - "cloudflare/wrangler-action"
```

## lint-repo

Checks what no language's own tools cover, the same way on a laptop and in CI:

- **Shell scripts**: ShellCheck, shfmt, and braces around a variable that a non-ASCII character
  follows.
- **Workflows**: actionlint, and every action from someone else pinned to a commit.
- **Documents and config files**: oxfmt on Markdown, JSON, YAML, and TOML, except in projects that
  format their own with Vite+.
- **Python scripts**: ruff on those that belong to no project; a project lints its own.
- **Shared settings**: the files in [`src/lint_repo/copied`](src/lint_repo/copied) are the same in
  every repository that has them, and a project that configures ruff, mypy, or the TypeScript
  compiler has at least the settings in [`src/lint_repo/required`](src/lint_repo/required).
- **Commands**: `check`, `check:slim`, and `fix`, in `Taskfile.yml` or `package.json`
  ([below](#the-commands)).

It needs [uv](https://docs.astral.sh/uv/) and Node.js, and finds the files through git, so a
repository has nothing to list:

```bash
uvx --from git+https://github.com/hsin19/actions@<commit> lint-repo        # report
uvx --from git+https://github.com/hsin19/actions@<commit> lint-repo --fix  # repair, then report the rest
```

With a commit, uvx answers from its cache. With a tag it asks GitHub every time, which takes a
second and fails offline.

What does not fit is excused where the tool itself looks for it: a `# shellcheck disable=` line,
`.github/actionlint.yaml`, or `.prettierignore`, which oxfmt reads too.

### The commands

- **`check:slim`** runs after every change: all of `check` but the end-to-end tests, at the same
  time, in at most 30 seconds.
- **`check`** runs before a pull request: all that CI runs. Without end-to-end tests it is the same
  as `check:slim`.
- **`fix`** repairs what can be repaired.

`check:slim` goes through `run-checks`:

```bash
uvx --from git+https://github.com/hsin19/actions@<commit> run-checks "pnpm run" format:check lint test
uvx --from git+https://github.com/hsin19/actions@<commit> run-checks task build then test:unit test:repo
```

The first argument is what runs a check, the others are the checks: all at the same time, except
that those after a `then` wait for those before it. It prints how long each took and the output of
those that failed, and when the whole took over 30 seconds, which were the slowest, or that the Mac
is in Low Power Mode, which can double the time.

### Changing the standard

The versions of the tools are in [`pyproject.toml`](pyproject.toml) and, for oxfmt, in
[`src/lint_repo/__init__.py`](src/lint_repo/__init__.py). A change reaches a repository when its
commit is replaced with the new one and `fix` has been run, so go through all of them right after
merging it.

## Developing

`task check` runs what CI runs, `task fix` repairs what it can.
