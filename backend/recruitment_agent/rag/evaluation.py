from recruitment_agent.rag.types import RetrievalMetrics


def evaluate_rankings(
    expected_ids: list[str], ranked_ids: list[list[str]], k: int
) -> RetrievalMetrics:
    if len(expected_ids) != len(ranked_ids):
        raise ValueError("Expected IDs and rankings must contain the same number of queries")
    if not expected_ids:
        return RetrievalMetrics(recall_at_k=0, mean_reciprocal_rank=0, query_count=0)
    recalls = 0
    reciprocal_sum = 0.0
    for expected, ranking in zip(expected_ids, ranked_ids, strict=True):
        top = ranking[:k]
        if expected in top:
            recalls += 1
        if expected in ranking:
            reciprocal_sum += 1 / (ranking.index(expected) + 1)
    count = len(expected_ids)
    return RetrievalMetrics(
        recall_at_k=recalls / count,
        mean_reciprocal_rank=reciprocal_sum / count,
        query_count=count,
    )
