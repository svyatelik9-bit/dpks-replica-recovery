import unittest

from replica_sim.metrics import distance_metrics, hypercube, mapping_rows, topology_rows
from replica_sim.topology import Topology


class MetricsTests(unittest.TestCase):
    def test_hypercube_matches_hamming_distances(self):
        for dimension in (1, 4, 6):
            nodes, links = hypercube(dimension)
            with self.subTest(dimension=dimension):
                expected = sum((a ^ b).bit_count() for a in nodes for b in nodes if a != b)
                metrics = distance_metrics(nodes, links, nodes)
                self.assertEqual(len(links), len(nodes) * dimension // 2)
                self.assertEqual(metrics["diameter_endpoints"], dimension)
                self.assertEqual(metrics["max_degree"], dimension)
                self.assertAlmostEqual(metrics["mean_hops_endpoints"],
                                       expected / (len(nodes) * (len(nodes) - 1)))

    def test_single_module_matches_manual_distances(self):
        # 24 пари всередині груп і по 16 пар для кожної з шести пар груп.
        totals = {"tree": (2, 2, 4, 4, 4, 4), "A": (2, 2, 1, 1, 3, 3),
                  "B": (1, 1, 4, 4, 4, 4)}
        for variant, intergroup in totals.items():
            graph = Topology(4, variant)
            metrics = distance_metrics(graph.vertices, graph.edges, graph.servers, graph.parent)
            with self.subTest(variant=variant):
                server_hops = [hops + 2 for hops in intergroup]
                self.assertAlmostEqual(metrics["mean_hops_endpoints"],
                                       (24 * 2 + 16 * sum(server_hops)) / 120)
                self.assertEqual(metrics["diameter_endpoints"], max(server_hops))
                self.assertIsNone(metrics["mean_hops_remote_modules"])

    def test_topology_rows_cover_sizes_and_equal_server_counts(self):
        rows = list(topology_rows())
        self.assertEqual(len(rows), 24)
        self.assertEqual(max(row["vertices"] for row in rows), 767)
        largest = [r for r in rows if r["servers"] == 512]
        self.assertEqual({r["variant"] for r in largest}, {"tree", "A", "B", "hypercube"})
        remote = {r["mean_hops_remote_modules"] for r in largest if r["variant"] != "hypercube"}
        self.assertEqual(len(remote), 1)

    def test_tree_mapping_counts_all_original_and_added_edges(self):
        for row in mapping_rows():
            with self.subTest(servers=row["servers"], variant=row["variant"]):
                cross = row["variant"] == "A"
                self.assertEqual(row["mapped_shortcuts"], row["servers"] // 8)
                self.assertEqual(row["max_path_length"], 4 if cross else 2)
                self.assertEqual(row["max_paths_per_tree_edge"], 3 if cross else 2)
