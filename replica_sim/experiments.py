"""Відтворювана серія експериментів відновлення та експорт у CSV."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from pathlib import Path
from random import Random
from statistics import mean

from .recovery import Repair, simulate
from .topology import Topology, edge

VARIANTS = ("tree", "A", "B")
POLICIES = ("fifo", "priority")
SEEDS = range(100, 112)
SIZES = (16, 32, 64)
LOADS = (12, 48)
OUTPUTS = ("scenarios.csv", "runs.csv", "summary.csv")


@dataclass(frozen=True)
class Scenario:
    servers: int
    kind: str
    seed: int
    failed_server: int
    repairs: tuple[Repair, ...]

    @property
    def id(self) -> str:
        return f"{self.servers}-{self.kind}-{len(self.repairs)}-{self.seed}"


def make_scenario(servers: int, kind: str, count: int, seed: int) -> Scenario:
    if servers not in SIZES or count < 1:
        raise ValueError("Потрібні 16, 32 або 64 сервери й додатна кількість блоків.")
    if kind not in ("local", "remote", "mixed", "single", "equal"):
        raise ValueError("Невідомий сценарій.")
    if servers == 16 and kind in ("remote", "mixed"):
        raise ValueError("Міжмодульні передачі потребують щонайменше двох модулів.")
    if kind == "single" and count != 1:
        raise ValueError("Контроль без конкуренції має містити один блок.")

    topology = Topology(servers // 4, "tree")
    rng = Random(seed)
    failed = rng.choice(topology.servers)
    live = tuple(s for s in topology.servers if s != failed)
    group = topology.parent
    source_pool = [s for s in live if group(s) != group(failed)]
    levels = [2 if kind in ("single", "equal") else 2 + i % 2 for i in range(count)]
    # Перемішуємо рівні реплікації незалежно від чергування напрямків у mixed.
    rng.shuffle(levels)
    jobs = []
    for i, level in enumerate(levels):
        source = rng.choice(source_pool)
        outside = kind == "remote" or (kind == "mixed" and i % 2 == 1)
        targets = [
            s for s in live if group(s) != group(source)
            and (group(s) // 4 != group(source) // 4) == outside
        ]
        target = rng.choice(targets)
        replicas = {failed, source}
        if level == 3:
            replicas.add(rng.choice([
                s for s in live if s != target and group(s) not in (group(source), group(failed))
            ]))
        jobs.append(Repair(f"b{i:03}", frozenset(replicas), source, target))
    return Scenario(servers, kind, seed, failed, tuple(jobs))


def scenarios():
    for servers in SIZES:
        kinds = ("local",) if servers == 16 else ("local", "remote", "mixed")
        for kind in kinds:
            for count in LOADS:
                for seed in SEEDS:
                    yield make_scenario(servers, kind, count, seed)
        yield make_scenario(servers, "single", 1, SEEDS.start)
        yield make_scenario(servers, "equal", 12, SEEDS.start)


def run_scenario(scenario: Scenario):
    for variant in VARIANTS:
        topology = Topology(scenario.servers // 4, variant)
        active_edges = len(topology.edges) - 1  # Відключено єдиний порт несправного сервера.
        for policy in POLICIES:
            result = simulate(topology, scenario.failed_server, list(scenario.repairs), policy)
            channel_load = Counter(edge(m.source, m.target) for m in result.moves)
            durations = tuple(result.single_copy_rounds.values())
            yield {
                "scenario_id": scenario.id,
                "servers": scenario.servers,
                "kind": scenario.kind,
                "jobs": len(scenario.repairs),
                "seed": scenario.seed,
                "variant": variant,
                "policy": policy,
                "completed_rounds": result.rounds if result.complete else None,
                "single_copy_delivered": len(durations),
                "single_copy_mean": mean(durations) if durations else None,
                "single_copy_max": max(durations, default=None),
                "transmissions": len(result.moves),
                "active_channels": active_edges,
                "mean_channel_busy": len(result.moves) / (active_edges * result.rounds)
                if result.rounds else 0,
                "peak_channel_busy": max(channel_load.values(), default=0) / result.rounds
                if result.rounds else 0,
                "undelivered": len(result.unreachable),
            }


def summarize(runs):
    groups = defaultdict(list)
    keys = ("servers", "kind", "jobs", "variant", "policy")
    measures = ("completed_rounds", "single_copy_mean", "single_copy_max",
                "transmissions", "mean_channel_busy", "peak_channel_busy")
    for run in runs:
        groups[tuple(run[k] for k in keys)].append(run)
    for key, group in sorted(groups.items()):
        row = dict(zip(keys, key))
        row["runs"] = len(group)
        row["undelivered_total"] = sum(run["undelivered"] for run in group)
        for metric in measures:
            values = [run[metric] for run in group if run[metric] is not None]
            row[f"avg_{metric}"] = round(mean(values), 6) if values else None
        yield row


def export(output: Path) -> tuple[int, int]:
    output.mkdir(parents=True, exist_ok=True)
    if any((output / name).exists() for name in OUTPUTS):
        raise FileExistsError("Вихідні CSV вже існують; оберіть іншу папку.")
    workloads = tuple(scenarios())
    inputs = [
        {"scenario_id": s.id, "servers": s.servers, "kind": s.kind, "seed": s.seed,
         "failed_server": s.failed_server, "block": job.block,
         "replicas_before_failure": " ".join(map(str, sorted(job.replicas))),
         "source": job.source, "target": job.target}
        for s in workloads for job in s.repairs
    ]
    runs = [run for s in workloads for run in run_scenario(s)]
    summary = list(summarize(runs))
    for name, rows in zip(OUTPUTS, (inputs, runs, summary)):
        with (output / name).open("x", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    return len(workloads), len(runs)


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Шлях до папки з новими CSV")
    args = parser.parse_args()
    try:
        cases, runs = export(args.output)
    except FileExistsError as exc:
        parser.error(str(exc))
    print(f"Збережено {cases} сценаріїв і {runs} прогонів у {args.output}.")


if __name__ == "__main__":
    main()
