"""Per-call cost tracking: sums pipecat's own usage metrics (STT seconds,
TTS characters, LLM tokens — emitted as MetricsFrame because
PipelineParams(enable_usage_metrics=True) is set in servers/twilio_server.py)
and prices them against OpenAI's list rates.

Attach one UsageTracker per call as a pipeline observer, then read
.totals() after the call ends — same frame-watching approach as pipecat's
own MetricsLogObserver.
"""

from __future__ import annotations

from pipecat.frames.frames import MetricsFrame
from pipecat.metrics.metrics import LLMUsageMetricsData, STTUsageMetricsData, TTSUsageMetricsData
from pipecat.observers.base_observer import BaseObserver, FramePushed

# ponytail: OpenAI list pricing as of 2026-08, USD, for the models
# hardcoded in servers/twilio_server.py (gpt-4o-mini / gpt-4o-transcribe /
# gpt-4o-mini-tts). Update these if the models or rates change — cost
# figures below only mean anything if this stays current.
PRICING = {
    "llm_prompt_per_token": 0.15 / 1_000_000,
    "llm_completion_per_token": 0.60 / 1_000_000,
    "stt_per_second": 0.006 / 60,
    "tts_per_character": 15.0 / 1_000_000,
}


class UsageTracker(BaseObserver):
    """Accumulates STT/TTS/LLM usage for one call."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.stt_audio_seconds = 0.0
        self.tts_characters = 0
        self.llm_prompt_tokens = 0
        self.llm_completion_tokens = 0
        self._frames_seen = set()

    async def on_push_frame(self, data: FramePushed) -> None:
        frame = data.frame
        if not isinstance(frame, MetricsFrame) or frame.id in self._frames_seen:
            return
        self._frames_seen.add(frame.id)

        for metrics_data in frame.data:
            if isinstance(metrics_data, STTUsageMetricsData):
                self.stt_audio_seconds += metrics_data.value.audio_seconds
            elif isinstance(metrics_data, TTSUsageMetricsData):
                self.tts_characters += metrics_data.value
            elif isinstance(metrics_data, LLMUsageMetricsData):
                self.llm_prompt_tokens += metrics_data.value.prompt_tokens
                self.llm_completion_tokens += metrics_data.value.completion_tokens

    def cost_usd(self) -> float:
        return round(
            self.stt_audio_seconds * PRICING["stt_per_second"]
            + self.tts_characters * PRICING["tts_per_character"]
            + self.llm_prompt_tokens * PRICING["llm_prompt_per_token"]
            + self.llm_completion_tokens * PRICING["llm_completion_per_token"],
            6,
        )

    def totals(self) -> dict:
        return {
            "stt_audio_seconds": self.stt_audio_seconds,
            "tts_characters": self.tts_characters,
            "llm_prompt_tokens": self.llm_prompt_tokens,
            "llm_completion_tokens": self.llm_completion_tokens,
            "cost_usd": self.cost_usd(),
        }
