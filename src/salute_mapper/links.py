"""Link ranking for one capability of one HA device. Never combine unrelated devices."""

from collections.abc import Sequence


def shares_channel_prefix(primary_entity_id: str, candidate_entity_id: str) -> bool:
    """Match complete object IDs or channel suffixes, so l1 never selects l10."""
    primary = primary_entity_id.partition(".")[2]
    candidate = candidate_entity_id.partition(".")[2]
    return bool(primary) and (candidate == primary or candidate.startswith(f"{primary}_"))


def choose_channel(primary: str, candidates: Sequence[str]) -> tuple[int | None, str]:
    """Return a suggestion index and explanation. User mappings take precedence."""
    if not candidates:
        return None, "no_match"
    if len(candidates) == 1:
        return 0, "only_candidate"
    matches = [i for i, key in enumerate(candidates) if shares_channel_prefix(primary, key)]
    if len(matches) == 1:
        return matches[0], "channel"
    return None, "ambiguous"
