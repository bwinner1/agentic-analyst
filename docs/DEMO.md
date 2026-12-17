# Demo: the Sensor Hero Case

A supplier refused a CHF 18,500 warranty claim, saying sensor S-402 broke because it ran too hot. The evidence is
spread over five departments: a claim letter, sensor logs, the hall climate, maintenance work orders and the
supplier's datasheet. Done by hand this takes an analyst about two hours. The Agentic Analyst answers in about a
minute and a half, and proves every number.

![The hero question answered, about 30 seconds](demo/hero_case.gif)

## How it works

![Architecture](architecture/architecture.png)

For a manager, in four sentences:

1. Four AI agents do the language work: one plans, one reads the PDFs, one writes the analysis code, and one
   audits the result and writes the answer.
2. Plain Python does everything that must be exact. It runs that code offline in a locked sandbox, keeps the clock,
   caps the retries, and checks every number against the code's output or a quoted PDF page.
3. An answer is shown only if every number passes that check. Otherwise the system says it needs an analyst, or
   that the files do not cover the question.
4. One switch moves the models to a server inside the company, and then no data leaves the building.

The diagram is drawn by `docs/architecture/make_architecture.py` (SVG, plus a PNG when Microsoft Edge is
installed). Edit it there, not in an image editor.

## Before you present

```
streamlit run app/Home.py          # opens http://localhost:8501 on the Ask page
```

The app has three pages, in the bar at the top. **Ask** (the first page) asks across several datasets and PDFs at
once; the Hero Case runs there. **Datasets** is the dataset workspace: imported datasets on the left, the chosen one
in the middle with its chart, how it was imported, and **Ask about the data**, a chat with the same analyst agents
about that one dataset. **How it works** shows the architecture, the measured results and the limits.

- `.env` holds `OPENROUTER_API_KEY` for the cloud model, or choose **Local model** in the sidebar.
- Click **Load the Sensor Hero Case**: seven sources from five departments appear, all ticked.
- **Demo replay (offline)** in the sidebar answers the first hero question from a real verified run (98.4 s,
  recorded on 8 Dec 2026), step by step, with its chart, proof and evidence pack, and no network. The page labels
  it as a replay. Every other question still runs live. It is on when no OpenRouter key is set and on the public
  demo; turn it off to run the hero question live, or on if the venue Wi-Fi is unreliable.
- A live run of the hero question takes 70–100 s with the cloud model. Talk through the steps while they tick.

## The three-minute script

| Time | Show | Say |
|---|---|---|
| 0:00 | Ask page, empty | "A supplier refused our CHF 18,500 warranty claim: they say the sensor overheated. The proof is in five departments' files." |
| 0:15 | Click **Load the Sensor Hero Case** | "Quality's claim letter, Production's sensor logs, Facilities' hall climate, Maintenance's work orders, Procurement's datasheet." |
| 0:25 | Click **"Supplier says the sensor broke because it was too hot. True?"** | "The planner picks the files. The reader quotes the datasheet with page numbers. The analyst writes Python, and it runs offline in a locked sandbox." |
| 1:50 | The green verdict | "No. The peak was 71.4 °C, 13.6 °C below the 85 °C limit, and none of 1,273 readings crossed it. The only fault our own records show is mechanical shock at the press mounting, so the next step is to dispute the denial and check the mounting." |
| 2:15 | Open **Proof: 11 of 11 numbers verified** | "Every number on the screen was checked: 11 of 11, each against its line of code or its PDF page. If one fails, the answer is not shown." |
| 2:35 | Download **Evidence pack (PDF)** | "This is what goes to the supplier." |
| 2:45 | The privacy badge and the caption under the answer | "Every call to a cloud model is counted. One switch moves everything to a local server: zero external calls." |
| extra | **Datasets**, a sensor's dataset, **Ask about the data** | If there is time: "Every dataset someone imports gets the same analysts. Ask about one sensor and its numbers are checked the same way." Takes about 20 s live. |

![Sources loaded](demo/1_sources.png)

![The verified answer](demo/2_answer.png)

![Every number with its source](demo/3_proof.png)

![The home page: one dataset and its chat](demo/4_dataset.png)

![A question in the dataset chat, answered live and checked](demo/5_dataset_chat.png)

## Results to quote

From `benchmarks/results/kpi_summary.md`, cloud model `qwen/qwen4-35b-a3b`, run on 8 Dec 2026:

- **Sensor Hero Case (Track A), 10 questions:** 10/10 verdicts correct, 15/15 numbers correct, 100% traceable.
  Median 81 s per answer against two analyst hours by hand. The out-of-coverage question (October, with no data)
  was declined correctly.
- **Public benchmark (Track B, DABStep by Adyen and Hugging Face), 15 tasks, official scorer:** 9/15 correct
  (easy 7/8, hard 2/7), median 61 s.
- Charts for slides: `benchmarks/results/figures/`.

## Questions you may get

- **"What if the model makes up a number?"** It cannot reach the screen. The Check Gate is plain code and compares
  every number in the answer with the values the analysis code computed or a quoted PDF page. A mismatch sends the
  answer back to be rewritten, at most twice, and after that the answer goes to an analyst.
- **"What does it send to the cloud?"** That depends on the privacy level. At `masked`, the models see the dataset
  IDs, column names and the shape of values ("10/05/2004" becomes "dd/dd/dddd"). They never see original file
  names (documents become `doc1`, `doc2`) or descriptions. Of the data itself they see only what the code computed.
  At `schema`, they see even less. With the local backend nothing is sent at all.
- **"Can the generated code do damage?"** It runs in a fresh Windows AppContainer for each run, with no network,
  no other processes, and access only to a read-only copy of the selected files and its own output folder. Python
  checks sit in front of that as a second layer.
- **"Why so slow?"** About 80 s, against two hours by hand. Most of the time goes to the careful audit, and that
  audit is why every number can be trusted.

## Regenerate the assets

```
python -m analyst_agents.replay save analysis_runs/<run_id>     # a new verified run as the demo replay
python docs/architecture/make_architecture.py                   # the diagram
pip install playwright && python docs/demo/capture_demo.py      # screenshots and GIF, driving the installed Edge
                                                                # (one live question; --no-live skips it)
```

`replay save` accepts only a run whose every number passed the Check Gate.
