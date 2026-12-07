"""No-network SDK contract tests and proposal accounting failures."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from hld_gui.contracts import Usage
from hld_gui.learning import Feedback, Gate, learn
from hld_gui.proposals import OpenAIProposer, ProposalError, SYSTEM
from hld_gui.schema import Bundle, Paradigm, Step


def candidate():
    return Bundle((Paradigm("conflict", "step", (Step("monitor"), Step("planner"), Step("solver")),
                            when={"evidence_conflict": True}),)).to_dict()


def state():
    return {"parent": Bundle().to_dict(), "training": [
        {"task_id": "train-a", "trace": {"signals": {"evidence_conflict": True}},
         "attribution": "coordination", "split": "train"}]}


def sdk(text=None, *, finish="stop", usage=Usage(100, 20)):
    response = SimpleNamespace(id="request-a", model="offline", usage=SimpleNamespace(
        prompt_tokens=usage.input_tokens, completion_tokens=usage.output_tokens),
        choices=[SimpleNamespace(finish_reason=finish, message=SimpleNamespace(
            content=text if text is not None else json.dumps({"candidate": candidate(), "hypothesis": "Fresh evidence first"}),
            tool_calls=None, refusal=None))])
    call = Mock(return_value=response)
    return SimpleNamespace(max_retries=0, chat=SimpleNamespace(completions=SimpleNamespace(create=call))), response


class ProposalTests(unittest.TestCase):
    def test_sdk_wire_and_valid_candidate(self):
        client, _ = sdk()
        proposer = OpenAIProposer(client, model="offline", max_tokens=1234, timeout=17)
        supplied = state()
        result = proposer(supplied)
        self.assertEqual(result.usage, Usage(100, 20))
        self.assertEqual(Bundle.from_dict(result.candidate).to_dict(), candidate())
        args = client.chat.completions.create.call_args.kwargs
        self.assertEqual((args["model"], args["max_tokens"], args["timeout"], args["temperature"]),
                         ("offline", 1234, 17, 0))
        self.assertEqual(args["messages"][0], {"role": "system", "content": SYSTEM})
        self.assertEqual(json.loads(args["messages"][1]["content"]), supplied)
        self.assertEqual(client.chat.completions.create.call_count, 1)
        self.assertNotIn("response_format", args)

    def test_split_and_serialization_errors_make_no_request(self):
        client, _ = sdk()
        proposer = OpenAIProposer(client, model="offline")
        for payload in ({**state(), "test": []}, {"parent": {}, "training": []},
                        {"parent": {}, "training": [{"split": "confirmation"}]},
                        {"parent": {}, "training": [{"split": "train", "trace": float("nan")}]}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                proposer(payload)
        client.chat.completions.create.assert_not_called()

    def test_duplicate_nested_keys_and_non_json_outputs_are_rejected_with_usage(self):
        for text in ('{"candidate":{"schema_version":1,"schema_version":2},"hypothesis":"h"}',
                     '{"candidate":{},"hypothesis":"h","hypothesis":"other"}',
                     '```json\n{"candidate":{},"hypothesis":"h"}\n```',
                     '{"candidate":{},"hypothesis":"h"} trailing',
                     '{"candidate":{"priority":NaN},"hypothesis":"h"}',
                     '{"candidate":{},"hypothesis":"h","extra":1}',
                     '{"candidate":[],"hypothesis":"h"}'):
            with self.subTest(text=text):
                client, _ = sdk(text)
                with self.assertRaises(ProposalError) as caught:
                    OpenAIProposer(client, model="offline")(state())
                self.assertEqual(caught.exception.kind, "invalid_json")
                self.assertEqual(caught.exception.usage, Usage(100, 20))
                self.assertEqual(caught.exception.request_id, "request-a")
                self.assertEqual(client.chat.completions.create.call_count, 1)

    def test_truncation_keeps_measured_usage_and_is_not_retried(self):
        client, _ = sdk(finish="length")
        with self.assertRaises(ProposalError) as caught:
            OpenAIProposer(client, model="offline")(state())
        self.assertEqual(caught.exception.kind, "incomplete_response")
        self.assertEqual(caught.exception.usage.tokens, 120)
        self.assertEqual(client.chat.completions.create.call_count, 1)

    def test_unknown_usage_preserves_known_component(self):
        client, _ = sdk(usage=Usage(100, None))
        with self.assertRaises(ProposalError) as caught:
            OpenAIProposer(client, model="offline")(state())
        self.assertEqual(caught.exception.kind, "unknown_usage")
        self.assertEqual(caught.exception.usage, Usage(100, None))

    def test_transport_error_does_not_expose_provider_message_or_retry(self):
        client, _ = sdk()
        client.chat.completions.create.side_effect = RuntimeError("secret token and payload")
        with self.assertRaises(ProposalError) as caught:
            OpenAIProposer(client, model="offline")(state())
        self.assertEqual(caught.exception.kind, "transport")
        self.assertIsNone(caught.exception.usage.tokens)
        self.assertNotIn("secret", str(caught.exception))
        self.assertEqual(client.chat.completions.create.call_count, 1)

    def test_sdk_retries_must_be_disabled_by_caller(self):
        client, _ = sdk()
        client.max_retries = 2
        with self.assertRaisesRegex(ValueError, "max_retries=0"):
            OpenAIProposer(client, model="offline")
        self.assertEqual(client.max_retries, 2)
        client.chat.completions.create.assert_not_called()

    def test_unsupported_envelopes_rejected(self):
        for modification in ("choices", "refusal", "tool_calls", "content"):
            client, response = sdk()
            if modification == "choices":
                response.choices = []
            else:
                setattr(response.choices[0].message, modification, None if modification == "content" else ["unexpected"])
            with self.subTest(modification=modification), self.assertRaises(ProposalError):
                OpenAIProposer(client, model="offline")(state())

    def test_candidate_semantics_deferred_to_learning_with_cost_preserved(self):
        invalid = candidate()
        invalid["paradigms"][0]["steps"][0]["role"] = "sixth-role"
        client, _ = sdk(json.dumps({"candidate": invalid, "hypothesis": "invalid role"}))
        evaluate = Mock()
        result = learn(Bundle(), [Feedback("train", {})], ["dev"], ["confirm"],
                       OpenAIProposer(client, model="offline"), evaluate, gate=Gate(min_cases=1))
        self.assertFalse(result.approved)
        self.assertEqual(result.proposal_usage, Usage(100, 20))
        evaluate.assert_not_called()

    def test_failed_response_cost_reaches_learning_receipt(self):
        client, _ = sdk(finish="length")
        evaluate = Mock()
        result = learn(Bundle(), [Feedback("train", {})], ["dev"], ["confirm"],
                       OpenAIProposer(client, model="offline"), evaluate, gate=Gate(min_cases=1))
        self.assertFalse(result.approved)
        self.assertEqual(result.proposal_usage, Usage(100, 20))
        evaluate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
