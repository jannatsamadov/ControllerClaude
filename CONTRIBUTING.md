# Changing ControllerClaude

Several people or AI sessions may change this repo at the same time. These rules keep one change from silently undoing another.

1. **Start from the repo as it is now.** Read the top of `CHANGES.md` and `git log -5` first. Edit the files in place; never copy a whole file from somewhere else over a repo file — your copy may be older than the repo.
2. **Every feature has a test** in `tests/test_features.py`. A new feature gets its test in the same commit; changing what a button does means changing its test.
3. **Before a commit** read `git diff --cached --stat` and the diff: every removed line must belong to your change.
4. **Every commit adds a line to `CHANGES.md`**: what is different for the person holding the controller, in plain words. Something removed: name it and say why.
5. **The pre-commit hook runs the tests** (`.githooks/pre-commit`, switched on by `setup.cmd`). Never skip it with `--no-verify`.

Run the tests by hand: `.venv\Scripts\python.exe -m unittest discover -s tests -v`
