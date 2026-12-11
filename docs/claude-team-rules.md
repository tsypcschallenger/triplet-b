# Working with Claude on this repo

Copy this into your own local `CLAUDE.md` (do not commit that file) so your assistant follows the same conventions.
Add your own identity and project settings there, not here.

## Version control

- Commit format: `type(scope): one sentence summary`.
- Branch names: `type/concern-in-kebab-case`.
  One branch per concern, branched from the active branch, or from `main` when unsure.
- Small, frequent commits.
  Each one is clean and meaningful on its own.
- Before every commit run `git status` and `git diff`.
  Stage specific files by name, never `git add -A` or `git add .`.
  Review the staged diff.
- No merge commits.
  Integrate with `git pull --rebase` or `git rebase <base>`.
  Merge pull requests with rebase and merge.
- Never push unless asked.
  Never force push `main` or a shared branch.
- Never skip hooks (`--no-verify`).
- No assistant attribution lines in commits or pull request text.
- Ask before anything destructive: `reset --hard`, `clean`, `branch -D`, `stash drop`, force pushes, deleting files you did not create.
- Before a push, scan the diff of every commit going out for keys, tokens, `.env` files, certificates and personal data.

## Working rules

- Do not start servers, containers or the compose stack yourself.
  Say which command you need running, in which folder, and why, then wait.
  Short commands that exit (tests, linters, builds) are fine.
- Restart the whole stack after a change to one layer, never a single layer.
  A restarted layer leaves the others acting on stale state.
- Run the whole test suite before a behaviour-change commit, not a subset: `cd twin && uv run pytest`.
- Do not gate a commit on a pipeline whose last command is `tail` or `grep`, because it hides a failing exit code.
  Run the suite on its own, read the result, then commit in a separate step.
- When fixing a bug, reproduce it first with a failing test.
- Do not build or install inside `brain/` or `guardian/`.
  Copy the folder to a scratch directory and work there.
- A problem outside the current concern is written up as an issue, not fixed silently.
- Throwaway experiments go in `.temp/`, which is never committed.
- Use browser tooling only when nothing cheaper can check the thing, such as a visual layout problem.
  Be picky about visual problems and report every one.
- Do not use em dashes in anything written for this project.

## Design rules

- Everything is modular.
  Each piece does one job, in its own file, behind a clear interface.
- Frontend: everything is a component, built from the smallest unit up.
- A widget shows real data, a clearly labelled estimate, or nothing.
- Computed numbers are computed in the Twin, never in the browser.
- Keys never reach the browser.

## Lessons learned

- A tool's silence is not a clean result.
  Check the exit code of a scanner before calling a scan clean.
- Judging integration from each partner alone is not enough.
  Run all three layers together and read the Brain's full log.
- A wait loop with `pgrep -f 'name'` matches its own command line.
  Use a bracket in the pattern, `'nam[e]'`.
- When the Guardian distrusts a reading, read its containment and per-sensor status endpoints.
  The Brain's event list does not carry the reasons.
