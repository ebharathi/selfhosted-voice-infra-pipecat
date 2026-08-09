"""Verifies flows/usage.py's UsageTracker sums MetricsFrame data correctly
and prices it against PRICING — no DB, no live pipeline.

Run: python tests/test_usage.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipecat.frames.frames import MetricsFrame
from pipecat.metrics.metrics import LLMTokenUsage, LLMUsageMetricsData, STTUsage, STTUsageMetricsData, TTSUsageMetricsData
from pipecat.observers.base_observer import FramePushed
from pipecat.processors.frame_processor import FrameDirection

from flows.usage import PRICING, UsageTracker


def _pushed(frame) -> FramePushed:
    return FramePushed(source=None, destination=None, frame=frame, direction=FrameDirection.DOWNSTREAM, timestamp=0)


def main():
    tracker = UsageTracker()

    stt_frame = MetricsFrame(data=[STTUsageMetricsData(processor="stt", value=STTUsage(audio_seconds=10.0))])
    tts_frame = MetricsFrame(data=[TTSUsageMetricsData(processor="tts", value=120)])
    llm_frame = MetricsFrame(
        data=[
            LLMUsageMetricsData(
                processor="llm",
                value=LLMTokenUsage(prompt_tokens=1000, completion_tokens=200, total_tokens=1200),
            )
        ]
    )

    async def push_all():
        for frame in (stt_frame, tts_frame, llm_frame):
            await tracker.on_push_frame(_pushed(frame))
            await tracker.on_push_frame(_pushed(frame))  # duplicate push (same frame object) must not double-count

    asyncio.run(push_all())

    totals = tracker.totals()
    assert totals["stt_audio_seconds"] == 10.0, totals
    assert totals["tts_characters"] == 120, totals
    assert totals["llm_prompt_tokens"] == 1000, totals
    assert totals["llm_completion_tokens"] == 200, totals

    expected_cost = round(
        10.0 * PRICING["stt_per_second"]
        + 120 * PRICING["tts_per_character"]
        + 1000 * PRICING["llm_prompt_per_token"]
        + 200 * PRICING["llm_completion_per_token"],
        6,
    )
    assert totals["cost_usd"] == expected_cost, totals

    print(f"OK: usage summed once despite duplicate frame pushes, cost_usd={totals['cost_usd']}")


if __name__ == "__main__":
    main()
