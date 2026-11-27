import unittest

from replica_sim.demo import example
from replica_sim.recovery import simulate
from replica_sim.topology import Topology, edge


class SlowChannelTests(unittest.TestCase):
    def test_default_preserves_existing_rounds(self):
        graph = Topology(4, "A")
        failed, jobs = example(graph)
        normal = simulate(graph, failed, jobs)
        explicit = simulate(graph, failed, jobs, channel_rounds={e: 1 for e in graph.edges})
        self.assertEqual(normal, explicit)

    def test_two_slow_shortcuts_complete_after_their_actual_duration(self):
        graph = Topology(4, "A")
        failed, jobs = example(graph)
        slow = {e: 4 for e in graph.shortcuts(0)}
        result = simulate(graph, failed, jobs, channel_rounds=slow)
        self.assertEqual(result.finished, {"X": 6, "Y": 6})
        self.assertEqual([m.duration for m in result.moves if m.duration > 1], [4, 4])
        # Дві кінцеві одиничні передачі та чотири раунди прямого каналу.
        self.assertEqual(result.rounds, 6)

    def test_slow_channel_reserves_every_round(self):
        graph = Topology(4, "tree")
        failed, jobs = example(graph)
        channel = (1, 2)
        result = simulate(graph, failed, jobs, channel_rounds={channel: 3})
        occupied = set()
        arrived = {job.block: 0 for job in jobs}
        for move in result.moves:
            self.assertGreater(move.round, arrived[move.block])
            end = move.round + move.duration - 1
            for round_number in range(move.round, end + 1):
                key = (edge(move.source, move.target), round_number)
                self.assertNotIn(key, occupied)
                occupied.add(key)
            arrived[move.block] = end
        self.assertEqual(result.finished, arrived)

    def test_invalid_durations(self):
        graph = Topology(4, "A")
        failed, jobs = example(graph)
        for durations in ({(4, 6): 0}, {(4, 6): 1.5}, {(4, 6): True}, {(8, 9): 2},
                          {(4, 6): 2, (6, 4): 3}):
            with self.subTest(durations=durations), self.assertRaises(ValueError):
                simulate(graph, failed, jobs, channel_rounds=durations)
