"""Read the checked verdict and the separately recorded proposer observations for route tests."""
from pathlib import Path
from finite_evidence import read_json


def observations(out, verdict):
    path = Path(out) / 'proposal.json'
    if not path.exists():
        return verdict
    proposal = read_json(path)
    return {**proposal, **verdict, 'proposal': proposal}
