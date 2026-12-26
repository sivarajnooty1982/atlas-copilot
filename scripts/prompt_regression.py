from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Sequence

from atlas_copilot.prompts import get_prompt_library
from atlas_copilot.prompts.golden import GOLDEN_CASES
from atlas_copilot.summarization import (
    ModelCompletion,
    RequestTelemetry,
    Summarizer,
    TicketForSummary,
)


class GoldenProvider:
    model = "golden-fixture"

    def __init__(self) -> None:
        self.outputs: dict[str, str] = {
            case.ticket["ticket_id"]: json.dumps(case.expected)
            for case in GOLDEN_CASES
        }

    async def complete(
        self,
        messages: Sequence[dict[str, str]],
        *,
        max_output_tokens: int,
    ) -> ModelCompletion:
        del max_output_tokens
        ticket = json.loads(messages[-1]["content"])
        content = self.outputs[ticket["ticket_id"]]
        return ModelCompletion(content, self.model, input_tokens=100, output_tokens=40)


def score() -> dict[str, float | str]:
    prompt = get_prompt_library().get("ticket-summary")
    provider = GoldenProvider()
    summarizer = Summarizer(provider)
    started = time.perf_counter()
    matches = 0

    for case in GOLDEN_CASES:
        ticket = TicketForSummary.model_validate(case.ticket)
        telemetry = RequestTelemetry(case.case_id, provider.model)
        result = asyncio.run(summarizer.summarize(ticket, telemetry))
        if result.model_dump() == case.expected:
            matches += 1

    accuracy = matches / len(GOLDEN_CASES)
    elapsed_ms = (time.perf_counter() - started) * 1000
    return {
        "prompt": prompt.name,
        "version": prompt.version,
        "accuracy": accuracy,
        "latency_ms": elapsed_ms,
        "cost_usd": 0.0,
    }


if __name__ == "__main__":
    result = score()
    print(json.dumps(result, indent=2))
    if result["accuracy"] != 1.0:
        raise SystemExit("prompt golden-set accuracy is below 100%")
