"""Validate the existing positional save format at one shared workflow boundary."""

ANSWER_VALUES = {"-2", "0", "1", "2", "null"}


def validated_answers(rules, answer_csv):
    """Return one supported answer per rule, or reject an ambiguous stored record."""
    answers = answer_csv.split(",") if isinstance(answer_csv, str) else []
    if len(answers) != len(rules) or any(answer not in ANSWER_VALUES for answer in answers):
        raise ValueError("Saved answers do not match this standard's rules.")
    return answers


def answer_rows(rules, answer_csv, remediations):
    """Pair repeated answers by position and recommendations by stable rule identity."""
    answers = validated_answers(rules, answer_csv)
    corrections = {item["Rule_ID"]: item["Corrections"] for item in remediations}
    return [
        (rule, answer, corrections.get(rule["Rule_ID"], ""))
        for rule, answer in zip(rules, answers)
    ]
