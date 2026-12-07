from hashlib import sha256
from io import BytesIO
import json
import unittest
from unittest.mock import Mock

from PIL import Image
from sage10 import Graph, Reply, Settings
from sage10.runtime import Episode
from sage10.session import Halt
from sage10.verification import evidence_problem, scoped_criteria


def criterion(requirement, **extra):
    return {"requirement": requirement, "check": "Inspect the visible result.", "target": "document", **extra}


class CriticGroundingTests(unittest.TestCase):
    def test_scope_and_verbatim_source(self):
        goal = "Duplicate the last two pages."
        good = criterion("The duplicates appear after the selected pages.", source_quote="last two pages")
        scoped_criteria({"criteria":[good]}, original_task=goal)
        with self.assertRaisesRegex(ValueError, "verbatim"):
            scoped_criteria({"criteria":[dict(good, source_quote="all the pages")]}, original_task=goal)
        for invalid in ("The document contains four pages.", "Exactly two pages exist."):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "subset"):
                scoped_criteria({"criteria":[criterion(invalid)]}, original_task=goal)
        scoped_criteria({"criteria":[criterion("The document contains four pages.")]},
                        original_task="Build a four-page document using the last two pages of each reference.")
        scoped_criteria({"criteria":[criterion("The document contains two pages.")]},
                        original_task="Delete all but the last two pages.")
        with self.assertRaisesRegex(ValueError, "subset"):
            scoped_criteria({"criteria":[criterion("The document contains two pages.")]},
                            original_task="Keep all but the last two pages.")
        scoped_criteria({"criteria":[criterion("The document has four pages selected.")]},
                        original_task="Select the first two pages and the last two pages.")

    def test_totals_compare_same_unit_and_skip_time_or_object_ambiguity(self):
        item = criterion("The document contains four pages.")
        def verify(text):
            return evidence_problem([item], {"accept":True, "checks":[
                {"criterion":0, "frames":["frame"], "evidence":text}]}, lambda _:False)
        self.assertIn("inconsistent", verify("The status bar reads Page 4 of 26."))
        self.assertIsNone(verify("Earlier, the document has 26 pages. Now the status bar reads Page 4 of 4."))
        self.assertIsNone(verify("The deck has 26 slides. The status bar reads Page 4 of 4."))
        item["requirement"] = "The destination document has four pages."
        self.assertIsNone(verify("The source document has 26 pages. The destination document has four pages."))

    def run_episode_review(self, image, task, requirement, evidence, *, mode="semantic"):
        png = BytesIO()
        image.save(png, format="PNG")
        data = png.getvalue()
        frame = sha256(data).hexdigest()
        desktop = Mock(spec=["observe"])
        desktop.observe.return_value = data
        model = Mock(spec=["complete"])
        model.complete.side_effect = [
            Reply(json.dumps({"criteria":[criterion(requirement)]}), 1, 1),
            Reply(json.dumps({"accept":True, "evidence":evidence, "checks":[
                {"criterion":0, "satisfied":True, "evidence":evidence, "frames":[frame]}]}), 1, 1)]
        ep = Episode(task, desktop, model, Graph(), Settings(memory_mode=mode), None)
        try:
            ep.critique("finished")
        except Halt as halt:
            return halt.status
        return ep.feedback

    def test_flat_frame_refuses_specific_objects_but_can_show_a_blank_screen(self):
        flat = Image.new("RGB", (32,32), "white")
        args = ("Display the slides.", "Verify the slides.", "All four slides are visible.")
        self.assertIn("uniform", self.run_episode_review(flat, *args))
        self.assertEqual(self.run_episode_review(flat, *args, mode="v4"), "verified")
        self.assertEqual(self.run_episode_review(flat, "Display a solid white canvas.", "The canvas is white.",
                                                "No text or icons are visible."), "verified")
        flat.putpixel((2,2), (0,0,0))
        self.assertEqual(self.run_episode_review(flat, *args), "verified")

    def test_corrected_criteria_reach_native_review(self):
        # A revised criterion from the same independently prompted Critic can proceed.
        desktop = Mock(spec=["observe"])
        output = BytesIO()
        Image.new("RGB", (16,16), "white").save(output, format="PNG")
        desktop.observe.return_value = output.getvalue()
        frame = sha256(output.getvalue()).hexdigest()
        model = Mock(spec=["complete"])
        goal = "Duplicate the last two slides."
        first = {"criteria":[criterion("Exactly four slides exist.")]}
        retry = {"criteria":[criterion("Duplicate the requested subset.", source_quote="last two slides")]}
        review = {"accept":False,"evidence":"Unresolved.", "checks":[{"criterion":0,"satisfied":False,
                  "frames":[frame],"evidence":"Inspect the document."}]}
        model.complete.side_effect = [Reply(json.dumps(v), 1, 1) for v in (first, retry, review)]
        episode = Episode(goal, desktop, model, Graph(), Settings(), None)
        episode.critique("done")
        self.assertEqual(episode.criteria["completion"], retry["criteria"])
        args = [call.args for call in model.complete.call_args_list]
        self.assertEqual([a[1]["phase"] for a in args], ["criteria","criteria","review"])
        self.assertIn("subset", args[1][1]["format_feedback"])
