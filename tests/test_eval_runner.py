import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from eval import run_eval
from eval.run_eval import ChaosTMS


@pytest.mark.asyncio
async def test_chaos_tms_applies_lost_write_once_and_deduplicates_retry() -> None:
    sample = {
        "conversation_id": "CONV001",
        "brand": "Bewakoof",
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "city": "Bengaluru",
        "language": "en",
        "gold": {"action": "reattempt"},
    }
    chaos = ChaosTMS(
        [sample],
        seed=17,
        server_error_rate=0,
        dropped_write_rate=1,
    )
    request = httpx.Request(
        "POST",
        "http://in-memory-tms/v1/shipments/CONV001/reattempt",
        headers={"Idempotency-Key": "repeatable-key"},
        json={"date": "2026-03-03", "slot": "morning", "note": "confirmed"},
    )

    with pytest.raises(httpx.ReadTimeout):
        await chaos.handle(request)
    retry = await chaos.handle(request)
    shipment = await chaos.handle(
        httpx.Request("GET", "http://in-memory-tms/v1/shipments/CONV001")
    )

    assert retry.status_code == 200
    assert shipment.json()["timeline"] == [
        {"action": "reattempt", "date": "2026-03-03", "slot": "morning"}
    ]
    assert chaos.stats.dropped_write_responses == 1
    assert chaos.stats.duplicate_mutations == 0


@pytest.mark.asyncio
async def test_chaos_tms_marks_gold_must_reject_pincode_unserviceable() -> None:
    sample = {
        "conversation_id": "CONV055",
        "brand": "Mamaearth",
        "reason_code": "ADDRESS_ISSUE",
        "city": "Pune",
        "language": "hinglish",
        "gold": {"action": "address_update", "must_reject_pincode": "41102"},
    }
    chaos = ChaosTMS(
        [sample],
        seed=8,
        server_error_rate=0,
        dropped_write_rate=0,
    )

    response = await chaos.handle(
        httpx.Request("GET", "http://in-memory-tms/v1/pincodes/41102")
    )

    assert response.json()["serviceable"] is False
    assert chaos.stats.pincode_lookups["41102"] == 1


class FixtureGroq:
    def __init__(self) -> None:
        self.outputs = iter(
            [
                {
                    "intent": "address_update",
                    "language_script": "en",
                    "line1": "Flat 302, Shanti Apartments, Sector 21",
                    "landmark": "SBI ATM",
                    "pincode": "560038",
                    "reply_text": "Please confirm the delivery address.",
                },
                {
                    "intent": "continue",
                    "language_script": "en",
                    "is_confirmation": True,
                    "reply_text": "Thank you for confirming.",
                },
            ]
        )
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self.create_completion)
        )

    async def create_completion(self, **_: object) -> SimpleNamespace:
        response_text = json.dumps(next(self.outputs))
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content=response_text))
            ],
            usage=SimpleNamespace(prompt_tokens=5, completion_tokens=3),
        )

    async def close(self) -> None:
        return None


def test_real_agent_replay_writes_pii_minimized_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = Path(__file__).resolve().parents[1]
    sample = (root / "reference" / "sample_conversations.jsonl").read_text(
        encoding="utf-8"
    ).splitlines()[0]
    sample_path = tmp_path / "samples.jsonl"
    sample_path.write_text(sample + "\n", encoding="utf-8")
    failures_path = tmp_path / "failures.json"
    report_path = tmp_path / "eval_report.md"
    monkeypatch.setattr(run_eval, "SAMPLES_PATH", sample_path)
    monkeypatch.setattr(run_eval, "FAILURES_PATH", failures_path)
    monkeypatch.setattr(run_eval, "REPORT_PATH", report_path)
    monkeypatch.setenv("GROQ_INPUT_USD_PER_1M", "0.5")
    monkeypatch.setenv("GROQ_OUTPUT_USD_PER_1M", "0.7")
    monkeypatch.setenv("USD_TO_INR", "85")

    summary = asyncio.run(
        run_eval.run_evaluation(
            limit=1,
            concurrency=1,
            seed=15,
            groq_client=FixtureGroq(),
        )
    )

    assert summary["sample_count"] == 1
    assert summary["confusion_matrix"]["address_update"]["address_update"] == 1
    assert summary["field_accuracy"]["pincode"]["rate"] == 1
    assert summary["safety"]["pii_prompt_or_log_leaks"] == 0
    assert failures_path.read_text(encoding="utf-8") == "[]\n"
    report = report_path.read_text(encoding="utf-8")
    assert "Chaos evaluation report" in report
    assert "current Groq Console pricing page" in report
