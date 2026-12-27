# Recursive-language-model
1. LLM vs. agent harness:
  An LLM works by predicting the next word or token based on the information it has been given.On its own, it cannot execute code,save files or maintain information outside context window .To perform these tasks, it needs an additional software system called a harness. It gives the model tools, runs its actions, keeps state. In paper it state that a model should fail a task only because it is not capable enough, not because the harness lost state or stopped it too early.

2. Memory as a cache hierarchy:
  The paper compares the system to a computer memory levels: L0: Contains the knowledge already learned by the model.(model weights) L1: Contains the information currently available to the model.(which is the active context) L2: the Python REPL and subagents(working memory outside the context) L3: disk storage for history,memories,skills and prompts.

The model can read and write state outside the instruction it is currently generating.

3. Recursive Language Model(RLM) and the persistent REPL:
  In an RLM, the long input is not pasted into the prompt. It sits in a file or variable, and the model writes python code to search, filter it, and summarize it. It can also call itself on smaller pieces through the rlm function.
This arrangement allows model to store and access information even when it is not present in its current context.

4. Recursive subagents:
  The system has a feature where the main agent can create smaller agents called subagents to do different parts of a task. When the main agent calls the rlm function, a child agent is created with its own context,python environment and history. These agents can work separately while the main agent continues doing its work.They can also communicate with each other and share the results. One example from the paper is the factorio experiment,where the main agent created 633 subagents,but only 7 were running at the same time. Another useful thing is that these agents can continue working in the background even if the user's session gets disconnected.

5. Managing context over long tasks:
  While doing large tasks,the model can collect too much information and its context window may become full(which I found a problem while implementing RLM). To avoid this,the system uses some methods to manage the stored information. Compaction:-Old conversation details are summarized when the context becomes full. The original information is still saved on disk.
  
  Agentic Garbage Collection:-The agent removes old variables and subagents which are not needed anymore, so that memory is not wasted.
  
  Append only History:- The system keeps a record of previous activities instead of replacing them. This also helps to recover the work if a session crashes.
  
  Continual Harness:- It saves useful prompts, memories and instructions in versioned files. These can be used in future runs to improve the system without changing the model weights.
  
  Autonomous Mode:- The agent can continue working on a given task on its own without needing instructions again and again. It stops when the task is completed or when the time or budget limit is reached.

6. Results and limitations:
   The paper reports ARC-AGI-3 going from 30% to 95.5%, and an 85-hour nanoGPT run with 19 validated records. In one Factorio run, the agent found an exploit, used it, and saved it as a reusable skill and this is a limitation that is listed in the paper.They also say models are not trained to use all the harness features well.

Instead of stuffing an entire large document into the prompt, the agent keeps the text in a Python variable (`context`) inside a persistent REPL and writes Python code to inspect, filter, or aggregate it. For messier text tasks, it can also spawn a recursive child agent via `ask_subagent(subtask, data)`.

## Project files

- `llm.py` - OpenRouter API wrapper with retries and token/latency tracking.
- `repl.py` - Persistent Python `exec()` environment with stdout/stderr capture, output truncation, and a 10s timeout.
- `agent.py` - Main agent loop, `ask_subagent()` recursion hook (`max_depth=2`), and JSONL step logging.
- `generate_data.py` - Deterministic script (`seed=42`) that generates the 12 benchmark cases in `data/benchmark.json`.
- `eval.py` - Resumable benchmark runner comparing `baseline_llm`, `llm_repl`, and `rlm_agent`.
- `plot_results.py` - Generates the comparison charts in `figures/` from the JSONL logs.
- `report.md` - Technical note, architecture details, benchmark results, and limitations.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
