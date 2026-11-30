# actions

Shared GitHub Actions workflows for my repositories.

## Dependabot auto-merge

[`dependabot-automerge.yml`](.github/workflows/dependabot-automerge.yml) squash-merges a
Dependabot PR once the caller's own checks are green, one PR at a time.

### Usage

Add a job to the workflow that runs on `pull_request`, after the jobs that define "green" for
that repo:

```yaml
jobs:
  check:
    # ...

  auto-merge:
    needs: [check]
    if: ${{ !cancelled() }}
    uses: hsin19/actions/.github/workflows/dependabot-automerge.yml@v2
    with:
      needs: ${{ toJSON(needs) }}
    secrets:
      token: ${{ secrets.AUTOMERGE_TOKEN }}
```

`needs:` is the policy on the caller side: the PR merges only if every needed job succeeded.
The job still runs when one fails — hence `if: ${{ !cancelled() }}` and the results passed in
— because a red PR has to hand the queue on to the next one (see below). The called workflow
does nothing for a PR that is not from the repo's own Dependabot.

`v1` is the earlier contract: called only on green, no `needs` input, and every PR rebases
itself whenever the base moves.

### Token

`AUTOMERGE_TOKEN` is a fine-grained PAT scoped to the calling repository with **Contents** and
**Pull requests** set to read and write, created with **no expiration** — an expired token would
make auto-merge silently stop merging while CI stays green.

- It must not be the default `GITHUB_TOKEN`: a push made with `GITHUB_TOKEN` never starts another
  workflow, so the merge would not trigger the repo's `push` workflows (deploys included).
- It must be a **Dependabot** secret (Settings → Secrets and variables → Dependabot), not an
  Actions secret — Dependabot-triggered runs only see the Dependabot secret store.
- It has to be a person's token, not a GitHub App's: Dependabot ignores `@dependabot rebase` from
  a bot ("only users with push access can use that command").

### What it does

Open Dependabot PRs form a queue: the ones into the same base that can still merge (not
conflicting, not `-manual`, no failed job in the caller's workflow), lowest number first. Only
the head of the queue gets rebased — if every PR rebased itself after each merge, _n_ PRs would
cost _n_² CI runs. Checks from outside the caller's workflow (coverage, preview deploys) do not
count: `needs:` cannot name them, so they do not stop a merge and do not hold up a turn either.
Runs are serialized per repository, and each one:

1. Reads the PR's Dependabot metadata. A PR whose **group name ends in `-manual`** is left for a
   human, with a note in the job summary.
2. If a needed job did not succeed, leaves the PR for a human. Its failed check takes it out of
   the queue.
3. Checks that the base branch has not moved since the caller's checks ran. They tested the PR
   merged into the base as it stood then (`GITHUB_SHA`'s first parent); if the base has moved,
   squashing now would land a tree no check saw — two bumps of the same transitive package can
   merge as clean text into a broken lockfile. The PR goes back in the queue instead.
4. Otherwise squash-merges, pinned to the head commit that was checked, and deletes the branch.
5. Finally makes sure the queue head is moving: comments `@dependabot rebase` on it, unless it
   is already on the base or was asked since its last push.

Step 5 runs whichever way the PR went, so the queue advances when its head merges, goes red, or
falls behind; the job summary says which PR is next.

### `-manual` groups

Use a `-manual` group for updates the PR's checks cannot exercise, such as an action that only
runs in the deploy after merge — a green PR proves nothing about it, so merging it automatically
would ship it straight to the deploy untested:

```yaml
# .github/dependabot.yml
groups:
  deploy-actions-manual:
    patterns:
      - 'cloudflare/wrangler-action'
```

A single dependency that needs a human look gets a group of its own.
