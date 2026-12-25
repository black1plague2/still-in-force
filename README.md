# Still in Force

**Patram reads scanned government orders. You ask a question and pick a day, and you get the rule it finds, the page it comes from, and a warning when an order in between is missing.**

**[Try it in your browser](https://still-in-force-a5wpl23sqa-el.a.run.app)** and **[watch the film](https://youtu.be/_jlVGvL2dG0)** (2 minutes 36 seconds). The page sleeps when nobody uses it, so the first visit takes about 15 seconds. It answers from what Patram said when we ran it. A new question needs Patram on a GPU.

![The app is asked for the laptop price limit on 1 January 2021. It gives no answer, says an order of 27 March 2020 is missing, and shows the page that names it.](docs/pictures/missing_order.png)

## What we found
On 40 new questions, asked once, the same search got **24 right on Patram's reading of the pages and 14 on the text inside the PDFs**. The reader built into Windows got 21. Our own idea, a ledger of which order replaced which, did not help: it got 25, a tie with plain search, and simply taking the newest order first got 27.

Six of every ten pages in these files are pictures with no text inside, so the reading decides what can be found at all.

On ViDoSeek, a public benchmark of slides and reports, Patram got 89 of 150 right, the Windows reader 50 and the text inside the PDFs 43.

What the ledger alone can do is say that an order is missing and name it. It did so in 5 of 10 cases where we took an order away. On 7 held back questions where the order was never in the papers it named none.

| Way of answering | Held back, right of 40 | Used an ended rule | Building questions, right of 80 | Used an ended rule |
|---|---|---|---|---|
| Newest order first | **27** | 4 | 54 | 10 |
| Ledger | 25 | 6 | 63 | 3 |
| Plain search | 24 | 6 | 57 | 10 |
| Plain search, Windows reader | 21 | 5 | 49 | 8 |
| Plain search, text inside the PDFs | 14 | 5 | 27 | 8 |
| All pages in one question | 12 | 7 | 19 | 13 |

The 40 held back questions were asked once, after everything was fixed. They are the real test. The 80 building questions were used to choose the wording, so they flatter every way.

- **Which gaps are clear.** Question by question, Patram's pages alone were right 12 times and the text inside the PDFs alone twice. Against the Windows reader it was 4 to 1, which is too close to call.
- **Why the ledger tied.** Some new orders replace "all existing instructions" without naming one. The ledger only flags those, so it went on trusting the old orders.
- **On a public benchmark** Patram was clearly ahead of both. See the next table.

**ViDoSeek, 150 questions over 680 pages of slides and reports**

| Reader | Right page shown | Right page cited | Answer right | No answer |
|---|---|---|---|---|
| Patram | 139 | **116** | **89** | 12 |
| Reader built into Windows | 141 | 76 | 50 | 51 |
| Text inside the PDFs | 134 | 65 | 43 | 67 |

Search is the same and found the right page about as often for all three. The gain comes after that: Patram answers from the picture of the page, while the other two hand it only their words. Question by question, Patram alone was right 47 times and the Windows reader alone 8 times. We chose the way of asking on 30 other questions first. We mark with fixed rules, so these numbers cannot be set beside the ones the authors of ViDoSeek publish.

Every number, and the mistakes behind them: [docs/RESULTS.md](docs/RESULTS.md). How the questions were made and marked: [eval/README.md](eval/README.md).

## The problem
Government rules change by one order changing another. A later order may replace a whole rule, change one paragraph, or only explain it. The newest paper is often not the full answer.

Take the price limit for an officer's laptop: 70,000 in 2016, 80,000 in 2018, 1,00,000 in 2023 and 1,50,000 since November 2026. In between sits an order of 27 March 2020 that is not on the page where we got the rest. An honest answer for 2021 is "that order is missing", not a guess.

## How it works
```mermaid
flowchart LR
  A[Scanned orders] --> B[Patram 1.5 reads each page]
  B --> C[Patram lists what each order changes, twice]
  C --> D[Plain code applies the changes in date order]
  D --> E[Answer, page and timeline]
```

- **Patram 1.5** does the reading: the words on the page, the order's number and date, and which older order it changes.
- **Two reads must agree.** Each page is asked about its changes with two different prompts. If they disagree, the words printed on the page must settle it. Otherwise the link only warns you and never ends an order.
- **Plain code decides what still stands.** No model guesses which order wins. The code is short: [ledger.py](src/still_in_force/ledger.py).
- **It says no in three ways:** the papers do not cover it, an order in the chain is missing, or an answer has no page that can be checked.

## What is special
- It works from pictures of pages, not only from files with text inside.
- It answers for any day, not only today.
- It can name the order that is missing. In our test it did so in 5 of 10 cases, and it still answered anyway in 2. On the 7 held back questions of that kind it named none.
- When it is not certain, it shows the later order next to the answer, so you can read both.

## Run it
You need Python 3.12.

1. `pip install -r requirements.txt`
2. `python scripts/fetch_orders.py` brings the public orders from the ministry site and checks each file.
3. `python reproduce.py` prints every number we publish from Patram's saved replies. It needs no GPU and not even step 2, and takes a few minutes.
4. `python app/server.py`, then open http://127.0.0.1:8321

To run Patram yourself, start BharatGen's own server for Patram 1.5 on a GPU with 48 GB or more (its own settings need about 33 GB), set `PATRAM_URL` to its address, and run the `read`, `links`, `answer` and `removal` steps of `eval/run.py`. You can then add your own orders in the app.

## Limits
- English text only. Hindi pages are read but not tested.
- An order that says it replaces "all earlier instructions" without naming them is flagged, not applied. This cost the ledger answers on the held back questions. There are 35 such orders here. Applied blindly, they would wrongly end 19 of the 62 orders we checked by hand.
- The app shows saved answers unless Patram is running. A new question needs Patram on a GPU.
- Adding your own orders is built and tested with saved replies. We have not yet tried it with Patram running.
- One file is taken as one order, dated by its first page. Later orders copied into the same file are marked as such.
- An AI assistant drafted the test questions and their labels from the page pictures, about subjects that change often. No person has checked the labels.
- It helps a person find the right paper. It is not legal advice.

## Sources
Orders: Department of Expenditure, Ministry of Finance, doe.gov.in. Public benchmark: [ViDoSeek](https://huggingface.co/datasets/Qiuchen-Wang/ViDoSeek), Apache 2.0. Reader: [Patram 1.5](https://huggingface.co/bharatgenai/Patram1.5-7B) by BharatGen, Apache 2.0.

Our copy of Patram came from [ModelScope](https://modelscope.cn/models/bharatgenai/Patram1.5-7B), because the Hugging Face sign up did not work for us. BharatGen does not link to that copy, so we checked every file we use against the size and hash that BharatGen publishes on Hugging Face, version `02bef1fe`. All of them match. The list is in [gpu/patram15_files.json](gpu/patram15_files.json).

## Licence
Our code and questions: [Apache 2.0](LICENSE). The orders belong to the Government of India and are not copied here, apart from the few pages the app shows first.
