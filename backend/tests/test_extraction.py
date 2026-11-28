from types import SimpleNamespace

import pytest

from app.evaluation import Summary, grade, load_cases, normalise
from app.extraction import (
    ClaudeExtractor,
    ExtractedItem,
    Extraction,
    FallbackExtractor,
    RuleExtractor,
)


def item(name, qty, unit, brand=None):
    return ExtractedItem(name=name, qty=qty, unit=unit, brand=brand, size=None)


# --- rule-based extractor -------------------------------------------------

@pytest.mark.parametrize(
    "text, expected",
    [
        ("2 kg atta, maggi 4 packet", [("atta", 2, "kg"), ("maggi", 4, "pcs")]),
        ("ek dozen ande", [("ande", 1, "dozen")]),
        ("thoda dhaniya", [("dhaniya", None, None)]),
        ("rajma 1/2 kg", [("rajma", 0.5, "kg")]),
        ("3 parle g", [("parle g", 3, None)]),
        ("250gm haldi plus 250gm jeera", [("haldi", 250, "g"), ("jeera", 250, "g")]),
    ],
)
def test_rules_parse(text, expected):
    got = RuleExtractor().extract(text).extraction
    assert [(i.name, i.qty, i.unit) for i in got.items] == expected


@pytest.mark.parametrize("text", ["hello bhaiya", "shop open hai?", "thanks", "OK"])
def test_rules_not_an_order(text):
    assert RuleExtractor().extract(text).extraction.not_an_order


def test_rules_keeps_delivery_note():
    ext = RuleExtractor().extract("5kg rice, deliver after 6pm").extraction
    assert ext.notes == "deliver after 6pm"
    assert [(i.name, i.qty) for i in ext.items] == [("rice", 5)]


def test_rules_baseline_does_not_regress():
    """The fallback must stay useful. Raise this floor as the rules improve."""
    summ = Summary([grade(c, RuleExtractor().extract(c["text"]).extraction) for c in load_cases()])
    assert summ.item_accuracy >= 0.85


# --- grading ---------------------------------------------------------------

def test_normalise_units():
    assert normalise(1, "kg") == ("g", 1000)
    assert normalise(1, "dozen") == ("pcs", 12)
    assert normalise(2, None) == ("pcs", 2)


def test_grade_accepts_equivalent_units_and_spellings():
    case = {"not_an_order": False, "items": [
        {"name": ["atta", "aata"], "qty": 2, "unit": "kg"},
        {"name": ["egg"], "qty": 1, "unit": "dozen"},
    ]}
    ext = Extraction(items=[item("aata", 2000, "g"), item("eggs", 12, "pcs")], not_an_order=False, notes=None)
    r = grade(case, ext)
    assert r.perfect, r.problems


def test_grade_flags_wrong_qty_and_invented_items():
    case = {"not_an_order": False, "items": [{"name": ["atta"], "qty": 2, "unit": "kg"}]}
    ext = Extraction(items=[item("atta", 1, "kg"), item("rice", 1, "kg")], not_an_order=False, notes=None)
    r = grade(case, ext)
    assert r.correct == 0 and r.extra == 1


def test_test_set_is_well_formed():
    cases = load_cases()
    assert len(cases) >= 50
    assert len({c["id"] for c in cases}) == len(cases)
    for c in cases:
        assert c["not_an_order"] == (not c["items"])


# --- Claude extractor (no network: fake client) ----------------------------

class FakeMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def fake_client(messages):
    return SimpleNamespace(beta=SimpleNamespace(messages=messages))


def test_claude_extractor_returns_parsed_output():
    parsed = Extraction(items=[item("atta", 2, "kg")], not_an_order=False, notes=None)
    msgs = FakeMessages(SimpleNamespace(
        parsed_output=parsed, stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=500, output_tokens=40),
    ))
    res = ClaudeExtractor("claude-opus-5-5", client=fake_client(msgs)).extract("2 kg atta")
    assert res.extraction == parsed and res.source == "claude"
    assert res.input_tokens == 500
    call = msgs.calls[0]
    assert call["output_format"] is Extraction
    assert call["messages"] == [{"role": "user", "content": "2 kg atta"}]


def test_fallback_uses_rules_when_llm_fails():
    primary = ClaudeExtractor("claude-opus-5-5", client=fake_client(FakeMessages(error=TimeoutError("slow"))))
    res = FallbackExtractor(primary).extract("2 kg atta")
    assert res.source == "rules-fallback"
    assert [(i.name, i.qty, i.unit) for i in res.extraction.items] == [("atta", 2, "kg")]
    assert "TimeoutError" in res.errors[0]


def test_fallback_on_refusal():
    msgs = FakeMessages(SimpleNamespace(parsed_output=None, stop_reason="refusal",
                                        usage=SimpleNamespace(input_tokens=0, output_tokens=0)))
    res = FallbackExtractor(ClaudeExtractor("m", client=fake_client(msgs))).extract("1 kg sugar")
    assert res.source == "rules-fallback"
