import csv
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from replica_sim.experiments import export, make_scenario, run_scenario
from replica_sim.topology import Topology


class ExperimentTests(unittest.TestCase):
    def test_scenarios_are_reproducible_and_match_their_kind(self):
        topology = Topology(16, "tree")
        for kind, expected_remote in (("local", 0), ("remote", 12), ("mixed", 6)):
            with self.subTest(kind=kind):
                scenario = make_scenario(64, kind, 12, 100)
                self.assertEqual(scenario, make_scenario(64, kind, 12, 100))
                self.assertNotEqual(scenario.repairs, make_scenario(64, kind, 12, 101).repairs)
                remote = sum(
                    topology.parent(job.source) // 4 != topology.parent(job.target) // 4
                    for job in scenario.repairs
                )
                self.assertEqual(remote, expected_remote)
                self.assertEqual(sorted(len(job.replicas) for job in scenario.repairs),
                                 [2] * 6 + [3] * 6)
                for job in scenario.repairs:
                    self.assertIn(scenario.failed_server, job.replicas)
                    self.assertIn(job.source, job.replicas)
                    self.assertNotIn(job.target, job.replicas)
                    self.assertEqual(len({topology.parent(s) for s in job.replicas}),
                                     len(job.replicas))

    def test_controls_match_between_policies(self):
        for kind, jobs in (("single", 1), ("equal", 12)):
            scenario = make_scenario(16, kind, jobs, 100)
            rows = list(run_scenario(scenario))
            self.assertEqual(len(rows), 6)
            for fifo, priority in zip(rows[::2], rows[1::2]):
                self.assertEqual(
                    {k: v for k, v in fifo.items() if k != "policy"},
                    {k: v for k, v in priority.items() if k != "policy"},
                )
                self.assertEqual(fifo["undelivered"], 0)
                self.assertEqual(fifo["single_copy_delivered"], jobs)

    def test_export_records_paired_workload_and_refuses_overwriting(self):
        scenario = make_scenario(16, "local", 12, 100)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            with patch("replica_sim.experiments.scenarios", return_value=[scenario]):
                self.assertEqual(export(output), (1, 6))
                for name, count in (("scenarios.csv", 12), ("runs.csv", 6), ("summary.csv", 6)):
                    with (output / name).open(encoding="utf-8", newline="") as file:
                        rows = list(csv.DictReader(file))
                    self.assertEqual(len(rows), count)
                with self.assertRaises(FileExistsError):
                    export(output)
