# The reader study

Can someone who doesn't know EnglishScript predict a decision, find the sentence that makes it, and change it without changing anything else? The study for issues #137 and #138 measures each of these separately.

- The page for readers: <https://monstercameron.github.io/EnglishScript/study/>. It takes about 20 minutes.
- The tasks, answer key and scoring: `tools/reader_study.py`.

## Results from people

None yet. The results from language models further down are not results from people, and don't replace them.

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
| `opinion` | Maintenance Desk | A hidden exception: no model can be reached for a second opinion. Then find the lines to change for a new limit. | Whole chapter or decision view |
| `knockout` | Red battle | Both fighters are knocked out, with and without another fighter waiting. Then find the lines to change for a new limit, which is written in two places. | Whole chapter or decision view |

- Each reader gets one task of each compared pair in each version, so nobody reads the same decision twice. Half of the readers get the tasks in the opposite order.
- The programs are pinned to revision `097c253`. Both versions of a compared program run, and `python tools/reader_study.py check-fixtures` checks that they do the same and that the answer key is what the programs really do. The checks run the Notification Bouncer with two retired spellings replaced, in a file that readers aren't shown.
- An edit is scored by running it: the cases that should change must change, and the others must stay as they were.

## Decided before any results

- **Main outcome for named conditions (#138):** correct edits that leave the other cases alone, in `cutoff` and `route`. Named conditions are recommended only if they do better there and no worse on prediction.
- **Main outcome for the decision view (#137):** the right line for the hidden exception and the right lines for the change, in `opinion` and `knockout`. The view is recommended only if it does better there and no worse on prediction.
- **What would change the language:** a sentence that a quarter of the readers name as hard to follow, or a wrong prediction with a confidence of 4 or 5 from more than one reader, is a reason to change that sentence form and ask again.
- Time, confidence and unfinished tasks are reported beside these and don't decide anything.
- A small group can show problems. It can't show that one version is better by a small amount.

## A pilot with language models (23 December 2026)

Two models, `claude-haiku-5-5` and `claude-sonnet-5-5`, each answered every task 16 times. Each task was a new conversation without tools, files or feedback. This tested the questions and the pages before they take anyone's time. Models have seen a lot of code, so good scores here say little about people.

Results of the last round ([all totals](study/models.json)), as right answers out of 8 (16 for `counted`):

| Task | Version | Prediction: Haiku, Sonnet | Deciding line: Haiku, Sonnet | Change: Haiku, Sonnet |
| --- | --- | --- | --- | --- |
| `cutoff` | plain | 8, 8 | 7, 8 | 7, 8 |
| `cutoff` | named | 8, 8 | 7, 8 | 7, 8 |
| `route` | plain | 8, 8 | 8, 8 | 8, 8 |
| `route` | named | 8, 8 | 8, 8 | 8, 8 |
| `counted` | plain | 16, 16 | 16, 16 | not asked |
| `opinion` | chapter | 8, 8 | 8, 8 | 8, 8 |
| `opinion` | view | 8, 8 | 8, 8 | 8, 8 |
| `knockout` | chapter | 7, 8 | 8, 8 | 8, 8 |
| `knockout` | view | 8, 8 | 8, 8 | **1**, 8 |

**What it says about the two proposals**

- Named conditions did no better than plain ones. By the rule above, they aren't recommended on this evidence.
- The decision view did no better than the whole chapter either, and once it did worse. In `knockout`, Haiku used the view and named only one of the two lines that hold the limit in 7 of 8 tries.

**What was wrong, and what changed**

- The view hid the second line completely. It now lists other sentences that test the same limit.
- The first wording of that list, "Changing a limit in the steps above doesn't change it in these sentences", was read as "leave these alone". It now says "If the limit changes, check whether they must change too". Asked again with the new wording, Haiku named both lines in 14 of 16 tries. That is a check of the new wording on the same task, not a new comparison with the chapter.
- The first round asked for "one line" in `knockout`, though the limit is written in two places. The question was wrong and was changed.
- The first two rounds had faults in how the models were asked, not in what they read: a word in the prompt that they took to mean something else, an example that led them to indent a line, and replies that couldn't be read. Those rounds aren't counted. In the last round, six changed lines had the printed line number copied into the text, and it was removed before scoring.

**Phrases that models named as hard to follow**

- `By the end, ...`: is it a step or a check?
- `The answer is ...`: do the steps end there, or can a later line replace the answer? The page now tells readers that it ends the steps, but the models weren't told.
- `If that fails ...`: which `Try` does it belong to when one is inside another?
- `Stop.`: does it end these steps or the whole program?
- `This verb changes nothing.` above steps that change their own counters.

These are the phrases to watch for in people's answers. None of them has been changed yet.
