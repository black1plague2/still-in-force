# Results

**In short.** On 40 held back questions, asked once, the ledger tied with plain search: 25 right against 24, with 6 ended rules each. Newest order first did best, with 27 right and 4 ended rules. The ledger's lead on the questions we built with did not carry over. Patram's reading did: plain search on Patram's pages got 24 right, against 21 on the Windows reader's text and 14 on the text inside the PDFs. On 150 questions of the public benchmark ViDoSeek it was 89, 50 and 43.

Every number here is printed by `python reproduce.py` from the saved replies in `runs/`, except the two marked as not printed. It needs no GPU and takes a few minutes. This page is the one source for the README, the write up, the app and the video.

What decides an answer or a mark was fixed on 24 December 2026, before the held back questions were asked. The fingerprints are in `eval/FROZEN.sha256`.

Two corrections were made after the first freeze and before any held back question was asked. The way that puts all pages in one question had been cut to five page pictures by mistake, and now gets as many pages as fit, as words. That made it worse, not better: 19 right of 80 where the five pictures gave 46. We keep the corrected one. The 46 comes from the code before the correction and is not printed any more. A search word for house rent was taken out, because rent is a held back subject and no open question had called for it.

## Reading

We took 241 listed files with 701 pages. 12 files are repeats of another, which leaves 229 files with 686 different pages, and 410 of those pages are pictures with no text inside. Patram 1.5 read all 701 pages in 14 minutes on one card. No page came back empty, 2 have words it could not read, and 10 were cut off at the length limit. The date is right on 74 of the 75 orders read by hand.

## Links between orders

83 links were read by hand in 75 orders. Patram and the checks name the right older order for 75 of them and get every detail right for 59. Of the 62 orders that no held back question rests on, the ledger agrees with the hand reading on whether the order is in force today for 58. In the other 4 it still trusts an order that has ended. It never ended one that stands. Patram also names links we did not list by hand: of the 191 it gave on those 75 orders, 103 match the hand reading. When its two reads agree, 44 of 62 match.

## Open questions (80, used while building)

These were used to choose the wording, over four rounds that are listed in `eval/try_answers.py`. They flatter every method, so the held back questions below are the real test.

| Way of answering | Right | Right with the right page | Used an ended rule | Refused wrongly, of 62 |
|---|---|---|---|---|
| Ledger | 63 | 59 | 3 | 7 |
| Plain search | 57 | 51 | 10 | 6 |
| Newest order first | 54 | 49 | 10 | 8 |
| All pages in one question | 19 | 0 | 13 | 4 |
| Plain search, Windows reader | 49 | 43 | 8 | 12 |
| Plain search, text inside the PDFs | 27 | 19 | 8 | 34 |

Side by side with plain search, the ledger alone is right 6 times and plain search alone 0 times. The gap is 7.5 points, with a 95% interval from 0 to 15.

## One order taken away (10 cases)

The order that ruled on a day is removed, and the question is asked again. The right reply is that an order is missing, with its date. The ledger did this 5 times of 10 and gave an answer anyway 2 times. The way with all pages in one question noticed once and could not name the order. Plain search and newest order first have no means to say so.

## Held back questions (40, asked once)

Fixed before asking:

* The main measure is right answers on the questions that have an answer in the papers, the ledger against plain search, question by question. "Clearly ahead" needs at least 6 to 0 or 8 to 1 among the questions that only one of them gets right. Ended rules used come second.
* Questions with no answer in the papers, or with an order missing, are shown on their own. Only the ledger and the way with all pages in one question are able to say that an order is missing, so the other ways cannot score there.
* What the held back questions are: whole subjects that were never used to choose a wording or a rule. They were written by the same hands as the open ones. The hand read links of their 13 orders were counted in the totals above, and a check that the ledger raises no false doubt was once made with hand read links on all answerable questions. Patram was never asked one of them.

### What came out

| Way of answering | Right, of 40 | Right, of the 28 with an answer | Right with the right page | Used an ended rule | Refused wrongly, of 28 |
|---|---|---|---|---|---|
| Newest order first | 27 | 23 | 22 | 4 | 0 |
| Ledger | 25 | 21 | 18 | 6 | 0 |
| Plain search | 24 | 20 | 16 | 6 | 0 |
| Plain search, Windows reader | 21 | 17 | 14 | 5 | 4 |
| Plain search, text inside the PDFs | 14 | 9 | 8 | 5 | 11 |
| All pages in one question | 12 | 10 | 1 | 7 | 2 |

**Main measure.** On the 28 questions with an answer, the ledger alone was right once and plain search alone never. That is a tie by the rule above. Against newest order first, the ledger alone was right once and newest first alone 3 times.

**Second measure.** The ledger and plain search used 6 ended rules each. The ledger gave no gain here.

**Missing orders.** None of the 7 held back questions about a missing order was marked right for the ledger. In 5 it said the papers do not cover the question, which is safe but does not name the order. In 2 it answered from another order.

**Reading.** All of these use the same plain search. Patram's pages gave 24 right, the Windows reader 21, the text inside the PDFs 14. Question by question, Patram's pages alone were right 12 times and the text inside the PDFs alone twice, a gap that chance alone would give about once in 80 times. Against the Windows reader it was 4 to 1, which is too close to call. This comparison was not the main measure we fixed beforehand, so we report it as a second finding. On the 80 open questions it was 31 to 1 and 12 to 4.

### Where the ledger went wrong

* **An order that replaces everything at once.** Do official air tickets still earn mileage points? The ledger answered yes from `doe_006` page 1. The right answer is no, from `doe_004` page 2. The same happened on buying a ticket directly from the airline (`doe_014` page 1). The newer order says it is issued "in supersession of all existing instructions on the subject" and names none of them. Our rule only flags such an order, because applying it blindly would end orders that still stand. So the ledger went on trusting the old ones. Newest order first got both right.
* **A rate that needs two orders.** What is the house rent allowance rate in an X class city today? Every way that searches Patram's pages answered 24%, from `doe_114` page 1 or `doe_109` page 5. The right answer is 30%, because both orders raise the rate once dearness allowance crosses 50%, and another order shows that it has. The Y and Z class questions failed in the same way.
* **An older order nobody linked.** Is the Cabinet Secretary's approval still needed for a late foreign visit proposal? The ledger answered yes from `doe_095` page 1. The right answer is no, from `doe_090` page 1, a later order that does not mention the first.

* **A wrong rate for a past day.** This one is from the app, not from the held back questions. For dearness allowance on 5th Pay Commission scales in 2024 it shows 412%. The hand reading says 443% from January 2024. We left it as it is.

No prompt, rule or mark was changed after these answers were seen.

### What a blind rule would have done

This was counted after the held back run, on open orders only, and it changed nothing. 35 of the 239 orders with a readable date say they replace all earlier instructions and name none. A rule that simply believed them would end 27 of the 62 orders above: 8 that have ended and 19 that still stand. So the words cannot be applied blindly, and flagging them is the safer choice, though it cost answers here.

## On a public benchmark

[ViDoSeek](https://huggingface.co/datasets/Qiuchen-Wang/ViDoSeek) (Apache 2.0) asks questions over slides and reports, many of them about charts and pictures. We took 150 questions from 38 documents by a fixed random seed. Each search runs over all 680 pages. It has no replaced rules, so it says nothing about the ledger. Run once, on 25 December 2026.

| Reader | Right page shown | Right page cited | Answer right | No answer |
|---|---|---|---|---|
| Patram | 139 | **116** | **89** | 12 |
| Reader built into Windows | 141 | 76 | 50 | 51 |
| Text inside the PDFs | 134 | 65 | 43 | 67 |

As shares, with a 95% interval that resamples whole documents: answer right 59.3% (51 to 68) for Patram, 33.3% (26 to 41) for the Windows reader, 28.7% (21 to 37) for the text inside the PDFs. Question by question, Patram alone was right 47 times against 8 for the Windows reader, and 51 against 5 for the text inside the PDFs.

**What the gap is made of.** The right page was shown about as often for all three, so search is not the reason. Patram answers from the picture of the page. The other two give words, and Patram answers from those. So this measures reading and answering from the picture together.

**Way of asking.** Our page question was written for orders, so three ways were tried first on 30 questions from 8 other documents. The rule was set beforehand: the most right answers over all three readers together. A short neutral question got 42 of 90, our own page question 29, and several pages in one question 7. The first was used.

**Marking.** Fixed rules, no model as judge. An answer is right when at least 80% of the words of the true answer are in it, or when it is a clean piece of the true answer. The authors mark with a language model, so our numbers cannot be set beside theirs.

## Time and cost

The minutes come from the clock of the run on 24 December 2026, so they are not printed from saved replies. The cost per page is worked out from them.

Reading 701 pages took 14 minutes on one RTX PRO 6000 card at 3.19 USD an hour. That is about 20 minutes and 1.06 USD for 1,000 pages, without the 7 or 8 minutes a start takes.
