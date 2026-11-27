"""Ілюстрації для пояснювальної записки з уже виміряних даних."""

from argparse import ArgumentParser
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch

from .topology import Topology

LABELS = {"tree": "Дерево", "A": "Варіант А", "B": "Варіант Б", "hypercube": "Гіперкуб"}
COLORS = {"tree": "#505962", "A": "#00778b", "B": "#a95414", "hypercube": "#734490"}
MARKERS = {"tree": "o", "A": "s", "B": "^", "hypercube": "D"}
KIND_LABELS = ("Внутрішньомодульний", "Міжмодульний", "Змішаний")
OUTPUTS = ("module_16.png", "topology_scaling.png", "recovery_rounds.png", "recovery_priority.png")


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def save(fig, path: Path) -> None:
    fig.savefig(path, dpi=210, facecolor="white", bbox_inches="tight")
    plt.close(fig)


def draw_module(path: Path) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(12.4, 3.6), layout="constrained")
    positions = {1: (1.5, 3), 2: (0.5, 2), 3: (2.5, 2)}
    for group in range(4):
        positions[4 + group] = (group, 1)
        for slot, offset in enumerate((-0.29, -0.10, 0.10, 0.29)):
            positions[8 + 4 * group + slot] = (group + offset, 0)

    tree = Topology(4, "tree")
    for ax, variant in zip(axes, ("tree", "A", "B")):
        graph = Topology(4, variant)
        for a, b in sorted(tree.edges):
            x, y = zip(positions[a], positions[b])
            ax.plot(x, y, color="#7a828a", lw=1.15, zorder=1)
        for a, b in sorted(graph.edges - tree.edges):
            rad = -0.48 if variant == "B" else (-0.38 if a == 4 else -0.24)
            arrow = FancyArrowPatch(positions[a], positions[b], arrowstyle="-",
                                    connectionstyle=f"arc3,rad={rad}", shrinkA=3, shrinkB=3,
                                    linestyle="--", color=COLORS[variant], lw=1.85, zorder=2)
            ax.add_patch(arrow)
        xs, ys = zip(*(positions[v] for v in graph.servers))
        ax.scatter(xs, ys, s=17, facecolors="white", edgecolors="#41454a", zorder=3)
        xs, ys = zip(*(positions[v] for v in range(1, 8)))
        ax.scatter(xs, ys, s=78, marker="s", color="#334655", zorder=3)
        for group in range(4):
            ax.text(group, 0.78, f"G{group}", ha="center", va="center", fontsize=10,
                    bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.5}, zorder=4)
        ax.set(xlim=(-0.42, 3.42), ylim=(-0.22, 3.25), title=LABELS[variant])
        ax.axis("off")
    fig.supxlabel("Квадрат — комутатор · коло — сервер · штрихова лінія — додатковий канал",
                  fontsize=10)
    save(fig, path)


def draw_scaling(path: Path, rows: list[dict[str, str]]) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(10.2, 6.7), layout="constrained")
    metrics = (("mean_hops_endpoints", "Середня відстань між серверами"),
               ("diameter_endpoints", "Максимальна відстань між серверами"),
               ("edges", "Кількість каналів"),
               ("max_degree", "Максимальна кількість портів на вузол"))
    for ax, (metric, title) in zip(axes.flat, metrics):
        for variant in LABELS:
            series = sorted((row for row in rows if row["variant"] == variant),
                            key=lambda r: int(r["servers"]))
            x = [int(row["servers"]) for row in series]
            y = [float(row[metric]) for row in series]
            ax.plot(x, y, marker=MARKERS[variant], markersize=6, markerfacecolor="none",
                    color=COLORS[variant], linestyle={"tree": "-", "A": "--",
                                                     "B": ":", "hypercube": "-."}[variant],
                    label=LABELS[variant])
        ax.set_xscale("log", base=2)
        sizes = (16, 32, 64, 128, 256, 512)
        ax.set_xticks(sizes, labels=[str(n) for n in sizes])
        ax.set(xlabel="Кількість серверів", title=title)
        ax.grid(alpha=0.25)
        if metric == "edges":
            ax.set_yscale("log", base=2)
    axes[0, 0].legend(ncol=2, fontsize=9)
    save(fig, path)


def draw_recovery(path: Path, lookup: dict, priority: bool = False) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.2), sharey=True, layout="constrained")
    kinds = ("local", "remote", "mixed")
    layers = (("A", "fifo", "FIFO", "#505962"), ("A", "priority", "Пріоритет", "#00778b")) \
        if priority else tuple((v, "fifo", LABELS[v], COLORS[v]) for v in ("tree", "A", "B"))
    metric = "avg_single_copy_mean" if priority else "avg_completed_rounds"
    width = 0.73 / len(layers)
    for index, (ax, kind, title) in enumerate(zip(axes, kinds, KIND_LABELS)):
        sizes = (16, 32, 64) if kind == "local" else (32, 64)
        for i, (variant, policy, label, color) in enumerate(layers):
            positions = [j + (i - (len(layers) - 1) / 2) * width for j in range(len(sizes))]
            values = [float(lookup[(n, kind, 48, variant, policy)][metric]) for n in sizes]
            ax.bar(positions, values, width=width, color=color, label=label)
        ax.set_xticks(range(len(sizes)), labels=sizes)
        ax.set(xlabel="Кількість серверів", title=title)
        ax.grid(axis="y", alpha=0.25)
        ax.set_axisbelow(True)
        if index == 0:
            ax.legend(loc="upper left", fontsize=9)
    axes[0].set_ylabel("Раунди з однією копією" if priority else "Раунди до повного відновлення")
    fig.supxlabel("48 втрачених реплік · середнє за 12 сценаріями в кожній комбінації",
                  fontsize=10)
    save(fig, path)


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--topology", type=Path, default=Path("results/topology/metrics.csv"))
    parser.add_argument("--recovery", type=Path, default=Path("results/recovery/summary.csv"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if any((args.output / name).exists() for name in OUTPUTS):
        parser.error("Графіки вже існують; оберіть іншу папку.")
    topology = load_csv(args.topology)
    recovery = {
        (int(row["servers"]), row["kind"], int(row["jobs"]), row["variant"], row["policy"]): row
        for row in load_csv(args.recovery)
    }
    args.output.mkdir(parents=True, exist_ok=True)
    draw_module(args.output / OUTPUTS[0])
    draw_scaling(args.output / OUTPUTS[1], topology)
    draw_recovery(args.output / OUTPUTS[2], recovery)
    draw_recovery(args.output / OUTPUTS[3], recovery, priority=True)
    print(f"Збережено {len(OUTPUTS)} ілюстрації у {args.output}.")


if __name__ == "__main__":
    main()
