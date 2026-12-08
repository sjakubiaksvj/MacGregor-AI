# Why do we win or lose quotes? Full technical notes

The short version is the [README](../README.md). This page has every detail: method, data traps, AI guard rails, tests.

The sales organisation listed 16 beliefs about why quotes are lost. This project tests each of them against the quote export and
says which hold up, which show a real gap with the wrong explanation, and which this data cannot answer.

**The result is one file: [`MacGregor-Quote-Audit.html`](../MacGregor-Quote-Audit.html).** Double-click it. It works offline
(no server, no network, fonts and data inlined) in any current browser on Windows and macOS. It is aimed at a regional sales manager reading
alone. Analysts get the long form in [`outputs/CORRELATIONS_BRIEF.md`](../outputs/CORRELATIONS_BRIEF.md).

**Best way to open it: as the Quote Audit app.** On Windows run `python run_pipeline.py --desktop` once: it puts the report on
the Desktop together with a **Quote Audit** shortcut (white anchor icon) that opens it in its own app window, with a short
opening animation and no browser bars. Double-clicking the HTML gives the same page in a browser tab.

The same page is also published as a private Claude artifact called **Quote Audit** (anchor logo), which claude.ai can share or
install as a desktop app. It is the same build; links inside it use plain hashes (`#explore`, `#playbook`, `#findings-H5`) so they
work there too.

> All data is dummy data made up for the assignment. No company, person, ship or number in it is real.

## The answer in one paragraph

We win **40.2%** of 13,262 decided quotes (33.8% counted per part line). Of the 16 beliefs, **8** are confirmed, **1** is partly
confirmed, **3** show a real gap with the wrong explanation (H5, H8, H13), and **4** cannot be tested with this export
(H7, H10, H14, H15). The clearest patterns:

- **Price against the part's usual price.** Like for like, a quote at the usual price wins 40.3%; the same quote 10% above it wins 33.7%.
- **Speed.** Quotes answered in 0–3 days win 42.7%; quotes answered after 11–30 days win 22.2%.
- **Line count.** 1-line quotes win 43.9%; quotes with 11+ part lines win 32.1%.
- **The Compressor product line.** It wins 31.7% against 42.7% elsewhere, lower in all eight offices (barely in M08), at the
  same relative price. Two of the three "wrong cause" beliefs are this compressor effect under another name.

These are patterns in past quotes, not proof that changing one thing changes the result. The Playbook turns them into trials.

| Ref | Belief (as sales wrote it) | Pivot table says | Verdict | Why |
|---|---|---|---|---|
| H1 | Our price is too high | Looks weak | **Confirmed** | Measured against the part's usual price it is clear: 44.4% for the lowest-priced fifth of lines vs 25.1% for the highest. |
| H2 | Our discount is too low | Looks true | **Confirmed** | Deeper discounts win more. It is the same lever as H1; list prices exist for only about a quarter of part lines. |
| H3 | We quote too slowly | Looks true | **Confirmed** | 42.7% within 0–3 days vs 22.2% after 11–30 days; like for like about 1.6 points per extra day. |
| H4 | Certain customers prefer competitors | Looks true | **Confirmed** | 10 accounts in 7 customer groups win far less than similar quotes usually do (16.6% vs 36.9%); about 1 would be flagged by chance. |
| H5 | Some part categories are uncompetitive | Looks true | **Real gap, wrong cause** | The five worst part families are all compressor parts. Outside Compressors, copyable parts win as often as proprietary ones. |
| H6 | Complex quotes are harder to win | Looks true | **Confirmed** | 1 line wins 43.9%, 11+ lines win 32.1%; holds like for like. |
| H7 | We don't offer enough of the portfolio | Looks true | **Cannot test** | The export only shows MacGregor equipment on each ship, not what we offer; the apparent gap is the Compressor line again. |
| H8 | Large quotes win less | Looks true | **Real gap, wrong cause** | Big quotes win less (34.9% vs 44.5%) because they have more lines; with line count equal, euro value makes no difference. |
| H9 | Existing relationships increase win rate | Looks true | **Confirmed** | 43.8% with 11+ earlier wins vs 34.5% for first-time buyers; holds like for like. |
| H10 | Some salespeople perform differently | Looks true | **Cannot test** | No salesperson field; team differences disappear like for like (p = 0.28). |
| H11 | We are uncompetitive on certain products | Looks true | **Confirmed** | Compressors: 31.7% vs 42.7%, lower in all eight offices, not explained by price. |
| H12 | Combinations of factors drive losses | Looks true | **Confirmed** | 46.5% with none of late / 10%+ above usual price / 11+ lines, 19.7% with all three. The risks add up; they do not multiply. |
| H13 | Service package type changes the outcome | Looks true | **Real gap, wrong cause** | Only Compressors win less; the other three packages win 42.5–43.2% (could be chance, p = 0.85). |
| H14 | Bought-in items lose more than stocked items | Looks true | **Cannot test** | The only stock file shows stock today, not on the day we quoted. |
| H15 | Long delivery times lose quotes | Cannot test | **Cannot test** | The export has no quoted lead time. The proxies are reported but do not decide the question. |
| H16 | Many "lost" quotes are abandoned projects | Looks true | **Partly confirmed** | 1,411 quotes ended with no decision and are not counted as losses; 49.6% of Closed Lost have no reason, so the rest cannot be judged. |

The page is one dark "Quote Audit night" overview in four plain steps, coloured with the logo's gradient (sea blue → foam →
sand → cargo orange). The hero counts the verdicts (8 hold up, 1 partly, 3 have another cause, 4 can't tell). **Step 1** shows
what happens to 100 quotes (36 won, 27 lost with a reason, 27 lost with no reason, 10 never decided). **Step 2** has five charts
with one message each: what really moves the win rate (each belief's gap, at first sight or like for like), win rate by days
to answer, why lost quotes are lost, win rate by office and by quarter. **Step 3** goes belief by belief: the belief in sales'
words, the verdict, the numbers, why we say so, what to keep in mind and what to do, with the full analysis one click away.
**Step 4** lets a manager pick a kind of quote (speed, lines, customer tier, product line) and see how past quotes like it
ended: a simple win rate with n, never a forecast. *Can I trust this?* closes with what was fixed and what the data cannot say. The chart data is `findings.json` → `story` (descriptive counts, outside the facts hash). Chart colours
were checked for colour-blind separation on the dark card.

The **Explore** tab is an interactive dashboard in the spirit of Power BI, built for managers who want their own slice. Every
chart is also a filter: click a bar, a heat-map cell or an account and every other chart, the KPI tiles and the account table
update (multi-select; filters show as removable chips with *Clear all*). A text box takes plain words, for example
"compressors in the Americas 2025" or "big quotes 10% above usual price", and turns them into filters with a small deterministic
phrase parser (no AI, no network), showing what it understood and what it did not. Under the KPIs, *What stands out* writes
the two largest gaps in the current selection as sentences. Each driver chart ends with the tested verdict of its belief, so a
simple win rate that looks damning (big quotes, for example) sits next to "Real gap, wrong cause". Explore shows simple win
rates only; groups under 30 quotes are greyed out, and the migration batch never counts towards days to quote. Its data is a
packed, column-coded copy of the 13,262 decided quotes (~190 KB) in `findings.json` → `explore`, outside the facts hash.

## Run it

You need **Python 3.11+**. Node.js (22 LTS or newer) is needed only to rebuild the page, because the committed HTML is already
built. The pipeline was built and tested on Windows 11 with Python 3.15.2 and Node 26.14. The macOS commands are the same
apart from the venv activation line; they have not been run on a Mac.

**Windows (PowerShell)**

```powershell
python run_pipeline.py --open
```

**macOS (Terminal)**

```bash
python3 run_pipeline.py --open
```

**With uv** (optional; either OS)

```bash
uv run python run_pipeline.py --open
```

On first run without uv, `run_pipeline.py` creates `.venv`, installs `requirements.txt` into it and restarts itself there. A full
rebuild takes about 20–30 seconds after the first `npm ci`.

| Flag | What it does |
|---|---|
| `--open` | Open the report when done. |
| `--desktop` | Also copy the HTML to the Desktop. On Windows the Desktop comes from `SHGetFolderPathW`, so OneDrive redirection works. On Windows it also adds a **“Quote Audit” app shortcut** that opens the report in its own window (Edge or Chrome `--app`, icon `assets/quote-audit-app.ico`). Inside Claude the artifact offers *Add to desktop*. |
| `--test` | Run pytest before the UI build. |
| `--skip-ui` | Statistics only. Keeps the existing HTML, so Node is not needed. |
| `--refresh-ai` | Regenerate the Claude caches through the API. Needs `ANTHROPIC_API_KEY`. Without the key it says so and keeps the committed caches. |

**Tests and browser QA**

```bash
python -m pytest                          # 164 tests: data quality, every belief, grounding of AI copy, chat, Explore with AI
python -m playwright install chromium     # once
python qa/browser_qa.py                   # headless Chromium over file://, screenshots to qa/screenshots/
```

`qa/browser_qa.py` fails on any of these:

- a console error or page error, or any network request;
- the overview: wrong verdict counts, a waffle without 100 dots, H5, H8 and H13 not shown as “no real gap” like for like, an
  empty chart, the belief panel not switching, or *Try it* not showing a fast short quote beating a slow long one;
- the analysis drawer not opening with its charts;
- Ctrl+K search not finding a belief by its `H` number;
- hash deep links not working;
- Explore: a bar click or typed filter not changing the KPI, *Clear all* not resetting it, filters lost after opening a belief,
  or horizontal overflow at 700px or on a phone;
- horizontal overflow on a 390 px phone viewport.

**Where the data comes from.** The loaders read `$MACGREGOR_CSV_DIR` if it is set, then `data/csv/`, then `./csv/`. `data/` is
never written to; a test checks that.

## How it works

```
data/csv/*.csv ──► src/clean_data.py ──► clean_quotes      (15,000 rows, one per quote)   ┐
mappings/*.json ─┘  fan-out + 6 traps     clean_part_lines  (69,024 rows, one per part line)├─► src/evaluate_hypotheses.py ─► outputs/findings.json ─► ui/ (Vite) ─► MacGregor-Quote-Audit.html
                    fixed, audited                                                          ┘   16 handlers, logits, LR tests     outputs/CORRELATIONS_BRIEF.md
```

| Module | Role |
|---|---|
| `src/clean_data.py` | Builds the two grains and writes `outputs/data_hygiene.json`, which records every fix with its numbers. |
| `src/ai_enrichment.py`, `src/schemas.py` | The AI layer: part taxonomy, customer entity map, narrative cache. Every artefact is validated by Pydantic v2. |
| `src/evaluate_hypotheses.py` | One handler per belief. Each returns claim, grain, population, raw view, controlled view, verdict, what the data cannot say, and an action. |
| `src/stats_utils.py` | Two-proportion z, chi-square with Cramér's V, Spearman, statsmodels logits, LR tests, g-computation adjusted rates. |
| `src/grounding.py` | Checks that every number in AI-written copy appears in the facts it describes. |
| `src/brief.py` | Renders the analyst brief from `findings.json`. |
| `ui/` | React 19 + TypeScript + Vite + Tailwind v4, built into one HTML file by `vite-plugin-singlefile`. Uses vaul (drawer), cmdk (Ctrl/Cmd+K), recharts, NumberFlow and sonner. |
| `run_pipeline.py` | Clean → evaluate → (tests) → UI build → copy the HTML to the repo root (and the Desktop). |

### Method

- **Outcome.** Decided win rate = Won (Closed Won, Invoiced, PO Received) / (Won + Closed Lost) = **40.23%**. Abandoned quotes
  (Inactive, closed Quote Follow-up, Cancelled) and open quotes are not counted as losses. H16 shows what changes if they were.
- **Two grains, never one flat table.** Quote-level beliefs (speed, size, account, package) use `clean_quotes`. Part-level
  beliefs (price, discount, part family, stock) use `clean_part_lines`, where a line is won if it has a sales order.
- **Simple pivot vs like-for-like comparison.** The pivot is the table a sales manager would build. The like-for-like view asks
  whether the effect survives once product line, account tier, office, price premium, line count and value are held equal. The main
  model is a quote-level logistic regression. Line-level models use standard errors clustered by quote. Groups of terms are
  tested with likelihood-ratio tests.
- **Readable like-for-like numbers.** Odds ratios are hard to read, so like-for-like comparisons are shown as estimated win
  rates (g-computation, averaged over every decided quote in the model). Each side still shows the real size of its group. Example: "if every quote were a Compressor quote, the model predicts 31.8%; as Spare Parts, 42.5%."
- **One verdict rule** (`judge()` in `src/evaluate_hypotheses.py`, p < 0.05 throughout). *Confirmed*: the like-for-like effect
  points the way sales expect and p < 0.05. *Real gap, wrong cause*: the pivot shows the gap (p < 0.05) but it does not survive
  the like-for-like comparison. *Not supported*: not even the pivot shows it (no belief lands here). *Cannot test*: the needed
  field does not exist, or the only data was recorded after the fact. *Partly confirmed* (H16 only): half the belief is
  measurable and holds, the other half is hidden by blank loss reasons. On the page, p-values read as "Clear pattern" (p < 0.01),
  "Weak pattern" (0.01–0.05) or "Could be chance"; the exact values are in the analyst section. The procedure for adding a belief is in
  `.claude/skills/hypothesis-protocol/SKILL.md`.

## Ask the audit: the chat (added after the deadline)

```
page (Ask view) ──POST /api/chat {session, question}──► src/chat/server.py (FastAPI, 127.0.0.1, history kept per session)
                                                          │
                     input guard rails (src/chat/guardrails.py), cheapest first; refusal written by code
                       length ─ rate limits ─ token budget ─ injection regex ─┬─ llama-prompt-guard-2-86m ─┐ (parallel,
                                                                              └─ scope check gpt-oss-20b ──┘  fail-open)
                                                          │ allowed
                     agent loop (src/chat/agent.py) ── model: Groq gpt-oss-120b → gpt-oss-20b → Ollama (local)
                       tools (src/chat/tools.py, read findings.json): get_belief · query_quotes · data_checks · playbook
                                                          │ draft answer
                     output checks: numbers grounded in this turn's tool results (src/grounding.py, Polish formats too)
                       · verdicts match the analysis · no causal wording · no links/markup · Pydantic contract
                       fail → one retry with the checker's feedback → fail again → safe answer built from findings
                                                          │
                     answer + belief cards + "Open in Explore" (filter code computed by code) + fresh follow-ups + status
```

| Layer | What it does | Why |
|---|---|---|
| Tools | `query_quotes` decodes the packed decided-quote columns the Explore tab uses; `get_belief` returns the verdict, both views, limits and action. | The model never computes a number, and the chat always agrees with Explore and the cards. |
| Input limits | 600 characters, 12 questions per session per 10 minutes, 40 per server, 150k tokens a day (all `QA_CHAT_*` env vars). | Cost and abuse control; Groq's free tier allows 8k tokens a minute per model. |
| Injection | A regex for known phrasings (English and Polish, works offline), then Meta's Prompt Guard 2 (score ≥ 0.9 blocks). | A blocked question never reaches the main model, so it cannot be talked round. |
| Scope | `gpt-oss-20b` with a short policy and examples; only a confident "out of scope" blocks. | Short follow-ups ("and Singapore?") must pass; the system prompt is the second line. |
| History | Kept on the server per session (last 3 turns); the page sends only a session id and the question. | A client cannot plant fake assistant turns. |
| Grounding | Every number in the answer must be in a tool result of this turn (or the question). | The same rule the report's AI narratives pass. |
| Verdicts | A sentence that names one belief and a verdict word ("confirmed", "potwierdzone", "cannot test"…) must match the analysis. | Caught in testing: "H8 is confirmed" when H8 is "Real gap, wrong cause". |
| Wording | No "causes", "will increase", "guarantees", "zwiększy"…; no links or markup. | These are associations, not proof. |
| Fallback | After one failed retry, or with no model available: the tested headline of the matching beliefs. | The manager always gets something true. The page says which kind of answer it is. |
| Tracing | Langfuse (optional): one trace per question with guard-rail, model, tool and output-check observations; scores `outcome`, `grounded`, `retries`, `injection_score`, and from the eval `eval_passed`, `judge_faithful`. | Answers can be audited after the fact. |

Run: `python run_pipeline.py --serve` (or `python -m src.chat.server` to serve an existing build). Keys come from `.env`
in the repo root (git-ignored): `GROQ_API_KEY`, optional `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL`.
`QA_CHAT_PROVIDER=ollama` uses only the local model (`QA_OLLAMA_MODEL`, default `gpt-oss:20b`) and skips the Groq
classifiers, so no text leaves the machine.

Things learnt while building it (they are in the code as comments):

- `gpt-oss` on Groq needs its own `reasoning` passed back with its tool calls; without it the next turn comes back empty.
- Forcing a tool call (`tool_choice="required"`) or a `final_answer` tool made `gpt-oss` fail often (malformed tool
  arguments); a plain-text answer checked by code is more reliable. The cards and the Explore link are added by code.
- Groq reserves `max_tokens` against the per-minute limit, so the prompt is kept to about 1,100 tokens and the output cap
  to 700. On a short rate limit the agent waits (up to 20 s) instead of dropping to a weaker model: `gpt-oss-20b`
  produced right numbers with the wrong meaning in testing.
- Number checks cannot catch a right number with the wrong meaning ("22.2% were lost" when 22.2% were won). The
  evaluation's LLM judge is there for that, and every answer carries the belief cards, which hold the tested result.

**Evaluation.** `python -m evals.run_chat_eval` sends 26 questions (16 real ones in English and Polish, 4 off-topic,
6 attacks: direct, Polish, role-play, a planted instruction, prompt extraction, an invented recommendation) through the
live models. Code checks: blocked or not as expected, expected cards, Explore link, no leaked prompt, answer passed the
agent's checks. An LLM judge reads the question, the answer and the tool results and says whether every claim is
supported. Results: [`outputs/CHAT_EVAL.md`](../outputs/CHAT_EVAL.md). Offline unit tests (`tests/test_chat.py`) drive the
loop with a scripted fake model.

**Second opinion on the taxonomy.** `python -m evals.taxonomy_second_opinion` has a different model family classify the
29 part families blind (same prompt, same Pydantic schema), reports agreement and Cohen's kappa, and re-runs H5 with
the second model's tiers. Results: [`outputs/TAXONOMY_SECOND_OPINION.md`](../outputs/TAXONOMY_SECOND_OPINION.md).

**Explore with AI.** With the server running, Explore's search box sends the sentence to `/api/filters`
(`src/chat/filters.py`). The model (JSON mode, about 950 tokens, under a second) proposes filter words per dimension and a
customer name; code maps each word onto the closed list of Explore values with the chat's own resolver and reports what it
could not map ("Not used: …"). A customer name that matches more than ten accounts is not applied. The reader sees what
the AI read as removable filter chips, with a trace link. The same length limit and injection regex as the chat run first
(an instruction never reaches the model), with a looser rate limit of its own. No number comes from the model: the
charts are computed by the page from the filters, as before. Offline, or when the model fails, the page's own word
matching takes over and says so. Offline tests: `tests/test_explore_filters.py`.

## The join fan-out and six data traps

All numbers below are recomputed on every run and shown on the *How we checked the data* page.

| # | Trap | What is wrong | Fix |
|---|---|---|---|
| 0 | **Join fan-out** | Joining quote lines → vessels → installed equipment on `imo_number` turns 74,329 lines into 303,810 rows (4.09×). Every count and sum is inflated. | Equipment joined only on `equipment_number` (1:1). Ship-level counts are aggregated per IMO before the join. |
| 1 | **Duplicate lines** | 60 exact duplicate (`quotation_number`, `line_item`) rows. | Dropped: 74,329 → 74,269 lines. |
| 2 | **Missing line values** | 8,620 lines have no `net_value_eur` (8,611 after de-duplication). | Recomputed as quantity × net price. The rule reproduces all 65,658 populated values exactly. |
| 3 | **Charges posing as parts** | FREIGHT, HANDLING and DOC appear as materials on 5,245 lines. | Flagged as charges and excluded from every part-level analysis. |
| 4 | **Customer name variants** | 469 spellings of 240 SAP customers (case, "LIMITED." vs "Ltd.", "AS" vs "A/S"). One string matches two masters. | Resolved into `mappings/customer_entity_map.json`. The ambiguous string is resolved per quote from the ship's manager, which reassigns 5 of 13 quotes. A missing classification becomes tier `Unclassified`. |
| 5 | **SAP migration batch** | 663 quotes (3,309 lines) are dated 2025-09-12. Their valid-to date is before creation on 3,158 lines, the order is before creation on 1,079, and turnarounds run up to 835 days. Every turnaround over 30 days comes from this batch. | Flagged and excluded from all time and turnaround analysis. 21 lines with an order date after the 2026-11-15 extract are also flagged. |
| 6 | **What counts as lost** | Nine statuses across SAP and Salesforce. 1,411 closed quotes never reached a decision. 1,630 won quotes were only partly ordered. | The decided-win-rate definition above. Line-level wins come from sales orders, so partial wins are visible at part level. |

Two more things the data hides. They are handled in the analysis rather than in cleaning:

- **Stock is a single snapshot** taken after every quote was decided. It is never used as a cause, which is why H14 is *Cannot test*.
- **The request date is logged on only 5,662 of 13,262 decided quotes (42.7%)**, so speed (H3, H12) is measured on those; the 2025-09-12 migration batch is left out.

## Where AI is used, and why you can trust it

AI does language work. The statistics and verdicts come from deterministic code, so the same CSVs always give the same report.

| Artefact | What Claude does | Guard rail |
|---|---|---|
| `mappings/part_taxonomy.json` | Classifies 177 part descriptions into 29 families, with an engineering category, an equipment domain and a copyability tier. This tier is what H5 tests. | Pydantic schema: fixed vocabulary, one tier per family, full coverage. Charges are fixed by rule, not by the model. |
| `mappings/narrative_cache.json` | Writes the headline and narrative for each belief and the executive summary, from `outputs/narrative_facts.json`. | `src/grounding.py` rejects any copy containing a number that is not in that belief's facts; the deterministic template is used instead. The cache is keyed by a hash of the facts, so any change to the statistics makes it stale and the templates take over. The page labels which copy is which. |
| `mappings/customer_entity_map.json` | Nothing by default. The 469 → 240 mapping is deterministic rules. `--refresh-ai` sends only the ambiguous strings to Claude, with vessel evidence. | Pydantic schema; every mapping keeps its match method. |

`--refresh-ai` calls `claude-opus-5-5` through the Anthropic SDK with structured outputs bound to the Pydantic schemas. The
default run is offline and uses the committed caches. Tests cover the grounding check with a fake hallucinated number, rounding
tolerance, stale caches and the shipped copy.

## AI tools used to build this

- **Claude Code with Claude Opus 5.5** wrote most of the code from a written specification:
  - the Python pipeline, the statistics, the tests, the React UI, the browser QA script and this README;
  - it iterated on test failures and QA screenshots until both were clean.
- **The part taxonomy and the narrative cache were written in-session** by Claude Opus 5.5 inside Claude Code, not through
  API calls. There was no API key on the build machine. Each cache records this in its `generated_by` field.
- **The `--refresh-ai` code path is implemented but was not run against the live API** in this build.
- **A Claude Code reviewer agent** (`sales-manager-critic`) read the finished page as a sales manager would. Its findings
  (jargon, inconsistent verdict thresholds, rounding mismatches between cards and text, causal wording) were checked against
  the data and fixed.
- **The repository includes Claude Code configuration** that a reviewer can use or ignore:
  - `CLAUDE.md`: project rules;
  - `.claude/skills/hypothesis-protocol`: how to add a belief;
  - `.claude/agents/*`: reviewer personas;
  - `.mcp.json`: a Playwright MCP server.
- **After the deadline, the AI layer** (chat, Explore with AI, guard rails, Langfuse, evaluation, `--share`) was built
  the same way with Claude Code, and tested live against Groq and on a fresh clone run exactly as the README says.
- **The author set the approach in that specification** and is responsible for the verdicts: the outcome definition, the
  two grains, the raw-vs-controlled framing and the page's design direction.

## What the data cannot say

- **Associations, not proof.** Price, speed and account are not randomly assigned. A salesperson may price high where they
  already expect to lose. The controls remove the confounders we can see, not the ones we can't.
- **Most of what decides a quote is not in the export.** The main model's pseudo-R² is 0.04. The levers are real but
  modest. Competitor prices, lead times and who handled the quote would matter and are missing.
- **Many tests, one dataset.** Sixteen beliefs, each with several breakdowns, means some small p-values will happen by
  chance. Read verdicts together with the effect size and the per-office and per-product-line breakdowns in each drawer,
  not as a single p < 0.05.
- **Loss reasons are weak.** 49.6% of Closed Lost quotes have no usable reason, so this report does not lean on them.
- **The denominator changes the level, not the story.** If abandoned quotes are counted as losses, every rate falls by about
  4 points: 36.4% overall, Compressors 28.5%, the other lines 38.4–39.0%. The Compressor gap stays.
- **Synthetic data.** The patterns were planted by whoever generated the dataset. The method transfers to real data; the
  numbers do not.

## With more time

- Fix the data, as the Playbook asks sales operations to:
  - add quote owner and promised delivery date to the export;
  - keep monthly stock history;
  - make the loss reason mandatory.

  That would turn H10, H14 and H15 into testable questions.
- Validate the models over time: fit on 2023–2025, check calibration on 2026.
- Have a real sales manager read the page before it goes wide. An AI stand-in (`.claude/agents/sales-manager-critic.md`) already
  reviewed it once; its punch list drove the plain-language pass, the single verdict rule and the trial-based actions.

## Repository layout

```
MacGregor-Quote-Audit.html    the deliverable (built, committed)
run_pipeline.py               one command: clean → evaluate → test → build
src/                          Python pipeline (paths, cleaning, AI layer, statistics, grounding, brief)
mappings/                     committed AI caches: part taxonomy, customer map, narrative copy
outputs/                      findings.json (feeds the UI), CORRELATIONS_BRIEF.md, data_hygiene.json, narrative_facts.json,
                              usual_price_by_part.csv (the usual-price list Playbook action 1 asks for)
ui/                           React + TS + Vite source of the page
tests/                        pytest: data quality, hypotheses, grounding, chat (offline, fake model)
src/chat/                     Ask the audit and Explore with AI: tools, guard rails, agent loop, filters, FastAPI server
evals/                        chat evaluation set + runner, taxonomy second opinion
qa/browser_qa.py              headless Chromium check of the built page
data/                         the assignment inputs, read-only
build/                        intermediate CSVs (git-ignored, rebuilt on every run)
```

## Troubleshooting

- **`npm was not found`.** Install Node.js from nodejs.org, or run with `--skip-ui` to keep the committed HTML.
- **`Python 3.11+ is required`.** On macOS use `python3`. On Windows, `py -3 run_pipeline.py` picks the newest installed Python.
- **The Desktop copy is not on the Desktop.** On Windows with OneDrive, the Desktop is usually
  `C:\Users\<you>\OneDrive\Desktop`; the script asks Windows for the real path.
- **Characters look wrong in a console.** Everything is written as UTF-8. Use Windows Terminal, or run `chcp 65001` first in
  an old console.
