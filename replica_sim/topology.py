"""Двійкове дерево комутаторів із додатковими зв’язками всередині модулів."""

from dataclasses import dataclass, field
from itertools import permutations, product

Edge = tuple[int, int]
Path = tuple[int, ...]


def edge(a: int, b: int) -> Edge:
    """Канал неорієнтований: обидва напрямки мають один ідентифікатор."""
    return (a, b) if a < b else (b, a)


@dataclass(frozen=True)
class Topology:
    groups: int
    variant: str
    vertices: frozenset[int] = field(init=False)
    edges: frozenset[Edge] = field(init=False)

    def __post_init__(self) -> None:
        if not 4 <= self.groups <= 128 or self.groups & (self.groups - 1):
            raise ValueError("Кількість груп має бути степенем двійки від 4 до 128.")
        if self.variant not in ("tree", "A", "B"):
            raise ValueError("Доступні варіанти: tree, A, B.")

        # Нумерація як у двійковій купі: батько комутатора i має номер i // 2.
        links = {edge(i, i // 2) for i in range(2, self.server_start)}
        links.update(edge(s, self.parent(s)) for s in self.servers)
        for module in range(self.groups // 4):
            links.update(self.shortcuts(module))
        object.__setattr__(self, "vertices", frozenset(range(1, 6 * self.groups)))
        object.__setattr__(self, "edges", frozenset(links))

    @property
    def server_start(self) -> int:
        return 2 * self.groups

    @property
    def servers(self) -> range:
        return range(self.server_start, 6 * self.groups)

    def server(self, group: int, slot: int) -> int:
        if not 0 <= group < self.groups or not 0 <= slot < 4:
            raise ValueError("Некоректний номер групи або сервера в групі.")
        return self.server_start + 4 * group + slot

    def parent(self, node: int) -> int:
        if node >= self.server_start:
            return self.groups + (node - self.server_start) // 4
        return node // 2

    def shortcuts(self, module: int) -> tuple[Edge, ...]:
        start = self.groups + 4 * module
        pairs = {"tree": (), "A": ((0, 2), (1, 3)), "B": ((0, 1), (2, 3))}
        return tuple((start + a, start + b) for a, b in pairs[self.variant])

    def tree_path(self, source: int, target: int) -> Path:
        """Побудувати шлях через найближчого спільного предка."""
        up = []
        current = source
        while current:
            up.append(current)
            current = self.parent(current)
        positions = {node: i for i, node in enumerate(up)}
        down = []
        current = target
        while current not in positions:
            down.append(current)
            current = self.parent(current)
        return tuple(up[: positions[current] + 1] + down[::-1])

    def route(
        self,
        source: int,
        target: int,
        *,
        failed_nodes: frozenset[int] = frozenset(),
        failed_edges: frozenset[Edge] = frozenset(),
    ) -> Path | None:
        """ONE-TO-ONE між серверами без загального пошуку по графу."""
        if source not in self.servers or target not in self.servers:
            raise ValueError("Обидва кінці маршруту мають бути серверами.")
        blocked = {edge(a, b) for a, b in failed_edges}

        def usable(path: Path) -> bool:
            return not failed_nodes.intersection(path) and all(
                edge(a, b) not in blocked for a, b in zip(path, path[1:])
            )

        def local_route(start: int, end: int, module: int) -> Path | None:
            # Простий шлях у модулі може використати нуль, один або два додаткові
            # канали. Між ними існує лише один шлях базовим деревом.
            shortcuts = self.shortcuts(module)
            candidates = []
            for count in range(len(shortcuts) + 1):
                for order in permutations(shortcuts, count):
                    for directed in product(*((link, link[::-1]) for link in order)):
                        path: Path = (start,)
                        for enter, leave in directed:
                            path += self.tree_path(path[-1], enter)[1:] + (leave,)
                        path += self.tree_path(path[-1], end)[1:]
                        if len(set(path)) == len(path) and usable(path):
                            candidates.append(path)
            return min(candidates, key=lambda path: (len(path), path), default=None)

        first = (source - self.server_start) // 16
        last = (target - self.server_start) // 16
        if first == last:
            return local_route(source, target, first)
        # Зовнішні канали модуля сходяться в одному корені.
        first_root = self.groups // 4 + first
        last_root = self.groups // 4 + last
        upper = self.tree_path(first_root, last_root)
        if not usable(upper):
            return None
        start = local_route(source, first_root, first)
        end = local_route(last_root, target, last)
        if start is None or end is None:
            return None
        return start + upper[1:] + end[1:]
