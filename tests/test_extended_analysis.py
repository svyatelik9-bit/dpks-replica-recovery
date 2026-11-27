from pathlib import Path
import unittest

from replica_sim.extended_analysis import (
    components, cost_rows, descriptive, input_hashes, load_scenarios, paired_rows, read_csv,
)
from replica_sim.topology import Topology


class ExtendedAnalysisTests(unittest.TestCase):
    def test_manifest_uses_project_relative_paths(self):
        import hashlib
        project = Path(__file__).resolve().parents[1]
        source = Path(__file__)
        hashes = input_hashes([source], project)
        self.assertEqual(hashes, {
            "tests/test_extended_analysis.py": hashlib.sha256(source.read_bytes()).hexdigest(),
        })

    def test_costs_have_equal_ports_but_different_conditional_lengths(self):
        lookup = {(r["servers"], r["variant"]): r for r in cost_rows()}
        for count in (16, 32, 64, 128, 256, 512):
            a, b = lookup[(count, "A")], lookup[(count, "B")]
            self.assertEqual(a["extra_ports"], count // 4)
            self.assertEqual(a["extra_channels"], b["extra_channels"])
            self.assertEqual(a["conditional_extra_length"], 2 * b["conditional_extra_length"])
            self.assertEqual(a["conditional_extra_length"], count)

    def test_group_uplink_survives_only_with_cross_branch_shortcut(self):
        for variant, connected in (("tree", False), ("A", True), ("B", True)):
            graph = Topology(4, variant)
            labels = components(graph, failed_edge=(2, 4))
            self.assertEqual(labels[graph.server(0, 0)] == labels[graph.server(2, 0)],
                             connected)

    def test_root_failure_distinguishes_variants(self):
        for variant, connected in (("tree", False), ("A", True), ("B", False)):
            graph = Topology(4, variant)
            labels = components(graph, failed_node=1)
            self.assertEqual(labels[graph.server(0, 0)] == labels[graph.server(2, 0)],
                             connected)

    def test_upper_bridge_remains_in_all_variants(self):
        for variant in ("tree", "A", "B"):
            graph = Topology(8, variant)
            labels = components(graph, failed_edge=(1, 2))
            self.assertNotEqual(labels[graph.server(0, 0)], labels[graph.server(4, 0)])

    def test_descriptive_reports_sample_sd_and_paired_direction(self):
        values = descriptive([-2, 0, 2])
        self.assertEqual(values["mean"], 0)
        self.assertEqual(values["sample_sd"], 2)
        cases = [r for r in paired_rows(read_csv(Path("results/recovery/runs.csv")))
                 if r["comparison"] == "A_fifo_minus_tree_fifo" and r["kind"] == "remote"]
        self.assertTrue(cases)
        self.assertTrue(all(r["mean"] == 0 and r["ties"] == 12 for r in cases))

    def test_saved_scenarios_load_without_regeneration(self):
        cases = tuple(load_scenarios(Path("results/recovery/scenarios.csv")))
        self.assertEqual(len(cases), 174)
        self.assertEqual(len({s.id for s in cases}), 174)
