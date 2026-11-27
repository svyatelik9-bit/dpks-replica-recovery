"""Масові обміни по деревах розсилання для заданої топології."""

from collections import defaultdict, deque
from dataclasses import dataclass

from .topology import Edge, Topology, edge

Delivery = tuple[int, int]  # Сервер-джерело повідомлення, сервер-отримувач.
Transfer = tuple[int, int, int]  # Джерело повідомлення, поточний відправник, сусід.


@dataclass(frozen=True)
class MessageMove:
    round: int
    phase: str
    origin: int
    sender: int
    receiver: int


@dataclass
class ExchangeResult:
    rounds: int
    delivered: dict[Delivery, int]  # Раунд, коли отримувач уперше отримав повідомлення.
    unreachable: frozenset[Delivery]
    moves: tuple[MessageMove, ...]


def _scope(topology: Topology, source: int, target: int) -> int:
    source_group = topology.parent(source)
    target_group = topology.parent(target)
    if source_group == target_group:
        return 0
    if source_group // 4 == target_group // 4:
        return 1
    return 2


def _exchange(
    topology: Topology,
    origins: tuple[int, ...],
    servers: tuple[int, ...],
    phases: tuple[str, ...],
    failed_nodes: frozenset[int],
    failed_edges: frozenset[Edge],
) -> ExchangeResult:
    planned: list[list[Transfer]] = [[] for _ in phases]
    unreachable: set[Delivery] = set()
    for origin in origins:
        routes = []
        for target in servers:
            if origin == target:
                continue
            path = topology.route(origin, target, failed_nodes=failed_nodes,
                                  failed_edges=failed_edges)
            if path is None:
                unreachable.add((origin, target))
            else:
                routes.append(path)

        # Додаємо лише суфікс після останньої вершини, яка вже є в дереві.
        # Тому кожна нова вершина має рівно одного відправника свого повідомлення.
        parent = {origin: origin}
        for path in sorted(routes, key=lambda path: (len(path), path)):
            junction = max(i for i, node in enumerate(path) if node in parent)
            for sender, receiver in zip(path[junction:], path[junction + 1:]):
                parent[receiver] = sender

        # Кожне ребро дерева використовуємо лише у першій фазі, яка його потребує.
        # Отримані копії залишаються в комутаторах для наступних фаз.
        assigned = {origin}
        targets = [path[-1] for path in routes]
        for target in sorted(targets, key=lambda node: (_scope(topology, origin, node), node)):
            phase = _scope(topology, origin, target) if len(phases) > 1 else 0
            while target not in assigned:
                sender = parent[target]
                planned[phase].append((origin, sender, target))
                assigned.add(target)
                target = sender

    holdings = {(origin, origin) for origin in origins}
    delivered: dict[Delivery, int] = {}
    moves: list[MessageMove] = []
    server_set = set(servers)
    round_number = 0
    for phase, transfers in zip(phases, planned):
        waiting: dict[Delivery, list[int]] = defaultdict(list)
        queues: dict[Edge, deque[Transfer]] = defaultdict(deque)

        for origin, sender, receiver in sorted(transfers):
            if (origin, sender) in holdings:
                queues[edge(sender, receiver)].append((origin, sender, receiver))
            else:
                waiting[(origin, sender)].append(receiver)

        while queues:
            round_number += 1
            # Спочатку обираємо передачі для всіх каналів. Нові копії почнуть
            # пересилатися тільки в наступному раунді.
            selected = []
            for channel in sorted(queues):
                queue = queues[channel]
                selected.append(queue.popleft())
                if not queue:
                    del queues[channel]
            for origin, sender, receiver in selected:
                pair = (origin, receiver)
                holdings.add(pair)
                moves.append(MessageMove(round_number, phase, origin, sender, receiver))
                if receiver in server_set:
                    delivered[pair] = round_number
                for neighbor in waiting.pop(pair, ()):
                    queues[edge(receiver, neighbor)].append((origin, receiver, neighbor))

        if waiting:
            raise RuntimeError("Дерево розсилання містить передачі без доступного відправника.")

    return ExchangeResult(round_number, delivered, frozenset(unreachable), tuple(moves))


def one_to_all(
    topology: Topology,
    source: int,
    *,
    failed_nodes: frozenset[int] = frozenset(),
    failed_edges: frozenset[Edge] = frozenset(),
) -> ExchangeResult:
    """Розіслати одне повідомлення всім іншим справним серверам."""
    if source not in topology.servers or source in failed_nodes:
        raise ValueError("Джерелом має бути справний сервер.")
    servers = tuple(s for s in topology.servers if s not in failed_nodes)
    return _exchange(topology, (source,), servers, ("broadcast",), failed_nodes, failed_edges)


def all_to_all(
    topology: Topology,
    *,
    failed_nodes: frozenset[int] = frozenset(),
    failed_edges: frozenset[Edge] = frozenset(),
) -> ExchangeResult:
    """Кожен справний сервер передає своє повідомлення всім іншим."""
    servers = tuple(s for s in topology.servers if s not in failed_nodes)
    phases = ("group", "module", "cluster")
    return _exchange(topology, servers, servers, phases, failed_nodes, failed_edges)
