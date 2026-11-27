"""Графіки додаткових досліджень: PNG та векторні SVG."""

from argparse import ArgumentParser
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .extended_analysis import read_csv

COLORS = {"tree": "#505962", "A": "#00778b", "B": "#a95414"}
LABELS = {"tree": "Дерево", "A": "Варіант А", "B": "Варіант Б"}


def save(fig, folder, name):
    for suffix in ("png", "svg"):
        fig.savefig(folder / f"{name}.{suffix}", dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def sensitivity(folder, rows):
    fig, ax = plt.subplots(figsize=(7.8, 4.1), layout="constrained")
    for variant in ("A", "B"):
        selected = sorted((r for r in rows if r["servers"] == "64" and r["kind"] == "local"
                           and r["jobs"] == "48" and r["policy"] == "fifo"
                           and r["variant"] == variant), key=lambda r: int(r["shortcut_rounds"]))
        ax.plot([int(r["shortcut_rounds"]) for r in selected],
                [float(r["mean_rounds"]) for r in selected], marker="o",
                color=COLORS[variant], label=LABELS[variant])
    reference = next(r for r in rows if r["servers"] == "64" and r["kind"] == "local"
                     and r["jobs"] == "48" and r["policy"] == "fifo")
    baseline = float(reference["mean_rounds"]) - float(reference["mean_delta_vs_tree"])
    ax.axhline(baseline, color=COLORS["tree"], linestyle="--", label="Дерево, FIFO")
    ax.set(xlabel="Раунди обслуговування блока додатковим каналом",
           ylabel="Раунди повного відновлення", title="64 сервери · 48 локальних передач · 12 сценаріїв")
    ax.set_xticks([1, 2, 3, 4, 6, 8])
    ax.legend()
    ax.grid(alpha=0.25)
    save(fig, folder, "sensitivity")


def costs(folder, rows):
    fig, ax = plt.subplots(figsize=(7.8, 4.1), layout="constrained")
    for variant in ("A", "B"):
        selected = [r for r in rows if r["variant"] == variant]
        ax.plot([int(r["servers"]) for r in selected],
                [float(r["conditional_extra_length"]) for r in selected],
                marker="s", label=LABELS[variant], color=COLORS[variant])
    ax.set(xlabel="Кількість серверів", ylabel="Додаткова довжина, умовні одиниці",
           title="Те саме число портів — різна довжина за заданого розміщення")
    ax.set_xscale("log", base=2)
    ax.set_xticks([16, 32, 64, 128, 256, 512], labels=[16, 32, 64, 128, 256, 512])
    ax.legend()
    ax.grid(alpha=0.25)
    save(fig, folder, "costs")


def failures(folder, rows):
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.9), layout="constrained")
    for ax, kind, title in zip(axes, ("edge", "switch"), ("Відмова каналу", "Відмова комутатора")):
        for i, variant in enumerate(("tree", "A", "B")):
            selected = [r for r in rows if r["servers"] == "64"
                        and r["variant"] == variant and r["failure_kind"] == kind]
            safe = sum(int(r["disconnected_pairs"]) == 0 for r in selected)
            ax.bar(i, safe / len(selected) * 100, color=COLORS[variant])
            ax.text(i, safe / len(selected) * 100 + 1, f"{safe}/{len(selected)}", ha="center")
        ax.set_xticks(range(3), [LABELS[v] for v in ("tree", "A", "B")])
        ax.set(title=title, ylim=(0, 43))
        ax.grid(axis="y", alpha=0.25)
        ax.set_axisbelow(True)
    axes[0].set_ylabel("Частка випадків без роз’єднання серверів, %")
    fig.supxlabel("64 сервери · перебір одиничних відмов · не ймовірність безвідмовної роботи", fontsize=9)
    save(fig, folder, "failures")


def paired(folder, rows):
    fig, ax = plt.subplots(figsize=(7.8, 4.1), layout="constrained")
    for i, kind in enumerate(("local", "remote", "mixed")):
        row = next(r for r in rows if r["servers"] == "64" and r["jobs"] == "48"
                   and r["kind"] == kind and r["comparison"] == "A_fifo_minus_B_fifo")
        value, sd = float(row["mean"]), float(row["sample_sd"])
        ax.errorbar(i, value, yerr=sd, fmt="o", capsize=7, color="#00778b", markersize=7)
    ax.axhline(0, color="#555", linewidth=1)
    ax.set_xticks(range(3), ["Локальний", "Міжмодульний", "Змішаний"])
    ax.set(ylabel="Різниця раундів А − Б, FIFO",
           title="64 сервери · 48 блоків · середня попарна різниця ± SD")
    ax.grid(alpha=0.25)
    fig.supxlabel("SD — вибіркове стандартне відхилення різниць, не довірчий інтервал", fontsize=9)
    save(fig, folder, "paired_differences")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("results/extended"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() and any(args.output.iterdir()):
        parser.error("Оберіть нову або порожню папку.")
    args.output.mkdir(parents=True, exist_ok=True)
    sensitivity(args.output, read_csv(args.input / "sensitivity_summary.csv"))
    costs(args.output, read_csv(args.input / "costs.csv"))
    failures(args.output, read_csv(args.input / "failures.csv"))
    paired(args.output, read_csv(args.input / "paired_differences.csv"))
    print(f"Збережено чотири графіки у PNG та SVG: {args.output}")


if __name__ == "__main__":
    main()
