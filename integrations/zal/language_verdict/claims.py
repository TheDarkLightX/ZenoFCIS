"""The one refusal table behind the --claim door on every 2.8 interface.

The standalone check, the session ledger and the table command all answer
named claims from this list. A refused feature is gone from the code; the
table is the only place its name remains.
"""
from argparse import Action

from .wire import Refusal

# Claims 2.8 refuses, each a feature earlier rounds carried in the trusted
# path: joint design attribution, certified-empty, general integer readings,
# scalar credit, transfer scoring, automatic completion.
GATED = ("joint design attribution", "certified-empty", "general integer readings",
         "scalar credit", "transfer scoring", "automatic completion")


def reason(claim):
    return f"{claim} is not offered in 2.8"


def refuse(claim):
    raise Refusal(reason(claim), "not-offered")


def document(claim):
    """The closed refusal envelope emitted at a --claim door."""
    return {"status": "not-offered", "reason": reason(claim)}


class RefuseClaim(Action):
    def __call__(self, parser, namespace, values, option_string=None):
        # A refusal has no dependency on the ordinary command's operands.
        refuse(values)


def claim_argument(parser):
    parser.add_argument("--claim", choices=GATED, action=RefuseClaim,
                        help="Request a named claim and its release decision")
