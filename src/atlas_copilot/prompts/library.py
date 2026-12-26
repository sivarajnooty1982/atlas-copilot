from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PromptTemplate:
    name: str
    version: str
    system: str
    retry: str


class PromptLibrary:
    def __init__(self, prompts: dict[str, PromptTemplate]) -> None:
        self._prompts = prompts

    def get(self, name: str) -> PromptTemplate:
        try:
            return self._prompts[name]
        except KeyError as exc:
            raise KeyError(f"unknown prompt: {name}") from exc


_SUMMARY_V1 = PromptTemplate(
    name="ticket-summary",
    version="1.0.0",
    system=(
        "Summarize the support ticket. Return only a JSON object with exactly these "
        "fields: severity (low, medium, high, or critical), category (short string), "
        "entities (array of strings), and summary (concise string). "
        "Do not invent facts."
    ),
    retry=(
        "Correct the previous response to match the required JSON schema exactly. "
        "Return JSON only."
    ),
)

_DEFAULT_LIBRARY = PromptLibrary({"ticket-summary": _SUMMARY_V1})


def get_prompt_library() -> PromptLibrary:
    return _DEFAULT_LIBRARY
