import json
import os
from collections import defaultdict
import matplotlib.pyplot as plt
RESULTS_FILE = "results/eval_results.jsonl"
SMOKE_FILE = "results/smoke_test.jsonl"
OUT_DIR = "figures"
MODES = ["baseline_llm", "llm_repl", "rlm_agent"]
CATS = ["aggregation", "multi_hop", "temporal", "cross_doc"]
IN_RATE = 0.02 / 1_000_000
OUT_RATE = 0.096 / 1_000_000


def load_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def plot_smoke_curve(smoke_rows):
    by_run = defaultdict(list)
    for r in smoke_rows:
        rid = r.get("run_id")
        if rid and r.get("prompt_tokens") is not None:
            by_run[rid].append((r["step"], r["prompt_tokens"]))

    if not by_run:
        return

    # Prefer the documented before/after runs if present; otherwise plot the latest 2 runs.
    if "c9d84fca" in by_run and "e1b234d7" in by_run:
        selected = [
            ("c9d84fca", "Before fix (c9d84fca)", "o"),
            ("e1b234d7", "After fix (e1b234d7)", "s"),
        ]
    else:
        rids = list(by_run.keys())[-2:]
        markers = ["o", "s"]
        selected = [(rid, f"Run {rid}", markers[i % 2]) for i, rid in enumerate(rids)]

    fig, ax = plt.subplots(figsize=(7, 4))
    max_step = 1
    for rid, label, marker in selected:
        pts = sorted(by_run[rid])
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        max_step = max(max_step, max(xs))
        ax.plot(xs, ys, marker=marker, linewidth=2, label=label)

    ax.set_title("Smoke Test: Prompt Tokens per Step")
    ax.set_xlabel("Step")
    ax.set_ylabel("Prompt Tokens")
    ax.set_xticks(range(1, max_step + 1))
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(f"{OUT_DIR}/smoke_test_tokens.png", dpi=200)
    plt.close(fig)


def plot_accuracy_by_cat(rows):
    active_modes = [m for m in MODES if any(r["mode"] == m for r in rows)]
    by_mc = defaultdict(list)
    for r in rows:
        by_mc[(r["mode"], r["category"])].append(r["correct"])

    fig, ax = plt.subplots(figsize=(8, 4.5))
    width = 0.25
    x_base = list(range(len(CATS)))

    for idx, mode in enumerate(active_modes):
        offsets = [x + (idx - (len(active_modes) - 1) / 2) * width for x in x_base]
        vals = []
        for cat in CATS:
            items = by_mc.get((mode, cat), [])
            vals.append((sum(items) / len(items) * 100) if items else 0)
        bars = ax.bar(offsets, vals, width=width, label=mode)
        for bar, cat in zip(bars, CATS):
            items = by_mc.get((mode, cat), [])
            txt = f"{sum(items)}/{len(items)}" if items else "-"
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 2, txt, ha="center", fontsize=8)

    ax.set_title("Accuracy by Task Category")
    ax.set_ylabel("Accuracy (%)")
    ax.set_ylim(0, 118)
    ax.set_xticks(x_base)
    ax.set_xticklabels(CATS)
    ax.grid(axis="y", alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(f"{OUT_DIR}/accuracy_by_category.png", dpi=200)
    plt.close(fig)


def plot_tokens_and_cost(rows):
    active_modes = [m for m in MODES if any(r["mode"] == m for r in rows)]
    pt_vals, ct_vals, in_cost, out_cost = [], [], [], []

    for mode in active_modes:
        m_rows = [r for r in rows if r["mode"] == mode]
        pt = sum(r["prompt_tokens"] for r in m_rows)
        ct = sum(r["completion_tokens"] for r in m_rows)
        pt_vals.append(pt / 1000)
        ct_vals.append(ct / 1000)
        in_cost.append(pt * IN_RATE)
        out_cost.append(ct * OUT_RATE)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 4.2))

    ax1.bar(active_modes, pt_vals, label="Prompt")
    ax1.bar(active_modes, ct_vals, bottom=pt_vals, label="Completion")
    ax1.set_title("Total Tokens (Thousands)")
    ax1.set_ylabel("Tokens (k)")
    ax1.grid(axis="y", alpha=0.3)
    ax1.legend()

    ax2.bar(active_modes, in_cost, label="Input ($0.25/1M)")
    ax2.bar(active_modes, out_cost, bottom=in_cost, label="Output ($2.00/1M)")
    ax2.set_title("Estimated Cost (USD)")
    ax2.set_ylabel("USD ($)")
    ax2.grid(axis="y", alpha=0.3)
    ax2.legend()

    fig.tight_layout()
    fig.savefig(f"{OUT_DIR}/tokens_and_cost.png", dpi=200)
    plt.close(fig)


def plot_latency(rows):
    active_modes = [m for m in MODES if any(r["mode"] == m for r in rows)]
    fig, ax = plt.subplots(figsize=(7.5, 4.2))

    for i, mode in enumerate(active_modes):
        secs = [r["latency_ms"] / 1000 for r in rows if r["mode"] == mode]
        ax.scatter([i] * len(secs), secs, alpha=0.55, s=35)
        mean_s = sum(secs) / len(secs)
        ax.hlines(mean_s, i - 0.18, i + 0.18, colors="black", linewidth=2)
        ax.text(i + 0.21, mean_s, f"avg {mean_s:.1f}s", va="center", fontsize=8)

    ax.set_title("Per-Case Wall-Clock Latency")
    ax.set_ylabel("Latency (seconds)")
    ax.set_xticks(range(len(active_modes)))
    ax.set_xticklabels(active_modes)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(f"{OUT_DIR}/latency_by_mode.png", dpi=200)
    plt.close(fig)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    eval_rows = load_jsonl(RESULTS_FILE)
    smoke_rows = load_jsonl(SMOKE_FILE)

    plot_smoke_curve(smoke_rows)
    if eval_rows:
        plot_accuracy_by_cat(eval_rows)
        plot_tokens_and_cost(eval_rows)
        plot_latency(eval_rows)
    print(f"Saved figures to {OUT_DIR}/")


if __name__ == "__main__":
    main()