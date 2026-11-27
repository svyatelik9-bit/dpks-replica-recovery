from collections import deque
import unittest

from replica_sim.demo import example
from replica_sim.exchange import all_to_all, one_to_all
from replica_sim.recovery import Repair, simulate
from replica_sim.topology import Topology, edge


def bfs_distances(topology, source, failed_nodes, failed_edges):
    """Незалежний еталон: працює лише зі списком ребер, не з адресами груп."""
    if source in failed_nodes:
        return {}
    adjacent = {v: [] for v in topology.vertices - failed_nodes}
    for a, b in topology.edges - failed_edges:
        if a in adjacent and b in adjacent:
            adjacent[a].append(b)
            adjacent[b].append(a)
    distance = {source: 0}
    queue = deque([source])
    while queue:
        current = queue.popleft()
        for neighbor in adjacent[current]:
            if neighbor not in distance:
                distance[neighbor] = distance[current] + 1
                queue.append(neighbor)
    return distance


class TopologyTests(unittest.TestCase):
    def test_sizes_and_ports(self):
        for groups in (4, 8, 16, 32, 64, 128):
            for variant in ("tree", "A", "B"):
                with self.subTest(groups=groups, variant=variant):
                    network = Topology(groups, variant)
                    self.assertEqual(len(network.servers), 4 * groups)
                    self.assertEqual(len(network.vertices), 6 * groups - 1)
                    extra = 0 if variant == "tree" else groups // 2
                    self.assertEqual(len(network.edges), 6 * groups - 2 + extra)
                    self.assertTrue(all(a in network.vertices and b in network.vertices
                                        for a, b in network.edges))
                    degrees = dict.fromkeys(network.vertices, 0)
                    for a, b in network.edges:
                        degrees[a] += 1
                        degrees[b] += 1
                    self.assertEqual(max(degrees.values()), 5 if variant == "tree" else 6)
                    self.assertTrue(all(degrees[s] == 1 for s in network.servers))

    def test_shortcuts_match_specification(self):
        tree = Topology(8, "tree").edges
        self.assertEqual(Topology(8, "A").edges - tree, {(8, 10), (9, 11), (12, 14), (13, 15)})
        self.assertEqual(Topology(8, "B").edges - tree, {(8, 9), (10, 11), (12, 13), (14, 15)})

    def test_invalid_configuration(self):
        for count, variant in ((0, "A"), (6, "A"), (256, "A"), (4, "unknown")):
            with self.subTest(count=count, variant=variant), self.assertRaises(ValueError):
                Topology(count, variant)

    def test_routes_match_bfs_with_and_without_failures(self):
        for groups in (4, 8):
            for variant in ("tree", "A", "B"):
                network = Topology(groups, variant)
                scenarios = [(frozenset(), frozenset())]
                # Для одного модуля перевірити кожну одиничну відмову;
                # для двох — зокрема верхній канал, спільний для міжмодульних шляхів.
                if groups == 4:
                    nodes = sorted(network.vertices)
                    links = sorted(network.edges)
                else:
                    nodes = [1, 2, network.server(1, 0)]
                    links = [(1, 2), (2, 4)]
                scenarios.extend((frozenset({node}), frozenset()) for node in nodes)
                scenarios.extend((frozenset(), frozenset({link})) for link in links)
                for failed_nodes, failed_edges in scenarios:
                    with self.subTest(groups=groups, variant=variant, nodes=failed_nodes,
                                      edges=failed_edges):
                        for source in network.servers:
                            expected = bfs_distances(network, source, failed_nodes, failed_edges)
                            for target in network.servers:
                                path = network.route(
                                    source, target, failed_nodes=failed_nodes, failed_edges=failed_edges,
                                )
                                if target not in expected:
                                    self.assertIsNone(path)
                                    continue
                                self.assertIsNotNone(path)
                                self.assertEqual((path[0], path[-1]), (source, target))
                                self.assertEqual(len(path) - 1, expected[target])
                                self.assertTrue(failed_nodes.isdisjoint(path))
                                self.assertTrue(all(edge(a, b) in network.edges - failed_edges
                                                    for a, b in zip(path, path[1:])))


class ExchangeTests(unittest.TestCase):
    def check_schedule(self, network, origins, result, failed_nodes, failed_edges):
        holdings = {(source, source): 0 for source in origins}
        channels = set()
        actual_deliveries = {}
        for move in result.moves:
            channel = edge(move.sender, move.receiver)
            key = (move.round, channel)
            self.assertNotIn(key, channels)
            channels.add(key)
            self.assertIn(channel, network.edges)
            self.assertNotIn(channel, failed_edges)
            self.assertTrue(failed_nodes.isdisjoint(channel))
            self.assertLess(holdings[(move.origin, move.sender)], move.round)
            pair = (move.origin, move.receiver)
            self.assertNotIn(pair, holdings, "Вершина отримала те саме повідомлення двічі.")
            holdings[pair] = move.round
            if move.receiver in network.servers:
                actual_deliveries[pair] = move.round
        self.assertEqual(result.delivered, actual_deliveries)
        self.assertEqual(result.rounds, max((m.round for m in result.moves), default=0))

    def test_broadcast_matches_bfs(self):
        for variant in ("tree", "A", "B"):
            network = Topology(8, variant)
            source = network.server(0, 0)
            for failed_nodes, failed_edges in (
                (frozenset(), frozenset()),
                (frozenset({network.server(3, 0)}), frozenset({(4, 8)})),
                (frozenset(), frozenset({(1, 2)})),
                (frozenset({4}), frozenset()),
            ):
                with self.subTest(variant=variant, nodes=failed_nodes, edges=failed_edges):
                    result = one_to_all(network, source, failed_nodes=failed_nodes,
                                        failed_edges=failed_edges)
                    distances = bfs_distances(network, source, failed_nodes, failed_edges)
                    targets = set(network.servers) - failed_nodes - {source}
                    expected = {(source, t): distances[t] for t in targets if t in distances}
                    self.assertEqual(result.delivered, expected)
                    self.assertEqual(result.unreachable, {(source, t) for t in targets - distances.keys()})
                    self.check_schedule(network, (source,), result, failed_nodes, failed_edges)

    def test_broadcast_uses_shortcut(self):
        network = Topology(4, "A")
        source = network.server(0, 0)
        result = one_to_all(network, source)
        report = (result.delivered[(source, network.server(2, 0))], result.rounds)
        self.assertEqual(report, (3, 5))
        self.assertTrue(any(edge(m.sender, m.receiver) == (4, 6) for m in result.moves))

    def test_all_to_all_delivery_and_phase_order(self):
        network = Topology(8, "A")
        failed_nodes = frozenset({network.server(3, 0)})
        origins = tuple(s for s in network.servers if s not in failed_nodes)
        result = all_to_all(network, failed_nodes=failed_nodes)
        self.assertEqual(set(result.delivered), {(s, t) for s in origins for t in origins if s != t})
        self.assertFalse(result.unreachable)
        self.assertEqual(result, all_to_all(network, failed_nodes=failed_nodes))
        phases = {"group": 0, "module": 1, "cluster": 2}
        sequence = [phases[m.phase] for m in result.moves]
        self.assertEqual(sorted(sequence), sequence)
        self.assertEqual(set(sequence), {0, 1, 2})
        for move in result.moves:
            if move.receiver in origins:
                source_group = network.parent(move.origin)
                target_group = network.parent(move.receiver)
                phase = ("group" if source_group == target_group
                         else "module" if source_group // 4 == target_group // 4
                         else "cluster")
                self.assertEqual(move.phase, phase)
        self.check_schedule(network, origins, result, failed_nodes, frozenset())

    def test_all_to_all_reports_only_unreachable_live_pairs(self):
        for variant in ("tree", "A", "B"):
            network = Topology(8, variant)
            failed_nodes = frozenset({4, network.server(0, 0)})
            failed_edges = frozenset({(1, 2)})
            origins = tuple(s for s in network.servers if s not in failed_nodes)
            result = all_to_all(network, failed_nodes=failed_nodes, failed_edges=failed_edges)
            all_pairs = {(s, t) for s in origins for t in origins if s != t}
            reachable = set()
            for source in origins:
                distances = bfs_distances(network, source, failed_nodes, failed_edges)
                reachable.update((source, t) for t in origins if t != source and t in distances)
            with self.subTest(variant=variant):
                self.assertEqual(set(result.delivered), reachable)
                self.assertEqual(result.unreachable, all_pairs - reachable)
                self.check_schedule(network, origins, result, failed_nodes, failed_edges)

    def test_no_other_live_servers(self):
        network = Topology(4, "B")
        source = network.server(0, 0)
        failed_nodes = frozenset(network.servers) - {source}
        for result in (one_to_all(network, source, failed_nodes=failed_nodes),
                       all_to_all(network, failed_nodes=failed_nodes)):
            self.assertEqual(result.rounds, 0)
            self.assertFalse(result.delivered or result.unreachable or result.moves)
        with self.assertRaises(ValueError):
            one_to_all(network, network.server(0, 1), failed_nodes=failed_nodes)


class RecoveryTests(unittest.TestCase):
    def test_reference_example(self):
        expected = {"tree": (7, 12), "A": (3, 6), "B": (7, 12)}
        for variant, (rounds, moves) in expected.items():
            with self.subTest(variant=variant):
                network = Topology(4, variant)
                failed, repairs = example(network)
                result = simulate(network, failed, repairs)
                self.assertTrue(result.complete)
                self.assertEqual((result.rounds, len(result.moves)), (rounds, moves))
                self.assertEqual(result.single_copy_rounds, result.finished)
                self.assertEqual(result, simulate(network, failed, repairs[::-1]))
                for job in repairs:
                    self.assertEqual(result.replicas[job.block],
                                     (job.replicas - {failed}) | {job.target})
                self.assertTrue(all(failed not in (m.source, m.target) for m in result.moves))
                self.assertEqual(len({(m.round, m.block) for m in result.moves}), moves)
                self.assertEqual(len({(m.round, edge(m.source, m.target))
                                      for m in result.moves}), moves)
                self.assertEqual(result, simulate(network, failed, repairs, "priority"))

    def test_priority_sends_single_copy_block_first(self):
        network = Topology(4, "A")
        s = network.server
        failed, source, target = s(3, 0), s(0, 0), s(2, 0)
        repairs = [
            Repair("A", frozenset({failed, source, s(1, 0)}), source, target),
            Repair("Z", frozenset({failed, source}), source, target),
        ]
        fifo = simulate(network, failed, repairs, "fifo")
        priority = simulate(network, failed, repairs, "priority")
        self.assertEqual(fifo.finished, {"A": 3, "Z": 4})
        self.assertEqual(priority.finished, {"Z": 3, "A": 4})
        self.assertEqual(priority.single_copy_rounds, {"Z": 3})
        self.assertEqual(fifo.rounds, priority.rounds)

    def test_opposite_directions_share_one_channel(self):
        network = Topology(4, "A")
        s = network.server
        failed, left, right = s(3, 0), s(0, 0), s(2, 0)
        repairs = [
            Repair("X", frozenset({failed, left}), left, right),
            Repair("Y", frozenset({failed, right}), right, left),
        ]
        result = simulate(network, failed, repairs)
        crossing = [m for m in result.moves if edge(m.source, m.target) == (4, 6)]
        self.assertEqual([(m.round, m.source, m.target) for m in crossing],
                         [(2, 4, 6), (3, 6, 4)])

    def test_unreachable_target_is_not_counted_as_recovered(self):
        network = Topology(4, "A")
        failed, repairs = example(network)
        blocked = edge(repairs[0].target, network.parent(repairs[0].target))
        result = simulate(network, failed, repairs, failed_edges=frozenset({blocked}))
        self.assertFalse(result.complete)
        self.assertEqual(result.unreachable, {"X"})
        self.assertEqual(result.finished, {"Y": 3})
        self.assertEqual(result.replicas["X"], {repairs[0].source})
        self.assertNotIn("X", result.single_copy_rounds)

    def test_reject_invalid_replica_placement(self):
        network = Topology(4, "A")
        failed, repairs = example(network)
        job = repairs[0]
        with self.assertRaises(ValueError):
            simulate(network, failed, [Repair(job.block, job.replicas, job.source, failed)])

    def test_no_repairs(self):
        network = Topology(4, "A")
        result = simulate(network, network.server(3, 0), [])
        self.assertTrue(result.complete)
        self.assertEqual(result.rounds, 0)
        self.assertEqual(result.moves, ())


if __name__ == "__main__":
    unittest.main()
