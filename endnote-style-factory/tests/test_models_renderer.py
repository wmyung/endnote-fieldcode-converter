from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from endnote_style_factory.models import JournalStyleSpec, NameStyle, TemplateSegment
from endnote_style_factory.renderer import format_names, render_reference, render_segments


def test_sample_spec_validates(spec):
    assert spec.schema_version == "1.0"
    assert len(spec.templates) == 5


def test_duplicate_reference_template_is_rejected(spec):
    value = spec.model_dump(mode="json")
    value["templates"].append(copy.deepcopy(value["templates"][0]))
    with pytest.raises(ValidationError, match="reference_type must be unique"):
        JournalStyleSpec.model_validate(value)


def test_missing_generic_is_recorded_as_unresolved(spec):
    value = spec.model_dump(mode="json")
    value["templates"] = [item for item in value["templates"] if item["reference_type"] != "generic"]
    parsed = JournalStyleSpec.model_validate(value)
    assert "Generic bibliography template is missing" in parsed.unresolved


def test_invalid_et_al_threshold_is_rejected():
    with pytest.raises(ValidationError, match="et_al_use_first"):
        NameStyle(et_al_enabled=True, et_al_min_authors=6, et_al_use_first=6)


def test_field_segment_requires_field():
    with pytest.raises(ValidationError):
        TemplateSegment(kind="field")


@pytest.mark.parametrize("index", [0, 1, 2, 3])
def test_all_supplied_examples_render_exactly(spec, index):
    templates = {str(item.reference_type): item for item in spec.templates}
    example = spec.examples[index]
    rendered = render_reference(templates[str(example.reference_type)], example.fields, spec.bibliography)
    assert rendered.plain == example.expected_text


def test_corporate_author_literal_is_not_reordered():
    style = NameStyle(order="family_given", initials="compact", name_part_separator=" ")
    assert format_names([{"literal": "World Health Organization"}], style) == "World Health Organization"


def test_et_al_rendering():
    style = NameStyle(
        order="family_given",
        initials="compact",
        name_part_separator=" ",
        et_al_enabled=True,
        et_al_min_authors=4,
        et_al_use_first=3,
    )
    value = "Kim, Min; Lee, Sara; Park, John; Choi, Hana"
    assert format_names(value, style) == "Kim M, Lee S, Park J, et al."


def test_empty_conditional_field_drops_affixes(spec):
    segment = TemplateSegment(kind="field", field="DOI", prefix="doi:", suffix=".")
    rendered = render_segments([segment], {}, author_style=spec.bibliography.author_style)
    assert rendered.plain == ""


def test_html_font_style(spec):
    segment = TemplateSegment(kind="field", field="Title", font_style="italic")
    rendered = render_segments([segment], {"Title": "Example"}, author_style=spec.bibliography.author_style)
    assert rendered.html == "<em>Example</em>"


def test_global_title_case_applies_when_segment_is_as_is(spec):
    template = next(item for item in spec.templates if str(item.reference_type) == "book")
    record = dict(spec.examples[1].fields)
    record["Title"] = "METHODS IN CLINICAL RESEARCH"
    rendered = render_reference(template, record, spec.bibliography)
    assert "METHODS IN CLINICAL RESEARCH" in rendered.plain  # conservative sentence case never destroys supplied case


def test_missing_generic_unresolved_message_is_not_duplicated(spec):
    from endnote_style_factory.models import JournalStyleSpec

    value = spec.model_dump(mode="json")
    value["templates"] = [item for item in value["templates"] if item["reference_type"] != "generic"]
    first = JournalStyleSpec.model_validate(value)
    second = JournalStyleSpec.model_validate(first.model_dump(mode="json"))
    assert second.unresolved.count("Generic bibliography template is missing") == 1
