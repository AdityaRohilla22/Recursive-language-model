import argparse
import json
import os
import re
import time
from agent import run_agent
from llm import call_llm

BENCHMARK_PATH = "data/benchmark.json"
RESULTS_PATH = "results/eval_results.jsonl"
TRACES_PATH = "results/eval_traces.jsonl"
MODES = ["baseline_llm", "llm_repl", "rlm_agent"]
INPUT_RATE_PER_1M = 0.02
OUTPUT_RATE_PER_1M = 0.096

def normalize(text):
    s = (text or "").strip()
    s = s.strip("`*'\" \n\r\t.")
    s = re.sub(r"\s+", " ", s)
    return s.lower()


def is_correct(predicted, expected):
    p = normalize(predicted)
    e = normalize(expected)
    if e.isdigit():
        return p.replace(",", "") == e
    return p == e


def estimate_cost(prompt_tokens, completion_tokens):
    return (
        (prompt_tokens / 1_000_000) * INPUT_RATE_PER_1M
        + (completion_tokens / 1_000_000) * OUTPUT_RATE_PER_1M
    )


def run_baseline(case, model=None):
    messages = [
        {
            "role": "system",
            "content": (
                "Answer the task accurately using only the provided text. "
                "End your reply with: FINAL_ANSWER: <answer>"
            ),
        },
        {
            "role": "user",
            "content": f"Task: {case['task']}\n\nContext:\n{case['context']}",
        },
    ]
    resp = call_llm(messages, model=model)
    reply = resp["text"]
    if "FINAL_ANSWER:" in reply:
        answer = reply.split("FINAL_ANSWER:", 1)[1].strip()
    else:
        answer = reply.strip()

    pt = resp["prompt_tokens"]
    ct = resp["completion_tokens"]
    return {
        "run_id": None,
        "answer": answer,
        "status": "ok",
        "steps": 1,
        "subagent_calls": 0,
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "total_tokens": pt + ct,
        "latency_ms": resp["latency_ms"],
    }


def run_one(case, mode, max_steps, model):
    if mode == "baseline_llm":
        return run_baseline(case, model=model)
    allow_subagents = mode == "rlm_agent"
    return run_agent(
        task=case["task"],
        context=case["context"],
        allow_subagents=allow_subagents,
        max_steps=max_steps,
        model=model,
        log_path=TRACES_PATH,
    )


def load_results(path):
    by_key = {}
    if not os.path.exists(path):
        return by_key
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            by_key[(row["case_id"], row["mode"])] = row
    return by_key


def append_result(path, row):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def print_summary(by_key, cases):
    print("\n## Overall Comparison")
    print(f"Reference rate: ${INPUT_RATE_PER_1M:.2f}/1M input, ${OUTPUT_RATE_PER_1M:.2f}/1M output\n")
    print("| Mode | Completed | Accuracy | Prompt Tokens | Completion Tokens | Total Tokens | Avg Latency (s) | Subagent Calls | Est. Cost ($) |")
    print("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")

    for mode in MODES:
        rows = [r for (_, m), r in by_key.items() if m == mode]
        if not rows:
            print(f"| `{mode}` | 0 | - | - | - | - | - | - | - |")
            continue
        correct = sum(1 for r in rows if r["correct"])
        pt = sum(r["prompt_tokens"] for r in rows)
        ct = sum(r["completion_tokens"] for r in rows)
        tt = sum(r["total_tokens"] for r in rows)
        avg_s = (sum(r["latency_ms"] for r in rows) / len(rows)) / 1000.0
        subs = sum(r["subagent_calls"] for r in rows)
        cost = estimate_cost(pt, ct)
        acc = f"{correct}/{len(rows)} ({(correct / len(rows)) * 100:.1f}%)"
        print(f"| `{mode}` | {len(rows)} | {acc} | {pt:,} | {ct:,} | {tt:,} | {avg_s:.2f} | {subs} | ${cost:.4f} |")

    print("\n## Per-Case Results\n")
    print("| Case | Category | `baseline_llm` | `llm_repl` | `rlm_agent` |")
    print("| :--- | :--- | :---: | :---: | :---: |")
    for c in cases:
        cells = []
        for mode in MODES:
            r = by_key.get((c["id"], mode))
            if not r:
                cells.append("-")
            else:
                cells.append("PASS" if r["correct"] else "FAIL")
        print(f"| {c['id']} | {c['category']} | {cells[0]} | {cells[1]} | {cells[2]} |")


def main():
    parser = argparse.ArgumentParser(description="Run RLM benchmark across modes.")
    parser.add_argument("--mode", choices=MODES + ["all"], default="all")
    parser.add_argument("--cases", default="", help="Comma-separated case IDs to run (default: all)")
    parser.add_argument("--max-steps", type=int, default=8)
    parser.add_argument("--delay", type=float, default=2.0, help="Seconds to pause between runs")
    parser.add_argument("--model", default=None)
    parser.add_argument("--summary", action="store_true", help="Print table from saved results only")
    args = parser.parse_args()

    with open(BENCHMARK_PATH, "r", encoding="utf-8") as f:
        cases = json.load(f)

    by_key = load_results(RESULTS_PATH)
    if args.summary:
        print_summary(by_key, cases)
        return

    selected_modes = MODES if args.mode == "all" else [args.mode]
    if args.cases:
        wanted = {cid.strip() for cid in args.cases.split(",") if cid.strip()}
        selected_cases = [c for c in cases if c["id"] in wanted]
    else:
        selected_cases = cases

    for mode in selected_modes:
        for case in selected_cases:
            key = (case["id"], mode)
            if key in by_key:
                print(f"[skip] {case['id']} | {mode}")
                continue

            print(f"[run ] {case['id']} | {mode} ...", flush=True)
            try:
                res = run_one(case, mode, args.max_steps, args.model)
            except Exception as exc:
                print(f"[stop] {case['id']} | {mode} failed: {exc}")
                print_summary(by_key, cases)
                return

            ok = is_correct(res["answer"], case["expected"])
            row = {
                "case_id": case["id"],
                "category": case["category"],
                "mode": mode,
                "expected": case["expected"],
                "predicted": res["answer"],
                "correct": ok,
                "status": res["status"],
                "steps": res["steps"],
                "subagent_calls": res["subagent_calls"],
                "prompt_tokens": res["prompt_tokens"],
                "completion_tokens": res["completion_tokens"],
                "total_tokens": res["total_tokens"],
                "latency_ms": res["latency_ms"],
                "run_id": res["run_id"],
            }
            append_result(RESULTS_PATH, row)
            by_key[key] = row

            tag = "PASS" if ok else "FAIL"
            print(
                f"[{tag}] {case['id']} | {mode} | pred={res['answer']!r} "
                f"| exp={case['expected']!r} | steps={res['steps']} "
                f"| subs={res['subagent_calls']} | tok={res['total_tokens']} "
                f"| {res['latency_ms'] / 1000:.1f}s"
            )
            if args.delay > 0:
                time.sleep(args.delay)

    print_summary(by_key, cases)


if __name__ == "__main__":
    main()