"""Контрольний приклад із технічного завдання. Запуск: python3 -m replica_sim.demo."""

from argparse import ArgumentParser

from .exchange import all_to_all, one_to_all
from .recovery import Repair, simulate
from .topology import Topology


def example(topology: Topology) -> tuple[int, list[Repair]]:
    s = topology.server
    failed = s(3, 0)
    return failed, [
        Repair("X", frozenset({s(0, 0), failed}), s(0, 0), s(2, 0)),
        Repair("Y", frozenset({s(1, 0), failed}), s(1, 0), s(3, 1)),
    ]


def show_recovery() -> None:
    print("Варіант | Вершини | Канали | Раунди | Переходи | Доставка X, Y")
    for variant in ("tree", "A", "B"):
        topology = Topology(4, variant)
        failed, repairs = example(topology)
        result = simulate(topology, failed, repairs)
        print(
            f"{variant:7} | {len(topology.vertices):7} | {len(topology.edges):6} | "
            f"{result.rounds:6} | {len(result.moves):8} | "
            f"{result.finished['X']}, {result.finished['Y']}"
        )


def show_exchange() -> None:
    print("Обмін на 16 серверах після відмови одного сервера")
    print("Варіант | Один усім: раунди / доставки | Кожен кожному: раунди / доставки")
    for variant in ("tree", "A", "B"):
        topology = Topology(4, variant)
        failed_nodes = frozenset({topology.server(3, 0)})
        broadcast = one_to_all(topology, topology.server(0, 0), failed_nodes=failed_nodes)
        collective = all_to_all(topology, failed_nodes=failed_nodes)
        print(f"{variant:7} | {broadcast.rounds:6} / {len(broadcast.delivered):3} "
              f"| {collective.rounds:6} / {len(collective.delivered):3}")


def main() -> None:
    parser = ArgumentParser()
    parser.add_argument("--exchange", action="store_true", help="Показати масові обміни")
    if parser.parse_args().exchange:
        show_exchange()
    else:
        show_recovery()


if __name__ == "__main__":
    main()
