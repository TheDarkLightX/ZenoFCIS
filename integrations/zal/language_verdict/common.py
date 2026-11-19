from problem_language import require


def agree(condition, reason):
    require(condition, reason, "trusted-disagreement")


def artifact(path):
    require(path.is_file(), f"missing candidate evidence: {path.name}", "open")
    return path.read_bytes()
