"""Explicitly simulated model responses; never benchmark success evidence."""
import json

PROMPT = 'INSTRUCTION = "Inspect the current screenshot and feedback. Propose exactly one legal GUI action as JSON."\n'
GRAPH = '''import prompt
from operators import Custom

class Workflow:
    async def run(self, task, ctx):
        propose = Custom(ctx, role="Custom")
        observation = await ctx.observe()
        for decision in range(MAX_DECISIONS):
            proposal = await propose(input={"instruction": task["instruction"], "history": observation["history"]}, instruction=prompt.INSTRUCTION, images=[observation["screenshot"]])
            if proposal["type"] == "finish":
                await ctx.finish(proposal.get("answer"))
                return
            result = await ctx.act(proposal)
            observation = result["observation"]
        await ctx.finish()
'''


def graph(decisions=3):
    return GRAPH.replace("MAX_DECISIONS", str(decisions))


class PracticeFixture:
    """A scripted practice responder, with deterministic graph edits for protocol checks."""
    def __init__(self):
        self.proposals = 0

    def __call__(self, role, messages, images):
        if role == "optimizer":
            self.proposals += 1
            count = 12 if self.proposals % 2 else 2
            return dict(modification=f"Change decision loop bound to {count}", graph=graph(count),
                prompt=PROMPT.replace("Inspect", "Carefully inspect"))
        if not images or not images[0].startswith("data:image/png;base64,"):
            raise ValueError("Practice responder requires a real screenshot")
        public_input = json.loads(messages[-1]["content"])
        index = len(public_input["history"])
        actions = [dict(type="click", x=120, y=105), dict(type="type", text="aflow"),
            dict(type="hotkey", keys=["Control", "A"]), dict(type="double_click", x=500, y=135),
            dict(type="drag", x=500, y=135, to_x=650, to_y=135),
            dict(type="scroll", dx=0, dy=240), dict(type="scroll", dx=0, dy=-240),
            dict(type="wait", seconds=0.05), dict(type="finish", answer=None)]
        return actions[min(index, len(actions)-1)]
