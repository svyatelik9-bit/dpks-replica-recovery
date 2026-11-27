"""Топологічні характеристики та відображення модифікованого графа на дерево."""

from argparse import ArgumentParser
from collections import Counter, deque
import csv
from pathlib import Path

from .topology import Edge, Topology, edge

GROUP_COUNTS = (4, 8, 16, 32, 64, 128)
VARIANTS = ("tree", "A", "B")


def hypercube(dimension: int) -> tuple[frozenset[int], frozenset[Edge]]:
    if dimension < 1:
        raise ValueError("Розмірність гіперкуба має бути додатною.")
    vertices = frozenset(range(1 << dimension))
    links = frozenset((node, neighbor) for node in vertices for bit in range(dimension)
                      if node < (neighbor := node ^ (1 << bit)))
    return vertices, links


def distance_metrics(vertices, links, endpoints, group_of=None):
    """Найкоротші відстані для неупорядкованих пар різних вершин (BFS)."""
    neighbors = {v: [] for v in vertices}
    for a, b in links:
        neighbors[a].append(b)
        neighbors[b].append(a)
    endpoints = set(endpoints)
    all_sum = all_max = all_count = 0
    end_sum = end_max = end_count = 0
    local_sum = local_count = remote_sum = remote_count = 0
    for source in sorted(vertices):
        distance = {source: 0}
        queue = deque([source])
        while queue:
            current = queue.popleft()
            for neighbor in neighbors[current]:
                if neighbor not in distance:
                    distance[neighbor] = distance[current] + 1
                    queue.append(neighbor)
        if len(distance) != len(vertices):
            raise ValueError("Для цих показників потрібен зв’язний граф.")
        for target, hops in distance.items():
            if target <= source:
                continue
            all_sum += hops
            all_max = max(all_max, hops)
            all_count += 1
            if source in endpoints and target in endpoints:
                end_sum += hops
                end_max = max(end_max, hops)
                end_count += 1
                if group_of is not None:
                    if group_of(source) // 4 != group_of(target) // 4:
                        remote_sum += hops
                        remote_count += 1
                    elif group_of(source) != group_of(target):
                        local_sum += hops
                        local_count += 1

    return {
        "vertices": len(vertices),
        "edges": len(links),
        "max_degree": max(map(len, neighbors.values())),
        "endpoint_max_degree": max(len(neighbors[v]) for v in endpoints),
        "diameter_all": all_max,
        "mean_hops_all": all_sum / all_count,
        "diameter_endpoints": end_max,
        "mean_hops_endpoints": end_sum / end_count,
        "mean_hops_local_groups": local_sum / local_count if local_count else None,
        "mean_hops_remote_modules": remote_sum / remote_count if remote_count else None,
    }


def topology_rows():
    for groups in GROUP_COUNTS:
        count = 4 * groups
        for variant in VARIANTS:
            graph = Topology(groups, variant)
            yield {
                "servers": count, "variant": variant, "switches": len(graph.vertices) - count,
                **distance_metrics(graph.vertices, graph.edges, graph.servers, graph.parent),
            }
        nodes, links = hypercube(count.bit_length() - 1)
        yield {
            "servers": count, "variant": "hypercube", "switches": 0,
            **distance_metrics(nodes, links, nodes),
        }


def mapping_rows():
    for groups in GROUP_COUNTS:
        for variant in ("A", "B"):
            graph = Topology(groups, variant)
            tree = Topology(groups, "tree")
            extra = graph.edges - tree.edges
            load = Counter()
            lengths = []
            for a, b in sorted(extra):
                path = tree.tree_path(a, b)
                lengths.append(len(path) - 1)
                load.update(edge(u, v) for u, v in zip(path, path[1:]))
            yield {
                "servers": len(graph.servers),
                "variant": variant,
                "mapped_shortcuts": len(extra),
                "max_path_length": max(lengths),
                "mean_shortcut_path_length": sum(lengths) / len(lengths),
                "max_paths_per_tree_edge": 1 + max(load.values()),
            }


def export(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    jobs = {"metrics.csv": topology_rows, "mapping.csv": mapping_rows}
    if any((output / name).exists() for name in jobs):
        raise FileExistsError("Вихідних CSV не перезаписано; оберіть іншу папку.")
    for name, generate in jobs.items():
        rows = list(generate())
        with (output / name).open("x", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows({k: round(v, 6) if isinstance(v, float) else v
                              for k, v in row.items()} for row in rows)


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        export(args.output)
    except FileExistsError as exc:
        parser.error(str(exc))
    print(f"Збережено метрики та відображення у {args.output}.")


if __name__ == "__main__":
    main()
