import unittest

from sage11.verification import evidence_problem


def review(task, evidence, summary="", requirement=None):
    criteria = [{"requirement": requirement or task, "check": "Inspect the target.", "target": "result"}]
    verdict = {"accept": True, "evidence": summary, "checks": [
        {"criterion": 0, "satisfied": True, "evidence": evidence, "frames": ["screen"]},
    ]}
    return evidence_problem(criteria, verdict, lambda _: False, original_task=task)


class ReviewScopeTests(unittest.TestCase):
    def test_partial_ranking_requires_collection_evidence(self):
        goal = "Open the item with the highest rating in the collection."
        evidence = "Item A has the highest rating among visible entries."
        self.assertIn("visible entries", review(goal, evidence))
        self.assertIn("visible entries", review(goal, evidence, "The list is not sorted in descending order."))
        self.assertIsNone(review(goal, evidence, "The list is sorted by rating descending. A is first."))
        self.assertIsNone(review(goal, evidence, "I compared all 6 items."))
        self.assertIn("visible entries", review(goal, evidence, "I compared all 6 items on this page."))

    def test_order_must_use_the_requested_column_and_correct_end(self):
        goal = "Open the item with the highest rating in the collection."
        evidence = "A is the highest among visible items."
        for summary in ("List sorted by rating ascending. A is first.",
                        "List sorted by date descending. A is first.",
                        "List sorted by rating descending. A is last.",
                        "List sorted by rating ascending."):
            with self.subTest(summary=summary):
                self.assertIn("visible entries", review(goal, evidence, summary))
        self.assertIsNone(review(goal, evidence, "List sorted by rating ascending. A is last."))
        self.assertIsNone(review("Choose the item with the lowest price.",
                                 "A has the lowest visible price.",
                                 "List sorted by price descending. A is last."))

    def test_comparison_can_be_deliberately_scoped_to_the_page(self):
        task = "From the entries visible on the current page, select the cheapest one."
        self.assertIsNone(review(task, "This is the lowest visible price.",
                                 requirement="Select the item with the lowest price."))

    def test_explicit_dimension_contradiction_in_summary(self):
        goal = "Rotate the print page to portrait."
        evidence = "The page setup says Portrait."
        self.assertIn("dimension relationship", review(goal, evidence, "Width exceeds height, indicating portrait."))
        self.assertIsNone(review(goal, evidence, "Height exceeds width, indicating portrait."))
        self.assertIsNone(review(goal, evidence, "The status bar shows 27.82 / 21.10."))
        self.assertIsNone(review(goal, evidence, "Previously width was greater than height. Now it reads Portrait."))


if __name__ == "__main__":
    unittest.main()
