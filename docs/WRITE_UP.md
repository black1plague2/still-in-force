# Still in Force

On 40 new questions, asked once, the same search got **24 right on Patram's reading of the pages and 14 on the text inside the PDFs**. The reader built into Windows got 21. Our own idea, a ledger of which order replaced which, did not help: it got 25, a tie with plain search, and simply taking the newest order first got 27. On 150 questions of a public benchmark, Patram got 89 right, the Windows reader 50 and the PDF text 43.

## 1. Problem
A clerk with a folder of old orders has one question: what is the rule today? Orders change other orders. Some replace a whole rule, some change one paragraph, some only explain. Search finds pages that match the words. It does not know which page is dead.

A real case: an order of 2018 gives 60 days to send in any travel claim. An order of 2021 makes it 180 days, but only for the journey home on retirement. "Newest wins" would give a tour claim 180 days. "First match wins" would give a retired person 60. Both are wrong.

The pages are hard too. We took all 241 order files the Department of Expenditure lists on our subjects, 701 pages. 12 files are repeats, which leaves 686 different pages, and 410 of them are pictures with no text inside. A normal PDF reader can see the page that holds the answer for only 22 of our 90 answerable questions.

Reading alone does not solve it. We let the page reader built into Windows read all 701 pages. It could read the right number for 32 of the 38 open questions whose answer is a number. Yet plain search on its text put a replaced order in front of the model for 22 of 62 open questions, and "newest first" for 24.

## 2. Approach
**Patram 1.5 reads.** For each page it gives the text. For each order it gives the number, date and start date. Then it lists which older order each page changes, how, and in which paragraph. We ask that last question twice with two different prompts. It runs with BharatGen's own launch script and settings. Our copy came from ModelScope, because sign up on Hugging Face failed; every file matches the hash BharatGen publishes there.

**Plain code decides.** A ledger joins each change to the order it names. The number and date it prints must fit. Orders do cite each other wrongly: the 2018 laptop order gives the wrong year in the number of the 2016 one. Only that kind of slip is joined, by the date, and shown as not matching. If the two reads differ, the link warns but never ends an order. The code then works out what stood on any day, paragraph by paragraph. An explanation of a replaced order ends with it.

**It refuses in three ways.** The papers do not cover the question. An order in the chain is missing, and we name it when the links show it. Or an answer comes back without a page that can be checked, and is not shown. The second one matters most: the 2023 laptop order replaces one of 2018 and one of March 2020. The second is not in the papers, so for a day in 2021 we say so instead of quoting 2018.

## 3. How we tested
- **Own set:** 120 questions on 241 public orders, written from the page pictures and locked with a hash before any model run. 90 have an answer, 30 should be refused. 40 were held back and asked once. Only one of those 40 names a past day, so our claim about any day rests on the 18 open questions that do. The held back set covers five subjects, so we give plain counts for it.
- **Public set:** 150 ViDoSeek questions (Apache 2.0), picked by a fixed random seed. 38 documents, 680 pages. It checks reading and citing, and has no replaced rules. The way of asking was chosen on 30 other questions.
- **One order taken away:** we remove the order that ruled on a day, ask about that day, and see if its absence is noticed. The truth is known without a hand label.
- **Six ways of answering**, same search: PDF text, the page reader built into Windows, and on Patram's reading plain search, newest first, all pages in one question, and the ledger. Patram answers from the page pictures, one page at a time. Plain search, newest first and the ledger ask the same page question. Only the choice of pages and of the final answer differs.
- **Wording** was chosen on the 80 open questions over four rounds, so those scores flatter every way. Prompts, rules and marking were fixed before the held back run.
- **Marking** by fixed rules, no model as judge. An answer that lists old and new values together is wrong. Intervals resample whole subjects, because questions on one subject are alike.

## 4. Results
**Main finding.** How the pages are read decides the most. Question by question, Patram's pages alone were right 12 times and the PDF text alone twice. Against the Windows reader it was 4 to 1, too close to call. The ledger did not help: it tied with plain search, with 6 ended rules each, and its lead on our own building questions did not carry over.

**Public benchmark.** Of 150 ViDoSeek questions Patram got 89 right (59%), the Windows reader 50 (33%) and the PDF text 43 (29%). It cited the right page for 116, 76 and 65. Question by question, Patram alone was right 47 times and the Windows reader alone 8 times. Search showed the right page about as often for all three, so the gain comes from answering from the picture of the page.

| Way of answering | Held back, right of 40 | Used an ended rule | Building questions, right of 80 | Used an ended rule |
|---|---|---|---|---|
| Newest order first | **27** | 4 | 54 | 10 |
| Ledger | 25 | 6 | 63 | 3 |
| Plain search | 24 | 6 | 57 | 10 |
| Plain search, Windows reader | 21 | 5 | 49 | 8 |
| Plain search, text inside the PDFs | 14 | 5 | 27 | 8 |
| All pages in one question | 12 | 7 | 19 | 13 |

- With links read by hand and Windows text, the ledger showed no replaced order on the 62 open questions, as it is built to do, and the right page on 55. Plain search showed the right page on 56.
- Links: Patram and the checks name the right older order for 75 of 83 links read by hand, with every detail right for 59. On whether an order is in force today, the ledger agrees with the hand reading for 58 of 62 orders and never ended one that stands.
- One order taken away, noticed and named: ledger 5 of 10, every other way 0. With links read by hand the ledger rule alone names 7 of 10 and raises no false doubt on our 90 answerable questions. Before we built this test it named none.
- 1,000 pages take about 20 minutes and 1.06 USD on one RTX PRO 6000 GPU, without the start.

## 5. Where it fails
- **An order that replaces everything at once.** Do official air tickets still earn mileage points? The ledger said yes from `doe_006` page 1. The answer is no, from `doe_004` page 2. That order replaces "all existing instructions on the subject" and names none, so our rule only flagged it. Counted afterwards on open orders: 35 orders here speak like that, and believing them blindly would end 19 of 62 checked orders that still stand.
- **A rate that needs two orders.** House rent allowance in an X class city: the ledger said 24% from `doe_114` page 1. It is 30% now, because dearness allowance has crossed 50%.
- **An older order nobody linked.** Is the Cabinet Secretary's approval needed for a late foreign visit proposal? The ledger said yes from `doe_095` page 1. The answer is no, from `doe_090` page 1.
- **Whole order never seen.** On 7 held back questions whose order is not in the papers, the ledger never named it. In 5 it said the papers do not cover it, and in 2 it answered from another order.
- The source site lists some orders twice or under another order's title, and swaps day and month in some old dates. We use the date printed on the page.
- An AI assistant drafted the questions and labels from the page pictures, and no person has checked them. They are on subjects that change often, so real daily questions may be easier.

## 6. Earlier work
[Controlling Authority Retrieval](https://arxiv.org/abs/2604.14488) and [work on German statutes](https://arxiv.org/abs/2605.23497) show that search returns replaced law. [LawInForce](https://aclanthology.org/2026.aacl-long.42/) tests this on US rules, and [SAT Graph RAG](https://arxiv.org/abs/2505.00039) keeps versions of laws in a graph. They start from clean text where the versions are already known. Indian office orders have no joined version, so we read the chain out of the orders themselves, from pictures, down to single paragraphs. And we try to name the order that is missing.

## 7. Next
An order that replaces all earlier instructions would end an older one only if the two subject lines match, both come from the same branch, and no later order cites the older one as still standing. The test: 30 new questions by someone who has not seen our failures, locked before any run, asked once. Then Hindi versions of the same orders, more ministries, and a check that warns which older orders a new draft would change.
