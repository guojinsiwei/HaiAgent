"""Trusted evaluator: fresh environment, fresh process and fresh per-task state."""
from pathlib import Path
from .budget import BudgetStop, UnknownRequest
from .gui_broker import GuiBroker, EnvironmentFault
from .isolation import Isolation, IsolationUnavailable
from .practice_gui import PracticeGUI
from .records import Journal, save


class Evaluator:
    def __init__(self, config, budget, model, environment_factory=None):
        self.config, self.budget, self.model = config, budget, model
        self.environment_factory = environment_factory or PracticeGUI
        self.isolation = Isolation(config.get("isolation"))

    def evaluate(self, candidate, tasks, repeats, output, phase):
        output = Path(output)
        output.mkdir(parents=True, exist_ok=False)
        records = []
        for repeat in range(repeats):
            for task in tasks:
                self.budget.episode()
                episode_dir = output / f"repeat_{repeat}" / task["id"]
                episode_dir.mkdir(parents=True)
                journal = Journal(episode_dir / "events.jsonl")
                self.budget.check()
                # Scoring data never enters task arguments, IPC mounts or model prompts.
                before = self.model.totals.get(phase, dict(tokens=0, actual_usd=0.0)).copy()
                with self.environment_factory(task) as environment:
                    (episode_dir / "initial.png").write_bytes(environment.screenshot())
                    broker = GuiBroker(environment, self.model, self.budget, journal, self.config["episode"], phase)
                    status, error = "finished", None
                    try:
                        self.isolation.run(candidate, {"instruction": task["instruction"]}, broker)
                    except BudgetStop as exc:
                        status, error = "budget_stop", str(exc)
                    except UnknownRequest:
                        save(episode_dir / "result.json", dict(status="unknown_request", score=None))
                        raise
                    except IsolationUnavailable:
                        raise  # Environment/isolation failures cannot be relabeled as task zero.
                    except EnvironmentFault:
                        save(episode_dir / "result.json", dict(status="environment_error", score=None))
                        raise
                    except KeyboardInterrupt:
                        save(episode_dir / "result.json", dict(status="user_stop", score=None))
                        raise
                    except Exception as exc:
                        status, error = "program_error", type(exc).__name__ + ": " + str(exc)
                    (episode_dir / "final.png").write_bytes(environment.screenshot())
                    score = float(environment.score())
                    result = dict(task_id=task["id"], repeat=repeat, phase=phase, status=status,
                        score=score, error=error, simulated_model=self.config["model"]["provider"] == "mock",
                        benchmark=self.config["environment"]["kind"],
                        actual_usd=self.model.totals.get(phase, {}).get("actual_usd", 0.0)-before["actual_usd"],
                        actual_tokens=self.model.totals.get(phase, {}).get("tokens", 0)-before["tokens"])
                    save(episode_dir / "result.json", result)
                    records.append(result)
        summary = dict(score=sum(x["score"] for x in records)/len(records), episodes=records,
            eligible=all(x["status"] == "finished" for x in records))
        save(output / "summary.json", summary)
        return summary
