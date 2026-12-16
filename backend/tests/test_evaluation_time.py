from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.services import evaluation_service as evaluation


@pytest.mark.parametrize("missing", ["lost", "found", "both", "neither"])
def test_evaluation_uses_only_event_time(missing):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    category = uuid4()
    posts = [
        SimpleNamespace(
            id=uuid4(),
            post_type=kind,
            title="Backpack",
            category_id=category,
            location_name="Hanoi",
            event_time=None if missing in (kind.value, "both") else now,
            created_at=now,
        )
        for kind in (evaluation.PostTypeEnum.lost, evaluation.PostTypeEnum.found)
    ]
    pair = SimpleNamespace(
        id=uuid4(), lost_post_id=posts[0].id, found_post_id=posts[1].id, notes=None
    )
    objects = [
        (
            SimpleNamespace(id=uuid4(), post_id=post.id, label="backpack", is_primary=True),
            SimpleNamespace(image_embedding=vector),
        )
        for post, vector in zip(posts, ([1, 0], [0.8, 0.6]), strict=True)
    ]
    db = MagicMock()
    db.query.return_value.order_by.return_value.all.return_value = [pair]
    db.query.return_value.all.side_effect = [posts, []]
    db.query.return_value.outerjoin.return_value.all.return_value = objects
    result = evaluation.EvaluationService().evaluate_ground_truths(
        db, active_algorithm="greedy_bipartite"
    )
    scores = result["pair_details"][0]["scores"]
    has_time = missing == "neither"
    assert scores["time_score"] == (1.0 if has_time else None)
    expected = (
        0.45 * scores["image_score"]
        + 0.25 * scores["category_score"]
        + 0.20 * scores["location_score"]
        + (0.10 if has_time else 0)
    ) / (1 if has_time else 0.9)
    assert scores["total_score"] == pytest.approx(expected, abs=0.0001)
