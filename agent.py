import json
import os
import re
import signal
import time
import uuid

from llm import call_llm
from repl import PythonREPL

CODE_BLOCK_RE = re.compile(r"```(?:python)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)


def _build_system_prompt(allow_subagents):
    lines = [
        "You solve tasks using a persistent Python REPL.",
        "The full input text is stored in the string variable `context`.",
        "Never dump or paginate through `context` in large slices (e.g. context[:2000]). "
        "Write Python code to search, filter, regex-match, or aggregate it, and print only the matching results.",
        "To run code, output a single ```python code block per turn. Variables persist across turns.",
        "Use print() to see outputs. Long outputs are truncated.",
    ]
    if allow_subagents:
        lines.append(
            "You also have `ask_subagent(subtask, data)` which starts an isolated child agent "
            "on a smaller text slice and returns its answer as a string. Use it for reading or "
            "judgment over messy text, not for counting or math that Python can do directly."
        )
    lines.append(
        "When you have the verified answer, reply in plain text OUTSIDE any code block as: "
        "FINAL_ANSWER: <answer>"
    )
    return "\n".join(lines)


def _log_event(log_path, record):
    if not log_path:
        return
    os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)
    record["ts"] = round(time.time(), 3)
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _extract_code(text):
    match = CODE_BLOCK_RE.search(text)
    return match.group(1).strip() if match else None


def _extract_final_from_code(code):
    lines = [line.strip() for line in code.splitlines() if line.strip()]
    if lines and all(line.startswith("#") or line.startswith("FINAL_ANSWER:") for line in lines):
        for line in reversed(lines):
            if line.startswith("FINAL_ANSWER:"):
                return line.split("FINAL_ANSWER:", 1)[1].strip()
    return None


def _format_repl_result(res):
    parts = []
    if res["stdout"]:
        parts.append(f"STDOUT:\n{res['stdout']}")
    if res["stderr"]:
        parts.append(f"STDERR:\n{res['stderr']}")
    if res["error"]:
        parts.append(f"ERROR:\n{res['error']}")
    if not parts:
        return "(no output - use print() to inspect values)"
    return "\n".join(parts)


def run_agent(
    task,
    context="",
    allow_subagents=True,
    max_steps=8,
    max_depth=2,
    depth=0,
    model=None,
    log_path=None,
    run_id=None,
):
    run_id = run_id or uuid.uuid4().hex[:8]
    start = time.monotonic()
    prompt_tokens = 0
    completion_tokens = 0
    subagent_calls = 0

    initial_vars = {"context": context}

    if allow_subagents:
        def ask_subagent(subtask, data=""):
            nonlocal prompt_tokens, completion_tokens, subagent_calls
            if depth >= max_depth:
                return f"Error: max recursion depth ({max_depth}) reached. Solve directly."

            sub_context = data if isinstance(data, str) else str(data)

            # Pause parent REPL timeout so slow network calls inside a child don't trigger SIGALRM.
            remaining = signal.alarm(0)
            old_handler = signal.getsignal(signal.SIGALRM)
            try:
                child = run_agent(
                    task=subtask,
                    context=sub_context,
                    allow_subagents=allow_subagents,
                    max_steps=max(4, max_steps - 2),
                    max_depth=max_depth,
                    depth=depth + 1,
                    model=model,
                    log_path=log_path,
                    run_id=run_id,
                )
            finally:
                signal.signal(signal.SIGALRM, old_handler)
                if remaining > 0:
                    signal.alarm(remaining)

            prompt_tokens += child["prompt_tokens"]
            completion_tokens += child["completion_tokens"]
            subagent_calls += 1 + child["subagent_calls"]

            _log_event(log_path, {
                "run_id": run_id,
                "depth": depth,
                "event": "subagent_return",
                "subtask": subtask,
                "data_chars": len(sub_context),
                "child_status": child["status"],
                "child_tokens": child["total_tokens"],
            })
            return child["answer"]

        initial_vars["ask_subagent"] = ask_subagent

    repl = PythonREPL(initial_vars=initial_vars)

    preview = context[:300]
    line_count = context.count("\n") + 1 if context else 0
    user_msg = (
        f"Task: {task}\n\n"
        f"`context` stats: {len(context)} chars, {line_count} lines.\n"
        f"Preview:\n{preview}"
    )

    messages = [
        {"role": "system", "content": _build_system_prompt(allow_subagents)},
        {"role": "user", "content": user_msg},
    ]

    answer = ""
    status = "max_steps"
    steps_taken = 0

    for step in range(1, max_steps + 1):
        steps_taken = step
        resp = call_llm(messages, model=model)
        prompt_tokens += resp["prompt_tokens"]
        completion_tokens += resp["completion_tokens"]
        reply = resp["text"]

        messages.append({"role": "assistant", "content": reply})
        code = _extract_code(reply)

        if code:
            fenced_answer = _extract_final_from_code(code)
            if fenced_answer is not None:
                answer = fenced_answer
                status = "ok"
                _log_event(log_path, {
                    "run_id": run_id,
                    "depth": depth,
                    "step": step,
                    "event": "final",
                    "answer": answer,
                    "prompt_tokens": resp["prompt_tokens"],
                    "completion_tokens": resp["completion_tokens"],
                    "latency_ms": resp["latency_ms"],
                })
                break

            exec_res = repl.run(code)
            obs = _format_repl_result(exec_res)
            messages.append({"role": "user", "content": obs})
            _log_event(log_path, {
                "run_id": run_id,
                "depth": depth,
                "step": step,
                "event": "step",
                "code": code,
                "output": obs,
                "truncated": exec_res["truncated"],
                "had_error": exec_res["error"] is not None,
                "prompt_tokens": resp["prompt_tokens"],
                "completion_tokens": resp["completion_tokens"],
                "latency_ms": resp["latency_ms"],
            })
            continue

        if "FINAL_ANSWER:" in reply:
            answer = reply.split("FINAL_ANSWER:", 1)[1].strip()
            status = "ok"
            _log_event(log_path, {
                "run_id": run_id,
                "depth": depth,
                "step": step,
                "event": "final",
                "answer": answer,
                "prompt_tokens": resp["prompt_tokens"],
                "completion_tokens": resp["completion_tokens"],
                "latency_ms": resp["latency_ms"],
            })
            break

        # Recover when the model replies with plain prose instead of code or FINAL_ANSWER.
        nudge = "No ```python block or FINAL_ANSWER: found. Run code or reply with FINAL_ANSWER: <answer>."
        messages.append({"role": "user", "content": nudge})
        _log_event(log_path, {
            "run_id": run_id,
            "depth": depth,
            "step": step,
            "event": "format_retry",
            "reply": reply,
            "prompt_tokens": resp["prompt_tokens"],
            "completion_tokens": resp["completion_tokens"],
            "latency_ms": resp["latency_ms"],
        })

    if status == "max_steps":
        answer = "Max steps reached without a final answer."
        _log_event(log_path, {
            "run_id": run_id,
            "depth": depth,
            "step": steps_taken,
            "event": "max_steps",
        })

    return {
        "run_id": run_id,
        "answer": answer,
        "status": status,
        "steps": steps_taken,
        "subagent_calls": subagent_calls,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "latency_ms": int((time.monotonic() - start) * 1000),
    }


if __name__ == "__main__":
    sample_lines = [f"2026-01-01 INFO item_{i} amount={i}" for i in range(1, 201)]
    sample_lines[137] = "2026-01-01 ERROR item_138 code=ZX-991 amount=500"
    sample_context = "\n".join(sample_lines)

    result = run_agent(
        task="Find the single ERROR line and return its code value only.",
        context=sample_context,
        allow_subagents=True,
        max_steps=5,
        log_path="results/smoke_test.jsonl",
    )
    print(result)