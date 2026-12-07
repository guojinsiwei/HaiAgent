import json
from hashlib import sha256
from io import BytesIO
import unittest

from PIL import Image
from sage10 import Graph, Reply, Settings
from sage10.runtime import Episode
from sage10.session import Halt


def png(color):
    image = BytesIO()
    Image.new("RGB", (12, 12), color).save(image, format="PNG")
    return image.getvalue()


class CriticEvidenceTests(unittest.TestCase):
    def setUp(self):
        earlier = [png(name) for name in ("red", "blue", "green")]
        self.archive = {sha256(frame).hexdigest(): frame for frame in earlier}
        self.first, self.second, self.third = self.archive
        self.current = png("white")
        self.current_id = sha256(self.current).hexdigest()
        self.state = {"phase": "review", "mode": "completion", "available_frames": list(self.archive),
                      "current_frame_id": self.current_id, "criteria": [{"requirement": "verify output"}]}
        self.requests = []

    def verdict(self, frames, *, accept=True, satisfied=True):
        return {"accept": accept, "evidence": "checked output", "checks": [
            {"criterion": 0, "satisfied": satisfied, "evidence": "output comparison", "frames": frames}]}

    def run_review(self, responses):
        responses = iter(responses)
        requests = self.requests

        class Critic:
            def complete(self, role, state, images):
                self_ids = [sha256(data).hexdigest() for _, data in images]
                requests.append((state, self_ids))
                return Reply(json.dumps(next(responses)), 1, 1)

        episode = Episode("verify output", None, Critic(), Graph(), Settings(), None)
        episode.frame, episode.frame_id = self.current, self.current_id
        return episode.review_with_evidence(self.state, self.archive)

    def test_unseen_citation_then_second_inspect_requires_fresh_verdict(self):
        decision = self.verdict([self.current_id, self.first, self.second], accept=False, satisfied=False)
        result = self.run_review([self.verdict([self.first, self.current_id]), {"inspect": self.second}, decision])
        self.assertEqual(result, decision)
        self.assertEqual([ids for _, ids in self.requests], [
            [self.current_id], [self.first, self.current_id], [self.first, self.second, self.current_id]])
        for i, (state, ids) in enumerate(self.requests):
            self.assertEqual(set(ids), set(state["observed_frame_ids"]))
            self.assertEqual(state["remaining_inspections"], 2-i)

    def test_duplicate_or_third_request_does_not_accept(self):
        self.assertIsNone(self.run_review([{"inspect": self.first}, {"inspect": self.first}]))
        self.requests.clear()
        self.assertIsNone(self.run_review([{"inspect": self.first}, {"inspect": self.second},
                                           self.verdict([self.third, self.current_id])]))
        self.assertEqual(len(self.requests), 3)

    def test_unknown_frame_and_contradictory_judgment_still_rejected(self):
        with self.assertRaises(Halt):
            self.run_review([self.verdict(["f"*64, self.current_id]),
                             self.verdict([self.first, self.current_id], satisfied=False)])
        self.assertTrue(all(ids == [self.current_id] for _, ids in self.requests))

    def test_current_frame_only_costs_one_request(self):
        decision = self.verdict([self.current_id])
        self.assertEqual(self.run_review([decision]), decision)
        self.assertEqual(len(self.requests), 1)
