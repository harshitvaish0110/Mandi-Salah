"""What we extract from a farmer's question. Shared by the LLM parser and the rule-based fallback."""
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from .. import crops

Language = Literal["hi", "awadhi", "bhojpuri", "en"]
Vehicle = Literal["tractor_trolley", "pickup", "truck"]
Intent = Literal["advice", "price", "msp", "other"]


class Load(BaseModel):
    """Another crop in the same question ("40 qtl aloo aur 20 qtl tamatar"): it gets its own answer."""
    crop: str
    variety: str | None = None
    quantity: float | None = None
    unit: str | None = None


class Slots(BaseModel):
    language: Language = "hi"
    intent: Intent = "advice"
    crop: str | None = None             # a key of data/crops.yaml
    variety: str | None = None          # a variety key of that crop; the words as said while the crop is unknown
    quantity: float | None = None
    unit: str | None = None             # canonical: qtl | kg | tonne | bag
    village: str | None = None
    district: str | None = None
    vehicle: Vehicle | None = None
    storage_exposure: Literal["exposed", "covered"] | None = None
    sell_within_days: int | None = None
    # the farmer's own transport cost as a multiple of our estimate (the answer page works it out from the rupees they
    # pay to take this load to the nearest mandi): every trip is costed at that level. Only from the web page.
    transport_x: float | None = Field(None, ge=0.1, le=10)
    parser: Literal["llm", "rules"] = "rules"
    also: list[Load] = Field(default_factory=list)   # the other crops named, in the order said (3 at most)

    @model_validator(mode="after")
    def _catalogue(self):
        for k in ("village", "district", "unit"):     # an LLM sometimes writes the word "null" for nothing (8 Dec)
            if isinstance(v := getattr(self, k), str) and v.strip().lower() in ("", "null", "none", "unknown", "n/a"):
                setattr(self, k, None)
        if self.crop not in crops.keys():
            self.crop = None
        if self.crop and self.variety and self.variety not in crops.varieties(self.crop):
            self.variety = crops.find_variety(self.crop, self.variety.lower())
        self.also = [a for a in self.also if a.crop in crops.keys() and a.crop != self.crop][:3]
        return self

    def missing(self) -> list[str]:
        """Fields we must ask the farmer for before giving advice."""
        need = [] if self.crop else ["crop"]
        # price and advice answers are take-home for the farmer's own load; an MSP question that names a load gets
        # that full answer too (it weighs the purchase centre against the mandi), so it needs the place as well
        if self.intent != "msp" or self.quantity is not None:
            if self.quantity is None:
                need.append("quantity")
            if not (self.village or self.district):
                need.append("location")
        return need
