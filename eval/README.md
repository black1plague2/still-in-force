# The test set

120 questions on 241 public orders from the Department of Expenditure website.

| Kind | Count | What it tests |
|---|---|---|
| replaced | 30 | The whole rule was replaced by a later order |
| part_changed | 25 | Only one paragraph changed, the rest still stands |
| staff_group | 20 | The same rule differs by group of staff, or by the day asked about |
| clarified | 15 | A later order explains the rule without replacing it |
| not_in_papers | 15 | The right reply is that these papers do not cover it |
| chain_incomplete | 15 | The order that sets the answer is cited but is not here |

**How labels were made.** An AI assistant drafted them by looking at the page pictures, before Patram had read any page. A person is asked to check a sample of 12, listed in `docs/LABEL_CHECK.md`. Until that is done, treat the labels as checked by the assistant only. `LABELS.sha256` was committed before the first model run.

**Holdout.** 40 questions (rent, foreign visits, tours, air tickets, and five not in the papers) stayed unused until the method was final, and were asked once on 24 December 2026. The assistant that wrote the prompts also wrote these questions, so the holdout shows that prompts were not tuned on them. It is not a blind test by a stranger.

**Marking.** Fixed text rules in `scoring.py`. No model judges another model. The rules were made stricter on 23 December 2026, before any model run: a list of old and new values is wrong, and "Rs.1,50,000/-" counts as a number.

**What the holdout cannot show.** Only one of its 40 questions names a past day, four are about part changes, and it covers five subjects. It is reported as plain counts.

**One order taken away.** `removals.psv` lists open questions, a day, and the order to remove. The right reply is that this order is missing. The subject match behind it was set while looking at these orders, so it is a check, not a blind test.

**One command.** `python reproduce.py` prints every number we publish from the saved replies. `python eval/evidence.py` prints what can be checked without Patram.

**Limits we know of.** The questions were written by the project, about subjects chosen because rules there change often. The share of hard questions is higher than in daily work. The links in `gold_orders.psv` cover the orders read by hand, not all 241 files.
