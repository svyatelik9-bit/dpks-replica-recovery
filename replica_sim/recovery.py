"""Відновлення реплік: один перехід на блок за раунд, одна передача на канал."""

from collections import defaultdict
from dataclasses import dataclass

from .topology import Edge, Path, Topology, edge


@dataclass(frozen=True)
class Repair:
    block: str
    replicas: frozenset[int]  # Розміщення до відмови.
    source: int
    target: int


@dataclass(frozen=True)
class Move:
    round: int
    block: str
    source: int
    target: int
    duration: int = 1  # Канал зайнятий у раундах round .. round + duration - 1.


@dataclass
class RecoveryResult:
    rounds: int  # Раунди до завершення всіх доступних передач.
    finished: dict[str, int]
    unreachable: frozenset[str]
    replicas: dict[str, frozenset[int]]
    single_copy_rounds: dict[str, int]  # Лише доставлені блоки; недоставлені — окремо.
    moves: tuple[Move, ...]

    @property
    def complete(self) -> bool:
        return not self.unreachable


def simulate(
    topology: Topology,
    failed_server: int,
    repairs: list[Repair],
    policy: str = "fifo",
    *,
    failed_edges: frozenset[Edge] = frozenset(),
    channel_rounds: dict[Edge, int] | None = None,
) -> RecoveryResult:
    """Відновити втрати заданих блоків; маршрути фіксуються до першого раунду."""
    if failed_server not in topology.servers:
        raise ValueError("Вказано невідомий сервер.")
    if policy not in ("fifo", "priority"):
        raise ValueError("Політика має бути fifo або priority.")
    if len({job.block for job in repairs}) != len(repairs):
        raise ValueError("Для блока допускається лише одне завдання відновлення.")
    durations = {}
    for (a, b), duration in (channel_rounds or {}).items():
        channel = edge(a, b)
        if channel not in topology.edges or type(duration) is not int or duration < 1:
            raise ValueError("Тривалість каналу має бути додатним цілим для наявного ребра.")
        if channel in durations and durations[channel] != duration:
            raise ValueError("Напрямки одного каналу не можуть мати різну тривалість.")
        durations[channel] = duration

    current_replicas: dict[str, frozenset[int]] = {}
    paths: dict[str, Path] = {}
    unreachable = set()
    for job in repairs:
        if not 2 <= len(job.replicas) <= 3 or any(
            s not in topology.servers for s in job.replicas
        ):
            raise ValueError(f"{job.block}: очікуються дві або три копії на серверах.")
        if failed_server not in job.replicas:
            raise ValueError(f"{job.block}: блок не мав копії на несправному сервері.")
        survivors = job.replicas - {failed_server}
        if job.source not in survivors or job.target in job.replicas:
            raise ValueError(f"{job.block}: некоректне джерело або отримувач.")
        current_replicas[job.block] = survivors
        path = topology.route(
            job.source, job.target,
            failed_nodes=frozenset({failed_server}), failed_edges=failed_edges,
        )
        if path is None:
            unreachable.add(job.block)
        else:
            paths[job.block] = path

    single_copy = {block for block, copies in current_replicas.items() if len(copies) == 1}
    next_step = dict.fromkeys(paths, 0)
    queued_at = dict.fromkeys(paths, 1)
    finished: dict[str, int] = {}
    moves: list[Move] = []
    active: dict[str, tuple[Edge, int]] = {}
    round_number = 0
    while next_step:
        round_number += 1
        contenders: dict[Edge, list[str]] = defaultdict(list)
        busy = {channel for channel, _ in active.values()}
        for block, step in next_step.items():
            if block in active:
                continue
            path = paths[block]
            channel = edge(path[step], path[step + 1])
            if channel not in busy:
                contenders[channel].append(block)

        def order(block: str) -> tuple[int, int, str]:
            priority = len(current_replicas[block]) if policy == "priority" else 0
            return priority, queued_at[block], block

        # Конкурентів зібрано до передач: блок не може пройти ще один канал
        # у тому самому раунді, навіть якщо той канал вільний.
        for channel in sorted(contenders):
            block = min(contenders[channel], key=order)
            path = paths[block]
            step = next_step[block]
            duration = durations.get(channel, 1)
            moves.append(Move(round_number, block, path[step], path[step + 1], duration))
            active[block] = (channel, round_number + duration - 1)

        # Завершення — наприкінці раунду. Канал не можна повторно зайняти
        # у тому самому раунді, а наступний перехід починається не раніше наступного.
        completed = [block for block, (_, end) in active.items() if end == round_number]
        for block in completed:
            path = paths[block]
            step = next_step[block]
            del active[block]
            if step + 1 == len(path) - 1:
                finished[block] = round_number
                current_replicas[block] = current_replicas[block] | {path[-1]}
                del next_step[block]
            else:
                next_step[block] += 1
                queued_at[block] = round_number + 1

    return RecoveryResult(
        round_number, finished, frozenset(unreachable), current_replicas,
        {block: time for block, time in finished.items() if block in single_copy},
        tuple(moves),
    )
