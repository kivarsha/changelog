"""Interpret owner reactions to a verified decision brief."""

from datetime import datetime


REACTIONS = {
    "+1": "recommendation",
    "rocket": "A",
    "tada": "B",
    "heart": "C",
    "-1": "hold",
    "confused": "question",
}


def select(reactions, brief_time, option_count):
    """Return the latest owner choice, or ambiguous when timestamps tie."""
    candidates = []
    for reaction in reactions:
        if not isinstance(reaction, dict) or not isinstance(reaction.get("user"), dict):
            raise ValueError("invalid reaction")
        if reaction["user"].get("login", "").casefold() != "kivarsha":
            continue
        content = reaction.get("content")
        if content not in REACTIONS:
            continue
        value = reaction.get("created_at")
        if not isinstance(value, str):
            raise ValueError("invalid reaction timestamp")
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if when.tzinfo is None:
            raise ValueError("invalid reaction timestamp")
        if when < brief_time:
            continue
        choice = REACTIONS[content]
        if choice in ("A", "B", "C") and "ABC".index(choice) >= option_count:
            choice = "invalid"
        candidates.append((when, reaction.get("id"), choice, content))
    if not candidates:
        return None
    latest = max(candidate[0] for candidate in candidates)
    matches = [candidate for candidate in candidates if candidate[0] == latest]
    if len(matches) != 1:
        return ("ambiguous", None, None)
    _, reaction_id, choice, content = matches[0]
    if type(reaction_id) is not int or reaction_id <= 0:
        raise ValueError("invalid reaction id")
    return (choice, reaction_id, content)
