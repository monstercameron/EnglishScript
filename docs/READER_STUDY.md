# The reader study

Can someone who doesn't know EnglishScript predict a decision, find the sentence that makes it, and change it without changing anything else? The study for issues #137 and #138 measures each of these separately.

- The page for readers: <https://monstercameron.github.io/EnglishScript/study/>. It takes about 20 minutes.
- The tasks, answer key and scoring: `tools/reader_study.py`.

## Results from people

None yet. The results from language models below are not results from people, and don't replace them.

## How to run it with people

1. Send readers the link. Don't explain the programs. Aim for at least two readers in each role: product or project manager, domain practitioner and engineer.
2. Each reader saves a small file at the end and sends it back. The page sends nothing by itself. The file holds a random code and no name.
3. Put the files in one folder outside the repository and run `python tools/reader_study.py report FOLDER`.
4. Publish only the totals. Read the "unclear" answers first, and leave out anything that could point to a person.

The page picks one of eight layouts at random. For a small group, add `?cell=0` to `?cell=7` to the link, a different number for each reader, so that every version of every task is read equally often.

## The tasks

| Task | Program | What it asks | Compared |
| --- | --- | --- | --- |
| `cutoff` | Maintenance Desk | What happens at $200 and at $200.01. Then raise the limit to $250, in the decision and in the notice. | Plain condition or a named one (`A ticket is costly when ...`) |
| `route` | Notification Bouncer | How a message is treated when the budget is used up. Then change one of three similar limits. | Plain condition or a named one (`the desk is full`) |
| `counted` | Notification Bouncer | Whether a check that passes shows that each message got a stored verdict. It doesn't: it counts its own numbers. | Nothing |
| `opinion` | Maintenance Desk | A hidden exception: no model can be reached for a second opinion. Then find the line for a new limit. | Whole chapter or decision view |
| `knockout` | Red battle | Both fighters are knocked out, with and without another fighter waiting. Then find the line for a new limit. | Whole chapter or decision view |

- Each reader gets one task of each compared pair in each version, so nobody reads the same decision twice. Half of the readers get the tasks in the opposite order.
- The programs are pinned to revision `097c253`. Both versions of a compared program run, and `python tools/reader_study.py check-fixtures` checks that they do the same and that the answer key is what the programs really do.
- An edit is scored by running it: the cases that should change must change, and the others must stay as they were.

## Decided before any results

- **Main outcome for named conditions (#138):** correct edits that leave the other cases alone, in `cutoff` and `route`. Named conditions are recommended only if they do better there and no worse on prediction.
- **Main outcome for the decision view (#137):** the right line for the hidden exception and for the change, in `opinion` and `knockout`. The view is recommended only if it does better there and no worse on prediction.
- **What would change the language:** a sentence that a quarter of the readers name as hard to follow, or a wrong prediction with a confidence of 4 or 5 from more than one reader, is a reason to change that sentence form and ask again.
- Time, confidence and unfinished tasks are reported beside these and don't decide anything.
- A small group can show problems. It can't show that one version is better by a small amount.
