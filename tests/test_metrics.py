import math
import unittest

from src.evaluation import bootstrap_ci, ndcg_at_k, recall_at_k


class RecallTest(unittest.TestCase):
    def test_counts_relevant_in_top_k(self) -> None:
        self.assertEqual(recall_at_k(["a", "x", "b", "c"], {"a", "b", "c", "d"}, k=3), 0.5)

    def test_short_ranking(self) -> None:
        self.assertEqual(recall_at_k(["a"], {"a", "b"}, k=10), 0.5)


class NdcgTest(unittest.TestCase):
    def test_perfect_ranking_is_one(self) -> None:
        self.assertAlmostEqual(ndcg_at_k(["a", "b", "x"], {"a", "b"}, k=3), 1.0)

    def test_nothing_relevant_is_zero(self) -> None:
        self.assertEqual(ndcg_at_k(["x", "y"], {"a"}, k=2), 0.0)

    def test_hand_computed_value(self) -> None:
        # pertinents aux rangs 2 et 3 ; idéal : rangs 1 et 2
        dcg = 1 / math.log2(3) + 1 / math.log2(4)
        ideal = 1 + 1 / math.log2(3)
        self.assertAlmostEqual(ndcg_at_k(["x", "a", "b"], {"a", "b"}, k=3), dcg / ideal)

    def test_ideal_limited_by_k(self) -> None:
        # 3 pertinents mais k=1 : un seul peut compter, donc un classement parfait vaut 1
        self.assertAlmostEqual(ndcg_at_k(["a"], {"a", "b", "c"}, k=1), 1.0)


class InputCheckTest(unittest.TestCase):
    def test_rejects_bad_inputs(self) -> None:
        for metric in (recall_at_k, ndcg_at_k):
            with self.assertRaises(ValueError):
                metric(["a"], set(), k=1)
            with self.assertRaises(ValueError):
                metric(["a", "a"], {"a"}, k=2)
            with self.assertRaises(ValueError):
                metric(["a"], {"a"}, k=0)


class BootstrapTest(unittest.TestCase):
    def test_constant_values(self) -> None:
        self.assertEqual(bootstrap_ci([0.05] * 10), (0.05, 0.05))

    def test_interval_contains_mean_and_is_reproducible(self) -> None:
        values = [0.1, -0.02, 0.07, 0.03, 0.12, -0.05, 0.04, 0.08, 0.0, 0.06]
        low, high = bootstrap_ci(values)
        self.assertLess(low, sum(values) / len(values))
        self.assertGreater(high, sum(values) / len(values))
        self.assertEqual((low, high), bootstrap_ci(values))

    def test_rejects_bad_inputs(self) -> None:
        with self.assertRaises(ValueError):
            bootstrap_ci([])
        with self.assertRaises(ValueError):
            bootstrap_ci([0.1], confidence=1.0)


if __name__ == "__main__":
    unittest.main()
