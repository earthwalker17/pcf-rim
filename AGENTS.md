# Contributor handoff

1. Read `docs/status.md`, `NOTICE.md` and the relevant decision records. Check the current branch, worktree and remote before changing files.
2. Keep examples and tests independent of private data. Keep film references, shape data, local machine paths, build artefacts and unreviewed renders outside Git. Never stage an entire working tree to collect one change.
3. One owner per module. Agree on units, part IDs and mounting frames before joining modules. Keep Blender jobs serial on shared-memory machines.
4. Run the affected tests, re-open saved files and compare the same views after geometry changes. Write down failures and exact reproduction commands. Mark interpretations separately from observations.
5. Commit focused, tested changes with English documentation. Review the staged diff, licence scope and distribution list. Record the latest verified milestone, remaining risks and next check in the handoff.
