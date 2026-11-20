"""The claim vocabulary at the 2.8 issuer and trial interfaces.

The refusal table lives in `language_verdict.claims` so the standalone check
answers the same claims from the same list; this module only re-exports it
for producer doors.
"""
from language_verdict.claims import (GATED, RefuseClaim, claim_argument,  # noqa: F401
                                     document, reason, refuse)
