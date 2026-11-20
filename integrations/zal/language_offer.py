"""The claim vocabulary at the 2.8 issuer and trial interfaces."""
from argparse import Action

from problem_language import Refusal

GATED = ("joint design attribution", "certified-empty", "general integer readings",
         "scalar credit", "transfer scoring", "automatic completion")


def reason(claim):
    return f"{claim} is not offered in 2.8"


def refuse(claim):
    raise Refusal(reason(claim), "not-offered")


class RefuseClaim(Action):
    def __call__(self, parser, namespace, values, option_string=None):
        # A refusal has no dependency on the ordinary command's operands.
        refuse(values)


def claim_argument(parser):
    parser.add_argument("--claim", choices=GATED, action=RefuseClaim, help="Request a named claim and its release decision")
