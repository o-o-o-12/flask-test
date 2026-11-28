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


def answered_values(rules, answers):
    """Restore only answered rules; null remains an unanswered item."""
    return {str(rule["Rule_ID"]): answer for rule, answer in zip(rules, answers) if answer != "null"}


def normalized_answer(value):
    """Keep the existing missing-answer convention when serializing the session."""
    if value is None or str(value).strip() == "":
        return "null"
    return str(int(value))


def serialize_answers(rules, user_answers):
    """Serialize the current rule order using the existing positional CSV contract."""
    answers = [normalized_answer(user_answers.get(str(rule["Rule_ID"]))) for rule in rules]
    scores = [int(answer) for answer in answers if answer != "null"]
    return ",".join(answers), sum(scores), int(len(scores) == len(rules))


def result_context(result, data):
    """Validate saved records before building any result presentation."""
    if not result or not data:
        return None
    rules, saved, remediations, standard = data
    return {
        "result": result,
        "rules": rules,
        "rows": answer_rows(rules, saved["Answer"], remediations),
        "standard": standard,
    }


def group_answer_rows(rows):
    """Collect every rule once under its supported answer category."""
    categories = {"-2": "not_met", "0": "partly", "1": "partly", "2": "met", "null": "unchecked"}
    groups = {"not_met": [], "partly": [], "met": [], "unchecked": []}
    for row in rows:
        groups[categories[row[1]]].append(row)
    return groups


def finding_details(rows):
    return [[rule, correction] for rule, _, correction in rows]


def first_finding(rows):
    if not rows:
        return []
    return [rows[0][0], rows[0][2]]
