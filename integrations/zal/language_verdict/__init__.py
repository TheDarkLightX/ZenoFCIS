"""Issue scalar, joint and reading verdicts from frozen declarations and proposed witnesses."""
from language_offer import refuse

from language_io import decode
from problem_language import Refusal, Stopped, admit
from .common import agree, artifact
from .joint import judge_joint, menu_check
from .reading import check_definitions, check_reading
from .scalar import scalar_check

__all__ = ["agree", "artifact", "check_task", "check_reading", "check_definitions"]


def joint_menu(owner, issued, language_bytes, context, directory):
    policy = decode(context["_verdict_inputs"][1])
    language = admit(decode(language_bytes), policy["profile"], policy["limits"], base=policy["base"])
    menu_check(owner, decode(issued), language, directory, policy["limits"])


def check_task(owner, issued, language_bytes, context, directory, candidate):
    """Use a new decoding of the bound task and language for each judgment."""
    task = decode(issued)
    try:
        tool, frozen = context["_verdict_inputs"]
        policy = decode(frozen)
        language = admit(decode(language_bytes), policy["profile"], policy["limits"], base=policy["base"])
        if candidate is not None:
            agree(candidate["task"] == task["id"], "candidate belongs to another task")
            if "credit" in candidate:
                refuse("scalar credit")
            agree(candidate["status"] in ("found", "certified-empty", "refuted", "unknown", "stopped", "not-offered"),
                  "unissued task verdict")
        if policy["credit_enabled"]:
            refuse("scalar credit")
        if task["adapter"]["kind"] == "joint":
            return judge_joint(owner, task, language, directory, policy["limits"], candidate)
        return scalar_check(owner, task, language, policy["limits"], tool, directory, candidate)
    except Stopped as error:
        if context.get("comparison"):
            raise Refusal(f"private verification incomplete: {error}", "open") from error
        raise
    except Refusal:
        raise
    except (IndexError, KeyError, TypeError, ValueError, AttributeError) as error:
        raise Refusal(f"invalid proposed evidence: {error}", "trusted-disagreement") from error
