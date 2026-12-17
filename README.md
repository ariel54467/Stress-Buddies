# Stress Buddies · Bilingual study assistant

Upload lecture slides, take a quiz and trace each answer back to the page it came from. Stress Buddies helps students at National Tsing Hua University review material in English, Traditional Chinese or a mix of both.

[Run locally](#quick-start) · [Try a sample lecture](#try-a-sample-lecture) · [Explore the models](#how-it-works) · [Review the evaluations](#results) · [Run the tests](#run-checks)

**Can the app find the right slide?** On 126 questions across three sample lectures, Qwen3 embeddings ranked a correct page first **89.7%** of the time, compared with **61.1%** for BM25 keyword search. [Compare all retrieval methods](reports/results/notes_retrieval_results.md). The quick start uses a lighter hashing model. To try Qwen3, switch the [embedding setting](#configuration-and-privacy).

![Stress Buddies quiz with the lecture selector, question type, round length, and an operational amplifier question from page 3](docs/images/quiz.png)

## Follow one answer through the app

- **Generate a question.** The [Python quiz generator](src/stressbuddies/notes/quiz.py) keeps the source page with each question. Try “What is slew rate?” in Chat with the sample lecture and check the citation on page 13.
- **Schedule a review.** The FastAPI backend tracks recall with LightGBM and mastery with Bayesian Knowledge Tracing. A student who has mastered a topic can still need a reminder after a long break.
- **Check the experience.** The [browser test](scripts/e2e_ui.py) drives the Next.js app through an upload, a quiz and a citation check. The local setup works without a GPU or an API key.

## Quick start

Install [uv](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org/) with npm. The project uses Python 3.12 and was tested with Node.js 22. The repository includes the recall and mastery models, plus three sample lectures.

### 1. Clone and install

```sh
git clone https://github.com/ariel54467/stress-buddies.git
cd stress-buddies
uv sync --locked
```

The first install can download several gigabytes of Python packages, including PyTorch. You can skip dataset downloads and training to try the app.

### 2. Start the API

Create a file named `.env` in the repository root with these three lines. This setup keeps quiz generation and search local, uses SQLite, and requires sign-in for personal data.

```dotenv
STRESSBUDDIES_LLM=offline
NOTES_EMBEDDER=hashing
AUTH_REQUIRED=true
```

Run the API from the repository root and leave this terminal open.

```sh
uv run --locked --env-file .env uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Check [API health](http://127.0.0.1:8000/health) for `"status": "ok"` and the active models. The [interactive API docs](http://127.0.0.1:8000/docs) list the endpoints and request formats.

### 3. Start the web app

Open a second terminal in the repository root.

```sh
cd app
npm ci
npm run dev -- --hostname localhost
```

Open **[localhost:3000](http://localhost:3000)** and create a local account. The Next.js app forwards `/api` requests to FastAPI on port 8000.

## Try a sample lecture

1. Open **Quiz** and choose [`data/samples/opamp.pdf`](data/samples/opamp.pdf). Leave **Max questions per page** at 2. The offline quiz maker generates 16 questions from this lecture.
2. Choose **Mixed** and **Up to 5 questions**. Select an answer and press **Check**. The feedback shows the source page, your estimated recall, and your mastery of that topic.
3. At the end of the round, expand an answer to review the explanation. **Retry missed** gives you another attempt at just the questions you missed.
4. Open **Chat** and ask *What is slew rate?* In the local demo, the app quotes the definition from **page 13**. Select the citation to see the passage.
5. Visit **Progress** for a breakdown by topic and **Today** for a suggested study session. You can set an exam date or change the interface language in **Me**.

For more examples, try [Laplace transforms](data/samples/laplace.pdf) for formulas and [hashing](data/samples/hashing.pdf) for Chinese and English terminology.

<details>
<summary>Quiz settings, scanned slides, and troubleshooting</summary>

- **Question pool vs. round length.** Choose a limit of 1 to 4 saved questions per page. A round draws from those saved questions. Filtering by lecture or question type can shorten the round. Correctly answered questions rest for 30 minutes.
- **Rebuilding a quiz.** Select one PDF, open **Quiz maker**, and choose **Rebuild quiz**. The app keeps past attempts. If no replacement questions pass validation, it keeps the previous set. Rebuilding unchanged material offline can produce the same questions.
- **PowerPoint and scans.** Export one slide per PDF page, preferably with selectable text. The default upload limit is 30 MB. **Me → My lecture notes** lists pages that used OCR or had no readable text. Check formulas and diagrams against the original slide.
- **Chinese OCR.** Selectable Chinese text works directly. For scans, put [Traditional Chinese](https://github.com/tesseract-ocr/tessdata_fast/raw/refs/heads/main/chi_tra.traineddata) or [Simplified Chinese](https://github.com/tesseract-ocr/tessdata_fast/raw/refs/heads/main/chi_sim.traineddata) language files alongside `eng.traineddata` in `.venv/share/tessdata/`, or point `TESSDATA_PREFIX` at the directory containing them. Existing uploads retain their original extracted text.

</details>

## How it works

**From PDF to question.** The [notes pipeline](src/stressbuddies/notes/) extracts text, keeps page numbers, and groups passages by topic. The [quiz maker](src/stressbuddies/notes/quiz.py) builds questions from definitions, formulas, worked examples, and R console output. It checks for duplicate prompts, equivalent numeric choices, invalid answer keys, and answers exposed in the prompt. Uploaded code is never executed.

**From answer to review.** Each attempt records the concept, timestamp, correctness, and response time. Two models use that history to answer different questions.

| Question | Model | How the app uses it |
| --- | --- | --- |
| Can I recall this today? | [LightGBM](src/stressbuddies/forgetting/) | Ranks topics by predicted recall, with fading topics first. |
| Have I learned this concept? | [Bayesian Knowledge Tracing](src/stressbuddies/tracing/) | Updates mastery after each answer and identifies weak topics. |

The [coach](src/stressbuddies/coach.py) combines review priorities, recent progress, check-ins, and exam timing to suggest a session or a break. A topic can have high mastery and still be due for review after a long gap.

## Configuration and privacy

Edit the root `.env` and restart the API to change the demo. See [`.env.example`](.env.example) for all options.

| Goal | Setting |
| --- | --- |
| Search across languages | Set `NOTES_EMBEDDER=qwen3-0.6b`. The first use downloads about 1.2 GB. Keyword search works best when the question and slide share words. |
| Enable Claude | Set `STRESSBUDDIES_LLM=auto` and provide `ANTHROPIC_API_KEY` to the API. Claude can write explanations, generate quizzes, and check short answers. |
| Use PostgreSQL with pgvector | Run `docker compose up -d db` and set `DATABASE_URL` to the local development URL in [`.env.example`](.env.example). |
| Point the web app at a different API | Set `API_URL` in `app/.env.local` and restart Next.js. See the [example](app/.env.example). |

The server stores extracted text, embeddings, quiz questions, and study history. It discards the uploaded PDF. Removing a lecture deletes its indexed content and questions while retaining learning history. Chat history stays in the browser tab. Mood tracking is opt-in.

**When Claude is enabled**, the API can send lecture content, chat messages, and submitted answers to Anthropic. Keep credentials out of Git. Before sharing a deployment, follow the [class beta guide](docs/beta_guide.md) for sign-in, invitations, and hosting.

## Results

These are offline evaluations. They describe model performance on the listed datasets. The effect on students’ exam results has yet to be measured.

| Task | Evaluation | Result |
| --- | --- | --- |
| [Find the right slide](reports/results/notes_retrieval_results.md) | 126 English, Chinese, and mixed-language questions on three sample lectures | Qwen3 found a correct page first **89.7%** of the time, compared with **61.1%** for BM25. |
| [Predict recall](reports/results/forgetting_results.md) | Duolingo, last 10% of reviews by time | LightGBM log loss **0.3005**, compared with **0.3154** for the average prediction. Lower is better. |
| [Trace mastery](reports/results/tracing_results.md) | ASSISTments 2009, unseen students and new concepts | BKT with a personalized starting estimate reached **0.704 AUC**, compared with **0.678** for a shared starting estimate. |
| [Classify chat mood](reports/results/mood_text_results.md) | GoEmotions test split, grouped into five states | Fine-tuned multilingual MiniLM reached **0.684 macro-F1**. The demo uses keyword rules unless trained weights are available. |

**Quiz coverage.** The offline generator produced 51 questions across 32 of 36 content pages in the three sample PDFs, including seven multiple-choice questions. This measures coverage. Review the cited page when an answer seems ambiguous.

**Known limitations.** The [recall model](reports/phase1_m2_m3_forgetting.md) learned from language practice, so its suggested review dates can be too early or too far away for lecture material. The [retraining](reports/phase4b_retrain.md) and [adaptive coaching](reports/phase4c_bandit_coach.md) experiments used simulated students. The Claude integration has automated tests with simulated responses.

### Does combining retrieval methods help?

On the same 126 questions, Qwen3 alone ranked a correct slide first **89.7%** of the time. Combining Qwen3 with BM25 reduced that figure to **71.4%**. The [breakdown by language](reports/results/notes_retrieval_results.md) shows the largest drop on Chinese questions, from **81.0% to 54.8%**. These results cover three lectures and measure whether search found a supporting slide. They do not measure whether a generated answer is correct.

## Development

| Directory | Contents |
| --- | --- |
| [`app/`](app/) | Next.js, React, TypeScript, and Tailwind CSS |
| [`api/`](api/) | FastAPI routes, authentication, database, and model services |
| [`src/stressbuddies/`](src/stressbuddies/) | PDF processing, retrieval, quiz generation, learning models, and coaching |
| [`data/`](data/) · [`models/`](models/) | Sample lectures, dataset sources, trained artifacts, and fallback behavior |
| [`scripts/`](scripts/) · [`tests/`](tests/) | Training, evaluation, beta tools, API tests, and browser checks |
| [`notebooks/`](notebooks/) · [`reports/`](reports/README.md) | Worked examples, experiment results, and design decisions |

<details>
<summary>Call the quiz API directly</summary>

For the local demo, sign in with `POST /auth/login` and use the returned `token` as a bearer token. The following Python example uses the account and lecture from the walkthrough. Run it in a Python session started with `uv run python` from the repository root.

```python
from getpass import getpass

import requests

base = "http://127.0.0.1:8000"
client = requests.Session()
login = client.post(f"{base}/auth/login", json={
    "username": input("Username: "),
    "password": getpass(),
})
login.raise_for_status()
account = login.json()
client.headers["Authorization"] = f"Bearer {account['token']}"
user = {"user_id": account["user_id"]}

quiz = client.get(f"{base}/quiz/next", params={**user, "n": 5, "kind": "mcq"})
quiz.raise_for_status()
for item in quiz.json()["items"]:
    print(item["question_id"], item["question"], item["options"])
```

Omit `kind` for a mixed round or use `short` for short answers. An empty list means no matching questions are currently due or available.

| Action | Endpoint |
| --- | --- |
| Upload a lecture | `POST /documents` with multipart fields `user_id`, `file`, and optional `course` |
| Generate questions | `POST /documents/{document_id}/quiz` with `user_id`, optional `per_page`, and `regenerate` |
| Check and record an answer | `POST /quiz/answer` with `user_id`, `question_id`, and either `choice` (0–3) or `answer` (text) |
| Ask about a lecture | `POST /chat` with `user_id`, `message`, and optional `document_ids` |
| Inspect learning history | `GET /mastery`, `GET /next_reviews`, or `GET /progress` with the `user_id` query parameter |

</details>

### Run checks

From the repository root, run the Python tests and the web app checks.

```sh
uv run --locked pytest
npm --prefix app run lint
npm --prefix app run build
```

With both servers running against a disposable database, run the [browser walkthrough](scripts/e2e_ui.py). It creates a test account, uploads sample PDFs, completes a quiz, checks citations, and deletes the test account. It uses Edge, Chrome, or Playwright Chromium.

```sh
uv run --with playwright python scripts/e2e_ui.py
```

<details>
<summary>Reproduce the ML experiments</summary>

Run these from the repository root. They download training data and model candidates, then regenerate files in `models/` and `reports/`. See the [dataset guide](data/README.md) and [model inventory](models/README.md) for details.

```sh
uv run python scripts/download_data.py
uv run python scripts/prepare_data.py
uv run python scripts/train_forgetting.py
uv run python scripts/train_tracing.py
uv run python scripts/train_mood.py
uv run python scripts/eval_retrieval.py
```

Use `uv run --with pgserver python scripts/test_postgres.py` to run the API tests against PostgreSQL.

</details>

<details>
<summary>Research references</summary>

See the [reading notes](docs/reading_notes.md) for explanations of the learning models and links to their implementations.

- Settles & Meeder (2016). *A Trainable Spaced Repetition Model for Language Learning.* ACL. Data: doi:10.7910/DVN/N8XJME
- Corbett & Anderson (1995). *Knowledge tracing: Modeling the acquisition of procedural knowledge.*
- Piech et al. (2015). *Deep Knowledge Tracing.* NeurIPS.
- Pavlik, Cen & Koedinger (2009). *Performance Factors Analysis.*
- ASSISTments 2009-2010 skill builder data (corrected), Heffernan & Heffernan (2014).
- FSRS algorithm: open-spaced-repetition / fsrs4anki wiki.
- Demszky et al. (2020). *GoEmotions: A Dataset of Fine-Grained Emotions.* ACL.
- Reimers & Gurevych (2020). *Making Monolingual Sentence Embeddings Multilingual using Knowledge Distillation.* EMNLP (the multilingual MiniLM).
- Qwen Team (2025). *Qwen3 Embedding: Advancing Text Embedding and Reranking Through Foundation Models.* Technical report (the served notes search model).
- Chen et al. (2024). *BGE M3-Embedding: Multi-Lingual, Multi-Functionality, Multi-Granularity Text Embeddings Through Self-Knowledge Distillation.*
- Wang et al. (2024). *Multilingual E5 Text Embeddings: A Technical Report.*
- Robertson & Zaragoza (2009). *The Probabilistic Relevance Framework: BM25 and Beyond.*
- Li, Chu, Langford & Schapire (2010). *A Contextual-Bandit Approach to Personalized News Article Recommendation.* WWW (LinUCB).
- Li, Chu, Langford & Wang (2011). *Unbiased Offline Evaluation of Contextual-bandit-based News Article Recommendation Algorithms.* WSDM.
- Swaminathan & Joachims (2015). *The Self-Normalized Estimator for Counterfactual Learning.* NeurIPS (SNIPS).
- Cormack, Clarke & Büttcher (2009). *Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods.* SIGIR.

</details>
