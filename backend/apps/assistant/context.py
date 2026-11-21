import re


def minimize_text(value, limit):
    value = re.sub(r"https?://\S+|\b\S+@\S+\b", "[redacted]", value)
    value = re.sub(r"\beyJ[A-Za-z0-9_.-]+|\b[A-Za-z0-9_-]{32,}\b", "[redacted]", value)
    value = re.sub(r"(?<!\w)\+?\d[\d ()-]{6,}\d(?!\w)", "[redacted]", value)
    return " ".join(re.sub(r"<[^>]*>", " ", value).split())[:limit]


def task_context(values):
    context = {
        "task": minimize_text(values["task"], 600),
        "language": values["language"],
        "query": minimize_text(values.get("query", " ".join(values["task"].split()[:8])), 150),
        "owned": [
            {"specifications": {k: minimize_text(v, 80) for k, v in item["specifications"].items()}}
            for item in values["owned"]
        ],
        "required_specs": {k: minimize_text(v, 80) for k, v in values["required_specs"].items()},
    }
    for key in ("sector", "package", "budget_minor", "currency"):
        if key in values:
            context[key] = values[key]
    for key in ("start_date", "end_date"):
        if key in values:
            context[key] = values[key].isoformat()
    return context
