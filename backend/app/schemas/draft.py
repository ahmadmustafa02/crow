"""What the drafting model returns."""

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import EventType


class Sentence(BaseModel):
    """One sentence of a reply, with the evidence for it if it states a fact."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1, max_length=1000)
    event_ids: tuple[str, ...] = Field(
        default=(), description="The timeline events that prove the sentence."
    )
    event_type: EventType | None = Field(
        default=None, description="What the sentence says happened, if it states a fact."
    )


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    sentences: tuple[Sentence, ...] = Field(min_length=1, max_length=30)

    @property
    def text(self) -> str:
        return " ".join(sentence.text for sentence in self.sentences)
