from __future__ import annotations

from lxml import etree

from endnote_style_factory.blueprint import build_endnote_blueprint
from endnote_style_factory.csl import CSL_NS, generate_csl


def test_audit_csl_is_well_formed(spec):
    root = etree.fromstring(generate_csl(spec))
    assert root.tag == f"{{{CSL_NS}}}style"
    assert root.find(f"{{{CSL_NS}}}citation") is not None
    assert root.find(f"{{{CSL_NS}}}bibliography") is not None


def test_blueprint_maps_endnote_panels(spec):
    blueprint = build_endnote_blueprint(spec)
    panels = blueprint["endnote_panels"]
    assert "Citations > Templates" in panels
    assert "Bibliography > Templates" in panels
    assert set(panels["Bibliography > Templates"]) == {str(item.reference_type) for item in spec.templates}
