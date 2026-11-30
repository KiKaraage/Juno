---
name: split-commit-preserve-state
description: Split an existing large change into atomic commits without destroying the working state. Use when asked to make commits "more atomic" or when redoing a commit series that already passes tests.
---

# Do not reset away the only correct copy

**Trigger:** A working tree already holds a verified, passing change. You want to split it into smaller commits.

## The trap

To "redo" the commits cleanly, it is tempting to run `git reset --hard <base>` or `git checkout <base> -- <paths>` and rebuild the files from memory. That discards the only correct version. Rebuilding from conversation context introduces new defects: duplicate methods, unterminated docstrings, lost fields, calls before their variables are defined. Each defect then needs its own repair commit, so the history ends up *less* atomic than before.

In one Juno session, a verified six-file change was split into 16 commits: 6 topic commits plus 10 repair commits for bugs created during the rebuild. The repairs would never have existed if the tree had been preserved.

## Rules

1. Preserve the verified state before touching history. Save a patch or a copy of the changed files:
   `git diff > /tmp/work.patch` or `cp -r <repo> /tmp/backup`.
2. Prefer non-destructive history edits: `git reset --soft <base>` keeps all changes staged; `git reset --mixed <base>` keeps them in the working tree. Never `--hard` when the tree is the source of truth.
3. Split with `git add -p` or path-scoped `git add` from the preserved tree. Do not regenerate file contents.
4. Verify after every commit: `git status --porcelain`, `git diff --stat`, and the test suite. A commit that breaks tests must be amended or fixed before the next one.
5. Do not commit a "fix" for a defect you introduced during the split. That is a sign the split was done from the wrong state; restore and redo from the backup.
6. Keep hunk boundaries meaningful: one concern per commit (a provider, a model field group, a UI badge, test isolation). Do not split a single method across two commits just to lower the line count.

## Verify

Before splitting: tests pass, `git diff > /tmp/work.patch` exists.
After splitting: same tests pass, working tree clean, and `git log --oneline -N` shows one concern per commit with no "fix" or "restore" entries.

Base directory for this skill: /var/home/ki/repo/juno/.agents/skills/split-commit-preserve-state
