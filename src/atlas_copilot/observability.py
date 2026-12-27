from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AgentObservation:
    latency_ms: float
    token_estimate: int
    cost_usd: float
    status: str


class ObservabilityStore:
    def __init__(self) -> None:
        self._observations: list[AgentObservation] = []

    def record(self, observation: AgentObservation) -> None:
        self._observations.append(observation)

    def summary(self) -> dict[str, object]:
        count = len(self._observations)
        if not count:
            return {
                "runs": 0,
                "latency_ms_avg": 0.0,
                "latency_ms_p95": 0.0,
                "token_estimate_avg": 0.0,
                "cost_usd_total": 0.0,
                "success_rate": 0.0,
            }

        latencies = sorted(item.latency_ms for item in self._observations)
        p95_index = max(0, round(0.95 * (count - 1)))
        succeeded = sum(item.status == "completed" for item in self._observations)
        return {
            "runs": count,
            "latency_ms_avg": round(sum(latencies) / count, 2),
            "latency_ms_p95": round(latencies[p95_index], 2),
            "token_estimate_avg": round(
                sum(item.token_estimate for item in self._observations) / count,
                2,
            ),
            "cost_usd_total": round(
                sum(item.cost_usd for item in self._observations),
                6,
            ),
            "success_rate": round(succeeded / count, 4),
        }
