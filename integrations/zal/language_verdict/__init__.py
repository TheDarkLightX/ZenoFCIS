"""Issue scalar, joint and reading verdicts from frozen declarations and proposed witnesses."""
from copy import deepcopy

from language_io import decode
from problem_language import Refusal, Stopped, admit
from .common import agree, artifact
from .joint import judge_joint
from .reading import check_definitions, check_reading
from .scalar import scalar_check

__all__ = ["agree", "artifact", "check_task", "check_reading", "check_definitions"]


def check_task(owner, issued, language_bytes, context, directory, candidate):
    """Use a new decoding of the bound task and language for each judgment."""
    task = decode(issued)
    try:
        tool, frozen = context["_verdict_inputs"]
        policy = decode(frozen)
        language = admit(decode(language_bytes), policy["profile"], policy["limits"], base=policy["base"])
        if candidate is not None:
            candidate = deepcopy(candidate)
            agree(candidate["task"] == task["id"], "candidate belongs to another task")
            agree(candidate["status"] == "found" or "credit" not in candidate, "credit requires a qualifying witness")
            agree(candidate["status"] in ("found", "certified-empty", "refuted", "unknown", "stopped"), "unissued task verdict")
        if task["adapter"]["kind"] == "joint":
            return deepcopy(judge_joint(owner, task, language, directory, policy["limits"], candidate))
        literals = policy["profile"]["literals"] if policy["credit_enabled"] else None
        scalar_check(owner, task, language, policy["limits"], tool, directory, candidate,
                     literals, comparison=context.get("comparison", False))
        return candidate
    except Stopped as error:
        if context.get("comparison"):
            raise Refusal(f"private verification incomplete: {error}", "open") from error
        raise
    except Refusal:
        raise
    except (IndexError, KeyError, TypeError, ValueError, AttributeError) as error:
        raise Refusal(f"invalid proposed evidence: {error}", "trusted-disagreement") from error
