# Ask the audit: a grounded chat over the Quote Audit (design)

Date: 2026-12-07. Branch `v2-chat`. The submitted version (`main`, 3 Dec) stays untouched.

## Why

The walkthrough is for an AI Engineer role. The submitted report uses AI only offline (cached taxonomy and narratives,
never run through an API). The chat shows the production side: a tool-using agent, guard rails, limits, tracing and an
evaluation set, while keeping the report's promise that every number comes from the deterministic analysis.

## Goals

- A sales manager types a question ("Do compressors really lose?", "Win rate for big quotes in the Americas 2025?") and
  gets a short plain answer plus the things from the page that answer it: belief cards (click opens the analysis drawer)
  and a link into Explore with the filters set.
- Every number in an answer is computed by code (tools over `findings.json`), and checked by `src/grounding.py` before it
  is shown. Failed check: one retry with feedback, then a safe fallback built from the findings.
- Guard rails: input length, per-session rate limit, daily token budget, prompt-injection classifier, scope check,
  structured final answer (Pydantic), no causal claims, only existing belief ids, no links or markup from the model.
- Tracing in Langfuse (local instance, optional): one trace per question with session, tool calls, guard-rail
  decisions and scores. No keys: tracing is off and nothing breaks.
- An evaluation set (normal, out-of-scope and adversarial questions) with a runner that writes a results table.

## Non-goals and anti-goals

- The offline HTML must keep working by double-click with no network. The chat is an optional mode; on `file://` it
  explains how to start the server. Anti-goal: breaking the offline report or its tests.
- The chat never computes, estimates or predicts numbers itself, and never gives a verdict the analysis did not give.
- No RAG/embeddings: 16 beliefs and tabular data do not need them; numbers must come from code anyway.
- No TOON/JSON measurement (user decision).

## Approaches considered

1. Whole findings summary in the prompt. Simplest, but several thousand tokens per question (Groq free tier: 8k tokens
   per minute) and no way to answer slice questions.
2. **Agent with tools (chosen by the user).** Short belief catalogue in the prompt; tools return compact facts; code
   computes every number; the grounding check covers the answer.
3. RAG with embeddings. Rejected: overkill for 16 items, and numbers still need code.

## Design

- `src/chat/` package: `config.py` (limits, models), `llm.py` (OpenAI-compatible clients for Groq and Ollama, fallback
  chain, Langfuse wrapper), `tools.py` (get_belief, query_quotes, data_checks, playbook, final_answer), `guardrails.py`
  (input checks, prompt guard, scope check, output checks), `agent.py` (tool loop), `server.py` (FastAPI on 127.0.0.1:
  serves the report and `/api/chat`, `/api/health`).
- Models: Groq `openai/gpt-oss-120b` first; local Ollama model as fallback (`QA_CHAT_PROVIDER=ollama` forces local, so no
  data leaves the machine). Guard classifiers: Groq `llama-prompt-guard-2-86m` and `gpt-oss-20b` (fail-open, logged;
  the prompt and output checks are the second line).
- `query_quotes` decodes the same packed columns as the Explore tab, so the chat and Explore always agree.
- The agent ends by calling `final_answer(answer, beliefs, explore_filters, follow_ups)`; arguments are validated by
  Pydantic.
- UI: new "Ask" view in the existing React app. Empty state: centred input on the logo gradient, nothing else (example questions were dropped for a calmer start;
  follow-up chips stay under answers). Past conversations are kept in the browser (localStorage, last 30), listed in a
  sidebar with "New chat"; each conversation is its own server session.
  Conversation: user bubble right, answer card left with belief mini-cards, "Open in Explore", follow-up chips and a
  small line saying the numbers were checked (or that a safe fallback was used), model and time.
- `python run_pipeline.py --serve` builds as usual and starts the server.

## Left to the builder

Exact limits, prompt wording, the number of eval cases, styling details within the "Quote Audit night" rules.
