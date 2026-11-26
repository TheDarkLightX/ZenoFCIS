"""Invocation-owned work for finite profile-2/3 admission and interpretation.

One abstract unit is one admission/evaluator visit or one domain/graph item.
Existing row, traversal and evaluator counters retain their own meters and units;
this profile never binds or replaces a legacy counter.
The meter is resource scratch: it can stop an invocation, never choose a
decision, certify a partial check or escape through a checked result. A
ContextVar only carries the explicitly bound meter down the synchronous call
stack; generators capture their meter without retaining a context across yield.
"""
import contextlib
from contextvars import ContextVar
from functools import wraps
import json
import sys

from finite_program import Work, Allowance, BudgetStop
from finite_program import Work as WorkType

PROFILE = 'zal/model-work/1'
# Upper bound on charged work under the former profile-2/3 caps. The largest
# route is check with four games. Its nested fixed-point chains have at most
# N+1 iterations each, and its three-priority solver recurses on fewer nodes
# in both branches and on fewer priorities in the first. See the legacy
# envelope calculation in docs/zal/BOUND.md and docs/zal/work_bound.py.
DEFAULT_BUDGET_WORK = 22_993_671_244_947_225_418_858

_CURRENT = ContextVar('zal_model_work', default=None)


class InvalidBudget(ValueError):
    """Invalid caller resource policy, distinct from a spent allowance."""


class Exhausted(BudgetStop):
    def __init__(self, work, limit, reason='model-work-budget-exhausted'):
        super().__init__(reason)
        self.work, self.limit, self.reason = work, limit, reason

    def report(self):
        return {'status': 'UNKNOWN', 'reason': self.reason, 'work': self.work,
                'budget_work': self.limit, 'work_profile': PROFILE,
                'coverage': 'incomplete', 'authority': 'none'}


def current():
    """Resource-only scratch for this invocation; never retain or share it."""
    return _CURRENT.get()


def meter():
    work = current()
    return Work(DEFAULT_BUDGET_WORK) if work is None else work


def _validate_budget(budget_work):
    if type(budget_work) is not int or budget_work < 0:
        raise InvalidBudget('nonnegative integer budget-work required')


def for_budget(budget_work, work=None):
    """Respect a nested allowance without resetting the invocation's spending."""
    _validate_budget(budget_work)
    if work is not None:
        return work
    parent = current()
    if parent is None:
        return Work(budget_work)
    if budget_work >= parent.limit - parent.used:
        return parent
    return Allowance(parent, budget_work, parent.used)


@contextlib.contextmanager
def using(*, budget_work=None, work=None):
    """Bind one exclusive caller meter; nested operations reuse it by default."""
    if budget_work is not None and work is not None:
        raise InvalidBudget('choose budget-work or an existing meter')
    if budget_work is not None:
        work = for_budget(budget_work)
    elif work is None:
        work = meter()
    if (not isinstance(work, (WorkType, Allowance)) or type(work.limit) is not int
            or type(work.used) is not int or not 0 <= work.used <= work.limit):
        raise InvalidBudget('exclusive valid invocation work meter required')
    parent = current()
    if parent is not None and work is not parent and not (
            isinstance(work, Allowance) and work.parent is parent):
        raise InvalidBudget('nested work must spend the enclosing invocation meter')
    token = _CURRENT.set(work)
    try:
        yield work
    except Exhausted:
        raise
    except MemoryError as error:
        raise Exhausted(work.used, work.limit, 'model-memory-exhausted') from error
    finally:
        _CURRENT.reset(token)


def bounded(function):
    """Bound model work independently of an API's existing work counters.

    budget_work and _work keep their original API meanings. A model allowance
    is selected explicitly with using(); nested calls reuse it without reset.
    """
    @wraps(function)
    def call(*args, **kwargs):
        with using():
            return function(*args, **kwargs)
    return call


def charge():
    # Primitive helpers are also usable independently on bounded syntax nodes.
    # Every operation that can enumerate a domain establishes a scope or meter.
    work = current()
    if work is not None:
        spend(work)


def spend(work):
    """Preserve measured work even for a generator consumed without a scope."""
    try:
        work.charge()
    except BudgetStop as error:
        raise Exhausted(work.used, work.limit) from error


def items(values, work=None):
    """Charge before yielding each item; never install context across a yield."""
    work = meter() if work is None else work
    for value in values:
        spend(work)
        yield value


def add_argument(parser, *, dest="budget_work", root=False):
    # Keep every run.py spelling so each value can be validated before choosing the minimum.
    collect = root or dest == "command_model_budget_work"
    parser.add_argument('--model-budget-work' if root else '--budget-work', type=int, dest=dest,
                        action='append' if collect else 'store',
                        help=f'finite profile 2/3 counted visits. The derived compatibility allowance '
                             f'({DEFAULT_BUDGET_WORK} by default) is effectively no work cutoff under ordinary '
                             f'process limits. For a practical cutoff, supply a smaller allowance. '
                             f'Exhaustion is UNKNOWN. run.py uses the smallest supplied model allowance.')


def command(action, budget_work=None, *additional_budgets):
    """CLI boundary: no verdict or output-file publication after a budget stop."""
    try:
        supplied = [value for value in (budget_work, *additional_budgets) if value is not None]
        for value in supplied:
            _validate_budget(value)
        work = for_budget(min(supplied)) if supplied else meter()
        with using(work=work):
            return action()
    except Exhausted as error:
        print(json.dumps(Exhausted(work.used, work.limit, error.reason).report()))
        return 2
    except InvalidBudget as error:
        print(json.dumps({'status': 'refused', 'reason': str(error), 'authority': 'none'}), file=sys.stderr)
        return 2
