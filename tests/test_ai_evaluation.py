from __future__ import annotations

import json
from pathlib import Path

from app.auth import InMemoryRateLimiter


DATASET_PATH = Path(__file__).with_name("ai_evaluation_dataset.json")


def test_phase3_local_ai_evaluation_dataset(client):
    client.app.state.ai_assistant_limiter = InMemoryRateLimiter(100, 60)
    cases = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    results = []
    for case in cases:
        response = client.post(
            "/api/v1/ai/assistant",
            headers={"Origin": "http://testserver"},
            json={"question": case["question"]},
        )
        assert response.status_code == 200
        payload = response.json()
        slugs = {source["slug"] for source in payload["sources"]}
        expected_found = (
            bool(case["expected_evidence"])
            and case["expected_evidence"] in slugs
        )
        result = {
            "id": case["id"],
            "abstained": payload["abstained"],
            "expected_abstain": case["expect_abstain"],
            "expected_evidence_found": expected_found,
            "evidence_strength": payload["evidence_strength"],
            "provider": payload["provider"],
        }
        results.append(result)

    mismatches = [
        result
        for result in results
        if result["abstained"] != result["expected_abstain"]
    ]
    assert not mismatches, mismatches
    assert results[0]["expected_evidence_found"] is True
    assert results[1]["expected_evidence_found"] is True
