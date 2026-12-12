"""Tool input models. The presenter turns validation failure messages into human-readable sentences."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Tier = Literal["main", "support", "extra"]
TIERS = ("main", "support", "extra")
STATUS_VALUES = ("active", "exited", "dead")


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class NewEntity(_M):
    type: Literal["Character", "Item", "Location"]
    name: str = Field(min_length=1)
    note: str = ""
    owner: str | None = None


class EventIn(_M):
    key: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    type: str = ""
    participants: list[str] = []
    causes: list[str] = []


class ChangeIn(_M):
    kind: Literal["relation", "item_move", "move", "status", "role"]
    subject: str | None = None
    object: str | None = None
    item: str | None = None
    to: str | None = None
    from_: str | None = Field(None, alias="from")
    value: str | None = None
    trigger: str | None = None

    @model_validator(mode="after")
    def _required(self):
        need = {
            "relation": ("subject", "object", "value"),
            "item_move": ("item", "to"),
            "move": ("subject", "to"),
            "status": ("subject", "value"),
            "role": ("subject", "value"),
        }[self.kind]
        missing = [f for f in need if not getattr(self, f)]
        if missing:
            raise ValueError("missing:" + ",".join(missing))
        if self.kind == "status" and self.value not in STATUS_VALUES:
            raise ValueError("bad_status")
        if self.kind == "role" and self.value not in TIERS:
            raise ValueError("bad_role")
        return self


class FacetIn(_M):
    char: str = Field(min_length=1)
    text: str = Field(min_length=1)
    type: Literal["reveal", "change"]
    trigger: str | None = None

    @model_validator(mode="after")
    def _change_needs_trigger(self):
        if self.type == "change" and not self.trigger:
            raise ValueError("change_needs_trigger")
        return self


class PortraitIn(_M):
    char: str = Field(min_length=1)
    text: str = Field(min_length=1)


class Extraction(_M):
    summary: str = Field(min_length=1)
    author: Literal["ai", "human", "mixed"]
    picked_by: Literal["author", "ai"] = "author"
    characters_present: list[str] = []
    characters_mentioned: list[str] = []
    new_entities: list[NewEntity] = []
    events: list[EventIn] = []
    changes: list[ChangeIn] = []
    facets: list[FacetIn] = []
    portraits: list[PortraitIn] = []

    @model_validator(mode="after")
    def _keys(self):
        keys = [e.key for e in self.events]
        if len(keys) != len(set(keys)):
            raise ValueError("dup_event_key")
        return self
