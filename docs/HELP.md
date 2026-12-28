# Finding a task, and adding one

Say what you want to do, in your own words:

```bash
python -m englishscript help "try a change without saving it" --in desk.english
python -m englishscript help "run tests" --in apps/red-syntax
python -m englishscript help imagine
python -m englishscript help imagine --source
```

A search lists tasks. A single result, or a result opened by its name, shows a complete example, what it prints, its limits and the commands to use. `--in` fits the commands to a file or a project. `--source` prints only the program. `--json` prints the same results for a tool. `help` with no words lists every task, and `help --all` lists every flag and command.

Searching uses the words of a fixed list. It needs no network, runs no program and changes no file. A search that matches nothing says so.

| A result is | It means |
| --- | --- |
| an example | A whole program. The tests run it and compare what it prints. |
| a command | A command line. The tests carry it out on a real file and project. |
| a syntax fragment | A program that is compiled by the tests and not run, because it needs something outside, such as the web. |
| a rule | The rule a diagnostic refers to, with an example where there is one. |
| a proposal | Something that is not in the language. It shows no sentences, only what to use instead. |

If the file has an older version header than an example needs, the result says which header it needs and gives an alternative.

## Adding a task

Tasks are in `englishscript/_help_entries.py`.

1. Add an `example(...)` to `EXAMPLES`. Give it a short name, a title and one sentence that says how it differs from similar tasks.
2. Write the whole program, without the version header, and exactly what it prints. Use fixed values only: no clock, no random numbers without a seed, no model and no network.
3. Add phrases that a person would type before knowing the feature's name. Add single-word synonyms to `SYNONYMS` only if they mean the same in every task.
4. Set `run` to `run`, `test` or `prove`, `section` to its section in [the reference](SYNTAX.md), and `rules` to the diagnostics it helps with. Set `since` if an older version header refuses it, and name an alternative.
5. Say in `limits` what the example does not show.
6. Add a line to `INTENTS` in `tests/test_task_help.py`, and run `python -m unittest tests.test_task_help`.

When a proposal is built, remove it from `PROPOSALS` and add its example.

Starter projects are in `englishscript/_starter.py`. `python -m unittest tests.test_starter` creates each one, carries out every command in its guide, makes the guided edit and restores it.
