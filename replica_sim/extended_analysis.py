"""Чутливість, витрати, одиничні відмови й попарний аналіз експериментів."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
import hashlib
import json
import os
from pathlib import Path
from statistics import mean, median, stdev
import sys

from .experiments import Scenario
from .metrics import GROUP_COUNTS
from .recovery import Repair, simulate
from .topology import Topology, edge


def read_csv(path):
    with Path(path).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path, rows):
    rows = list(rows)
    if not rows:
        raise ValueError(f"Немає рядків для {path}")
    with Path(path).open("x", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def load_scenarios(path):
    """Читати збережені завдання, а не генерувати нові випадкові навантаження."""
    groups = defaultdict(list)
    for row in read_csv(path):
        groups[row["scenario_id"]].append(row)
    for rows in groups.values():
        first = rows[0]
        yield Scenario(
            int(first["servers"]), first["kind"], int(first["seed"]),
            int(first["failed_server"]),
            tuple(Repair(r["block"], frozenset(map(int, r["replicas_before_failure"].split())),
                         int(r["source"]), int(r["target"])) for r in rows),
        )


def sensitivity_rows(cases, baseline):
    """Фіксовані найкоротші за переходами маршрути; змінюється час обслуговування."""
    reference = {(r["scenario_id"], r["variant"], r["policy"]): r for r in baseline}
    for scenario in cases:
        for variant in ("A", "B"):
            graph = Topology(scenario.servers // 4, variant)
            shortcuts = graph.edges - Topology(graph.groups, "tree").edges
            for policy in ("fifo", "priority"):
                tree_rounds = int(reference[(scenario.id, "tree", policy)]["completed_rounds"])
                for duration in (1, 2, 3, 4, 6, 8):
                    result = simulate(graph, scenario.failed_server, list(scenario.repairs), policy,
                                      channel_rounds={e: duration for e in shortcuts})
                    if not result.complete:
                        raise AssertionError("Неповне відновлення в серії чутливості.")
                    if duration == 1:
                        expected = reference[(scenario.id, variant, policy)]
                        assert result.rounds == int(expected["completed_rounds"])
                        assert len(result.moves) == int(expected["transmissions"])
                        assert mean(result.single_copy_rounds.values()) == float(expected["single_copy_mean"])
                    yield {
                        "scenario_id": scenario.id, "servers": scenario.servers,
                        "kind": scenario.kind, "jobs": len(scenario.repairs), "seed": scenario.seed,
                        "variant": variant, "policy": policy, "shortcut_rounds": duration,
                        "completed_rounds": result.rounds,
                        "delta_vs_tree": result.rounds - tree_rounds,
                        "single_copy_mean": mean(result.single_copy_rounds.values()),
                        "transmissions": len(result.moves),
                        "channel_busy_rounds": sum(m.duration for m in result.moves),
                    }


def summarize_sensitivity(rows):
    groups = defaultdict(list)
    keys = ("servers", "kind", "jobs", "variant", "policy", "shortcut_rounds")
    for row in rows:
        groups[tuple(row[k] for k in keys)].append(row)
    for key, group in sorted(groups.items()):
        differences = [r["delta_vs_tree"] for r in group]
        yield {
            **dict(zip(keys, key)), "runs": len(group),
            "mean_rounds": mean(r["completed_rounds"] for r in group),
            "mean_delta_vs_tree": mean(differences),
            "wins": sum(d < 0 for d in differences), "ties": differences.count(0),
            "losses": sum(d > 0 for d in differences),
        }


def positions(graph):
    """Умовне розміщення: сервери через одиницю по x, рівні дерева через 1 по y."""
    result = {s: (float(s - graph.server_start), 0.0) for s in graph.servers}
    for group in range(graph.groups):
        result[graph.groups + group] = (4 * group + 1.5, 1.0)
    for node in range(graph.groups - 1, 0, -1):
        left, right = result[2 * node], result[2 * node + 1]
        result[node] = ((left[0] + right[0]) / 2, left[1] + 1)
    return result


def cost_rows():
    for groups in GROUP_COUNTS:
        tree = Topology(groups, "tree")
        coords = positions(tree)
        for variant in ("tree", "A", "B"):
            graph = Topology(groups, variant)
            extra = graph.edges - tree.edges
            def length(channel):
                (x, y), (u, v) = (coords[n] for n in channel)
                return abs(x - u) + abs(y - v)
            yield {
                "servers": len(graph.servers), "variant": variant,
                "channels": len(graph.edges), "extra_channels": len(extra),
                "ports_total": 2 * len(graph.edges), "extra_ports": 2 * len(extra),
                "max_degree": 5 if variant == "tree" else 6,
                "conditional_length_total": sum(length(e) for e in graph.edges),
                "conditional_extra_length": sum(length(e) for e in extra),
            }


def components(graph, failed_node=None, failed_edge=None):
    neighbors = {v: [] for v in graph.vertices if v != failed_node}
    for a, b in graph.edges:
        if a in neighbors and b in neighbors and edge(a, b) != failed_edge:
            neighbors[a].append(b)
            neighbors[b].append(a)
    labels = {}
    for source in sorted(neighbors):
        if source in labels:
            continue
        labels[source] = source
        stack = [source]
        while stack:
            for target in neighbors[stack.pop()]:
                if target not in labels:
                    labels[target] = source
                    stack.append(target)
    return labels


def failure_rows():
    """Усі одиничні відмови каналів і комутаторів для 16, 32 та 64 серверів."""
    for servers in (16, 32, 64):
        for variant in ("tree", "A", "B"):
            graph = Topology(servers // 4, variant)
            for kind, failures in (("edge", sorted(graph.edges)),
                                   ("switch", range(1, graph.server_start))):
                for failure in failures:
                    node = failure if kind == "switch" else None
                    link = failure if kind == "edge" else None
                    labels = components(graph, node, link)
                    counts = Counter(labels[s] for s in graph.servers)
                    total = servers * (servers - 1) // 2
                    connected = sum(n * (n - 1) // 2 for n in counts.values())
                    # Для перевірки маршрутизатора достатньо одного сервера на групу:
                    # серверні листки мають однаковий транзитний шлях. Пошкоджене
                    # серверне ребро додаємо окремим представником.
                    representatives = {graph.server(g, 0) for g in range(graph.groups)}
                    if link:
                        representatives.update(n for n in link if n in graph.servers)
                    candidates = sorted(representatives)
                    checked = missed = invalid = 0
                    for i, source in enumerate(candidates):
                        for target in candidates[i + 1:]:
                            expected = labels[source] == labels[target]
                            route = graph.route(
                                source, target,
                                failed_nodes=frozenset({node}) if node else frozenset(),
                                failed_edges=frozenset({link}) if link else frozenset(),
                            )
                            checked += 1
                            missed += expected and route is None
                            invalid += route is not None and (
                                not expected or node in route
                                or any(edge(a, b) == link or edge(a, b) not in graph.edges
                                       for a, b in zip(route, route[1:]))
                            )
                    yield {
                        "servers": servers, "variant": variant, "failure_kind": kind,
                        "failed_element": str(failure), "server_pairs": total,
                        "disconnected_pairs": total - connected,
                        "reachable_fraction": connected / total,
                        "checked_routes": checked, "missed_routes": missed,
                        "invalid_routes": invalid,
                    }


def descriptive(values):
    return {
        "count": len(values), "mean": mean(values), "median": median(values),
        "sample_sd": stdev(values) if len(values) > 1 else 0.0,
        "minimum": min(values), "maximum": max(values),
    }


def input_hashes(paths, project_root):
    """Ключі manifest відносні до кореня проєкту, без локальних абсолютних шляхів."""
    entries = {
        Path(os.path.relpath(path.resolve(), project_root.resolve())).as_posix():
        hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }
    return dict(sorted(entries.items()))


def paired_rows(baseline):
    lookup = {(r["scenario_id"], r["variant"], r["policy"]): r for r in baseline}
    grouped = defaultdict(list)
    for row in baseline:
        if row["variant"] == "A" and row["policy"] == "fifo" and row["kind"] in ("local", "remote", "mixed"):
            grouped[(int(row["servers"]), row["kind"], int(row["jobs"]))].append(row["scenario_id"])
    comparisons = (("A_fifo_minus_tree_fifo", "completed_rounds", ("A", "fifo"), ("tree", "fifo")),
                   ("A_fifo_minus_B_fifo", "completed_rounds", ("A", "fifo"), ("B", "fifo")),
                   ("A_priority_minus_fifo", "single_copy_mean", ("A", "priority"), ("A", "fifo")),
                   ("A_priority_minus_fifo", "completed_rounds", ("A", "priority"), ("A", "fifo")))
    for (servers, kind, jobs), ids in sorted(grouped.items()):
        for name, metric, left, right in comparisons:
            differences = [float(lookup[(s, *left)][metric]) - float(lookup[(s, *right)][metric])
                           for s in ids]
            yield {
                "servers": servers, "kind": kind, "jobs": jobs,
                "comparison": name, "metric": metric, **descriptive(differences),
                "wins": sum(d < 0 for d in differences), "ties": differences.count(0),
                "losses": sum(d > 0 for d in differences),
            }


def counterexample(cases, baseline, output):
    lookup = {(r["scenario_id"], r["variant"], r["policy"]): r for r in baseline}
    candidates = [s for s in cases if s.kind == "mixed"
                  and int(lookup[(s.id, "A", "fifo")]["completed_rounds"])
                  > int(lookup[(s.id, "B", "fifo")]["completed_rounds"])]
    scenario = min(candidates, key=lambda s: s.id)
    rows = []
    channel_rows = []
    for variant in ("A", "B"):
        graph = Topology(scenario.servers // 4, variant)
        result = simulate(graph, scenario.failed_server, list(scenario.repairs))
        for move in result.moves:
            rows.append({"scenario_id": scenario.id, "variant": variant,
                         "block": move.block, "round": move.round,
                         "source": move.source, "target": move.target,
                         "delivery_round": result.finished[move.block]})
        used = Counter(edge(m.source, m.target) for m in result.moves)
        for channel, count in sorted(used.items()):
            channel_rows.append({"scenario_id": scenario.id, "variant": variant,
                                 "channel": str(channel), "transmissions": count})
    write_csv(output / "counterexample_trace.csv", rows)
    write_csv(output / "counterexample_channels.csv", channel_rows)
    return scenario.id


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=Path("results/recovery"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() and any(args.output.iterdir()):
        parser.error("Папка результатів має бути новою або порожньою.")
    args.output.mkdir(parents=True, exist_ok=True)
    baseline = read_csv(args.baseline / "runs.csv")
    cases = tuple(load_scenarios(args.baseline / "scenarios.csv"))
    sensitivity = list(sensitivity_rows(cases, baseline))
    failures = list(failure_rows())
    write_csv(args.output / "sensitivity.csv", sensitivity)
    write_csv(args.output / "sensitivity_summary.csv", summarize_sensitivity(sensitivity))
    write_csv(args.output / "costs.csv", cost_rows())
    write_csv(args.output / "failures.csv", failures)
    write_csv(args.output / "paired_differences.csv", paired_rows(baseline))
    example_id = counterexample(cases, baseline, args.output)
    inputs = list(Path(__file__).parent.glob("*.py")) + list(args.baseline.glob("*.csv"))
    manifest = {
        "python": sys.version, "slow_channel_durations": [1, 2, 3, 4, 6, 8],
        "routing": "fixed minimum-hop routes; non-pipelined channel service",
        "sensitivity_runs": len(sensitivity), "failure_cases": len(failures),
        "counterexample": example_id,
        "sha256": input_hashes(inputs, Path(__file__).resolve().parent.parent),
    }
    (args.output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print(f"Збережено {len(sensitivity)} прогонів чутливості та {len(failures)} перевірок відмов.")


if __name__ == "__main__":
    main()
