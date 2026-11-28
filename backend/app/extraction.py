"""Step 1 of order parsing: pull items out of a free-text order.

The LLM only *extracts*. It never matches products, decides prices or touches
stock — that's plain Python in later steps, where it can be tested.

Two extractors share one interface:
- ClaudeExtractor: Claude with structured JSON output (the real one)
- RuleExtractor:   regex fallback, used when no API key is set or the LLM call
                   fails, and as a baseline for the accuracy script
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

UnitName = Literal["kg", "g", "L", "ml", "pcs", "dozen"]


class ExtractedItem(BaseModel):
    name: str = Field(
        description="Generic item name, lowercase, Latin script (transliterate Devanagari), "
        "no quantity or brand. e.g. 'atta', 'butter', 'eggs'."
    )
    qty: float | None = Field(
        description="Numeric quantity. null if the customer was vague ('thoda', 'some')."
    )
    unit: UnitName | None = Field(
        description="kg, g, L, ml, pcs or dozen. Packets/pieces/bottles -> pcs. "
        "null if no unit was given."
    )
    brand: str | None = Field(description="Brand if named (amul, tata, maggi...), lowercase, else null.")
    size: str | None = Field(
        description="Pack size if stated separately from qty, e.g. '100g' in '1 amul butter 100g'. Else null."
    )


class Extraction(BaseModel):
    items: list[ExtractedItem]
    not_an_order: bool = Field(description="True for greetings, questions or anything that isn't an order.")
    notes: str | None = Field(description="Delivery notes or other instructions, else null.")


@dataclass
class ExtractionResult:
    extraction: Extraction
    source: str  # "claude" | "rules" | "rules-fallback"
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    errors: list[str] = field(default_factory=list)


class Extractor(Protocol):
    def extract(self, text: str) -> ExtractionResult: ...


SYSTEM_PROMPT = """\
You extract grocery items from orders sent to a small Indian kirana shop on WhatsApp.
Messages may be in English, Hindi (Devanagari), Hinglish, or a mix, and often have typos.

For each item, return the generic item name, quantity, unit, brand and pack size.
- Read Hindi number words as numbers: ek=1, do/दो=2, teen/तीन=3, char/चार=4, paanch/पांच=5,
  aadha/आधा=0.5, dhai=2.5, "sawa"=1.25, "dedh"=1.5.
- kilo/kgs -> kg; gram/gm -> g; litre/ltr -> L; packet/pkt/piece/pc/bottle/box/bar -> pcs.
- Keep "dozen" as the unit dozen; don't convert it.
- If the quantity is vague ("thoda", "kuch", "some", "a little"), set qty to null. Do not guess.
- If no quantity is written at all for an item (e.g. "bread"), use qty 1 and unit null.
- "1 amul butter 100g" means qty 1, unit pcs, brand amul, size 100g.
- Return item names in lowercase Latin script, without the brand: "amul butter" -> name "butter", brand "amul".
  For product names that are themselves brands (maggi, parle g, surf excel, vim, colgate), use that as the name
  and also as the brand.
- Do not invent items, and do not output prices.
- Greetings, questions ("shop open hai?") and thanks are not orders: not_an_order=true, items=[].
- Put delivery timing or instructions in notes.
"""


class ClaudeExtractor:
    def __init__(self, model: str, client=None, effort: str = "low"):
        import anthropic

        self.client = client or anthropic.Anthropic(max_retries=2, timeout=20.0)
        self.model = model
        self.effort = effort

    def extract(self, text: str) -> ExtractionResult:
        t0 = time.perf_counter()
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=4000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": text}],
            output_format=Extraction,
            output_config={"effort": self.effort},
            # On a safety decline, the API retries on a fallback model in the same call
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        latency = int((time.perf_counter() - t0) * 1000)
        if response.stop_reason == "refusal" or response.parsed_output is None:
            raise RuntimeError(f"No parsed output (stop_reason={response.stop_reason})")
        return ExtractionResult(
            extraction=response.parsed_output,
            source="claude",
            latency_ms=latency,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )


# ---------------------------------------------------------------------------
# Rule-based fallback. Deliberately simple: it only has to be better than nothing.
# ---------------------------------------------------------------------------

_NUM_WORDS = {
    "ek": 1, "एक": 1, "do": 2, "दो": 2, "teen": 3, "तीन": 3, "char": 4, "chaar": 4, "चार": 4,
    "paanch": 5, "panch": 5, "पांच": 5, "पाँच": 5, "che": 6, "chhe": 6, "छह": 6,
    "aadha": 0.5, "adha": 0.5, "आधा": 0.5, "dedh": 1.5, "डेढ़": 1.5, "dhai": 2.5, "ढाई": 2.5,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "half": 0.5,
}
_UNITS = {
    "kg": "kg", "kgs": "kg", "kilo": "kg", "kilos": "kg", "किलो": "kg",
    "g": "g", "gm": "g", "gms": "g", "gram": "g", "grams": "g", "ग्राम": "g",
    "l": "L", "ltr": "L", "litre": "L", "liter": "L", "लीटर": "L",
    "ml": "ml",
    "pcs": "pcs", "pc": "pcs", "piece": "pcs", "pieces": "pcs", "packet": "pcs", "packets": "pcs",
    "pkt": "pcs", "pkts": "pcs", "bottle": "pcs", "bottles": "pcs", "box": "pcs", "bar": "pcs",
    "dozen": "dozen", "darjan": "dozen", "दर्जन": "dozen",
}
_BRANDS = {"amul", "tata", "fortune", "aashirvaad", "britannia", "mdh", "nescafe", "kissan"}
_VAGUE = {"thoda", "thodi", "kuch", "some", "little", "थोड़ा", "थोड़ी"}
_FILLER = {"aur", "and", "bhi", "please", "pls", "plz", "bhaiya", "bhai", "dena", "de", "do", "chahiye",
           "send", "bhej", "bhejo", "dijiye", "और", "भी", "चाहिए", "ka", "ki", "ke", "of", "wala", "wali"}
_GREETINGS = re.compile(r"^\s*(hi+|hello|hey|namaste|namaskar|ok+|thanks?|thank you|shukriya|dhanyavaad)\b",
                        re.I)
_NOTES = re.compile(r"\b(deliver\w*|after|before)\b.*$", re.I)
_NUM = r"(\d+(?:\.\d+)?)"
_QTY_UNIT = re.compile(rf"^{_NUM}\s*([a-zA-Zऀ-ॿ]+)?$")


def _tokens(chunk: str) -> list[str]:
    chunk = re.sub(r"(\d+)/(\d+)", lambda m: str(int(m[1]) / int(m[2])), chunk)
    chunk = re.sub(rf"{_NUM}\s*(kg|kgs|g|gm|gms|ml|l|ltr)\b", r"\1 \2", chunk, flags=re.I)
    return [t for t in re.split(r"\s+", chunk.strip()) if t]


def _parse_chunk(chunk: str) -> ExtractedItem | None:
    toks = _tokens(chunk)
    qty: float | None = None
    unit: str | None = None
    brand: str | None = None
    size: str | None = None
    vague = False
    words: list[str] = []
    i = 0
    while i < len(toks):
        t = toks[i]
        low = t.lower()
        if re.fullmatch(_NUM, t):
            nxt = toks[i + 1].lower() if i + 1 < len(toks) else ""
            n = float(t)
            if nxt in _UNITS:
                if qty is not None and _UNITS[nxt] in ("g", "ml", "kg", "L") and unit in (None, "pcs"):
                    size = f"{t}{_UNITS[nxt]}"  # "1 butter 100 g"
                else:
                    qty, unit = n, _UNITS[nxt]
                i += 2
                continue
            if qty is None:
                qty = n
            i += 1
            continue
        if low in _NUM_WORDS and qty is None and not (low == "do" and words):
            qty = float(_NUM_WORDS[low])
        elif low in _UNITS and unit is None and len(low) > 1:  # lone "g" in "parle g" isn't grams
            unit = _UNITS[low]
        elif low in _VAGUE:
            vague = True
        elif low in _BRANDS:
            brand = low
        elif low not in _FILLER:
            words.append(low)
        i += 1
    if not words and brand:
        words = [brand]
    if not words:
        return None
    if vague:
        qty = None
    elif qty is None:
        qty = 1
    return ExtractedItem(name=" ".join(words), qty=qty, unit=unit, brand=brand, size=size)


class RuleExtractor:
    source = "rules"

    def extract(self, text: str) -> ExtractionResult:
        notes = None
        m = _NOTES.search(text)
        if m:
            notes = m.group(0).strip()
            text = text[: m.start()]
        if _GREETINGS.match(text) or text.strip().endswith("?"):
            return ExtractionResult(Extraction(items=[], not_an_order=True, notes=notes), self.source)
        chunks = re.split(r"[,\n;]+|\s+(?:aur|and|plus|और|\+)\s+", text, flags=re.I)
        items = [it for c in chunks if c.strip() and (it := _parse_chunk(c))]
        return ExtractionResult(
            Extraction(items=items, not_an_order=not items, notes=notes), self.source
        )


class FallbackExtractor:
    """Try the LLM; if it fails for any reason, use rules so the customer still gets a reply."""

    def __init__(self, primary: Extractor, fallback: Extractor | None = None):
        self.primary = primary
        self.fallback = fallback or RuleExtractor()

    def extract(self, text: str) -> ExtractionResult:
        try:
            return self.primary.extract(text)
        except Exception as e:  # network, auth, refusal, schema — all handled the same way
            log.exception("LLM extraction failed, using rules")
            res = self.fallback.extract(text)
            res.source = "rules-fallback"
            res.errors.append(f"{type(e).__name__}: {e}")
            return res


def get_extractor() -> Extractor:
    from app.config import get_settings

    s = get_settings()
    if s.anthropic_api_key:
        import anthropic

        client = anthropic.Anthropic(api_key=s.anthropic_api_key, max_retries=2, timeout=20.0)
        return FallbackExtractor(ClaudeExtractor(s.llm_model, client=client, effort=s.llm_effort))
    log.warning("ANTHROPIC_API_KEY not set; using rule-based extraction")
    return RuleExtractor()
