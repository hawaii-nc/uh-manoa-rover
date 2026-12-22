"""The i3s scene-layer reader, tested offline against blobs built here.

The real layer is Honolulu's `Honolulu_Building_Multipatch_Updates`. These blobs
are laid out to its published schema, so a change in the decoder that would
misread the city's bytes fails here.
"""

from __future__ import annotations

import math
import struct

import pytest

from campus_rover.scenelayer import (
    CityBuilding,
    buildings_from_node,
    decode_attribute,
    decode_geometry,
    lonlat_to_mercator,
    mercator_to_lonlat,
    obb_contains,
    roof_summary,
)

SCHEMA = {
    "geometryType": "triangles",
    # The server spells it "type" here and "valueType" in attribute headers.
    "header": [{"property": "vertexCount", "type": "UInt32"},
               {"property": "featureCount", "type": "UInt32"}],
    "topology": "PerAttributeArray",
    "ordering": ["position", "normal", "uv0", "color"],
    "vertexAttributes": {
        "position": {"valueType": "Float32", "valuesPerElement": 3},
        "normal": {"valueType": "Float32", "valuesPerElement": 3},
        "uv0": {"valueType": "Float32", "valuesPerElement": 2},
        "color": {"valueType": "UInt8", "valuesPerElement": 4},
    },
    "featureAttributeOrder": ["id", "faceRange"],
    "featureAttributes": {"id": {"valueType": "UInt64", "valuesPerElement": 1},
                          "faceRange": {"valueType": "UInt32", "valuesPerElement": 2}},
}


def build_geometry(positions, feature_ids, face_ranges) -> bytes:
    """Pack vertices the way the city's server does."""
    n = len(positions)
    out = struct.pack("<II", n, len(feature_ids))
    for p in positions:
        out += struct.pack("<3f", *p)
    for _ in positions:
        out += struct.pack("<3f", 0.0, 0.0, 1.0)      # normals, skipped by the decoder
    for _ in positions:
        out += struct.pack("<2f", 0.0, 0.0)           # uv0, skipped
    for _ in positions:
        out += struct.pack("<4B", 255, 255, 255, 255)  # colour, skipped
    for fid in feature_ids:
        out += struct.pack("<Q", fid)
    for lo, hi in face_ranges:
        out += struct.pack("<2I", lo, hi)
    return out


def test_a_node_mesh_decodes_to_the_vertices_the_city_packed():
    positions = [(float(i), float(i) * 2, float(i) * 3) for i in range(9)]
    blob = build_geometry(positions, [11, 22], [(0, 0), (1, 2)])
    mesh = decode_geometry(blob, SCHEMA)
    assert mesh.vertices == positions
    assert mesh.normals == [(0.0, 0.0, 1.0)] * 9
    assert mesh.feature_ids == [11, 22]
    assert mesh.face_ranges == [(0, 0), (1, 2)]
    assert mesh.triangles == 3


def test_an_unknown_topology_is_refused_rather_than_misread():
    with pytest.raises(ValueError, match="topology"):
        decode_geometry(b"", {**SCHEMA, "topology": "Indexed"})


def test_a_string_attribute_decodes_to_the_citys_roof_types():
    words = ["Pitched", "Flat", "", "Complex"]
    raw = [w.encode() + b"\x00" for w in words]
    spec = {"header": [{"property": "count", "valueType": "UInt32"},
                       {"property": "attributeValuesByteCount", "valueType": "UInt32"}],
            "attributeByteCounts": {"valueType": "UInt32"},
            "attributeValues": {"valueType": "String"}}
    blob = struct.pack("<II", len(words), sum(len(r) for r in raw))
    blob += struct.pack(f"<{len(raw)}I", *[len(r) for r in raw])
    blob += b"".join(raw)
    assert decode_attribute(blob, spec) == words


def test_a_numeric_attribute_decodes_to_the_citys_elevations():
    values = [4.9, 21.35, 148.7]
    spec = {"header": [{"property": "count", "valueType": "UInt32"}],
            "attributeValues": {"valueType": "Float64"}}
    blob = struct.pack("<I", len(values)) + b"\x00" * 4   # aligned to the value size
    blob += struct.pack(f"<{len(values)}d", *values)
    assert decode_attribute(blob, spec) == pytest.approx(values)


def test_an_attribute_with_no_values_is_empty_not_an_error():
    assert decode_attribute(b"\x00" * 8, {"header": [], "ordering": []}) == []


def _obb(cx, cy, hx, hy, turn_deg=0.0):
    half = math.radians(turn_deg) / 2.0
    return {"center": [cx, cy, 0.0], "halfSize": [hx, hy, 10.0],
            "quaternion": [0.0, 0.0, math.sin(half), math.cos(half)]}


def test_a_point_inside_an_axis_aligned_node_box_is_found():
    box = _obb(100.0, 200.0, 10.0, 5.0)
    assert obb_contains(box, 105.0, 202.0)
    assert not obb_contains(box, 130.0, 202.0)


def test_a_rotated_node_box_is_tested_in_its_own_frame():
    # A long thin box turned 90 degrees: the long axis now runs north, not east.
    box = _obb(0.0, 0.0, 50.0, 2.0, turn_deg=90.0)
    assert obb_contains(box, 0.0, 40.0), "along the box's own long axis"
    assert not obb_contains(box, 40.0, 0.0), "across it"


def test_the_margin_reaches_a_point_just_outside_the_box():
    box = _obb(0.0, 0.0, 10.0, 10.0)
    assert not obb_contains(box, 15.0, 0.0)
    assert obb_contains(box, 15.0, 0.0, pad_m=6.0)


def test_mercator_round_trips_through_the_campus():
    lon, lat = -157.8171, 21.2969
    x, y = lonlat_to_mercator(lon, lat)
    back = mercator_to_lonlat(x, y)
    assert back[0] == pytest.approx(lon, abs=1e-9)
    assert back[1] == pytest.approx(lat, abs=1e-9)


def test_a_node_splits_into_one_building_per_feature_with_its_own_attributes():
    # feature 0 is one triangle, feature 1 is two: the city's faceRange says so.
    positions = [(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 2.0, 0.0),
                 (10.0, 10.0, 0.0), (12.0, 10.0, 0.0), (10.0, 12.0, 0.0),
                 (12.0, 12.0, 0.0), (14.0, 12.0, 0.0), (12.0, 14.0, 0.0)]
    mesh = decode_geometry(build_geometry(positions, [7, 8], [(0, 0), (1, 2)]), SCHEMA)
    attrs = {"ROOFTYPE": ["Pitched", "Flat"], "Source": ["NGA2011", "CyberCity"],
             "Z_Min": [10.0, 20.0], "Z_Max": [16.2, 28.5]}
    found = buildings_from_node(mesh, (1000.0, 2000.0, 5.0), attrs)

    assert [b.feature_id for b in found] == [7, 8]
    first, second = found
    assert first.triangles == 1 and second.triangles == 2
    # the centroid carries the node's own offset
    assert first.x == pytest.approx(1000.0 + 2.0 / 3.0)
    assert first.y == pytest.approx(2000.0 + 2.0 / 3.0)
    assert first.roof_type == "Pitched"
    assert first.height_m == 6.2 and second.height_m == 8.5
    assert first.roof[0][0][2] == pytest.approx(5.0), "z is offset by the node centre too"


def test_a_building_from_a_commercial_vendor_is_marked_not_used():
    assert CityBuilding(0, 0.0, 0.0, source="CyberCity").restricted
    assert not CityBuilding(0, 0.0, 0.0, source="NGA2011").restricted
    assert not CityBuilding(0, 0.0, 0.0, source="").restricted


def test_a_building_the_city_left_blank_reports_no_height():
    assert CityBuilding(0, 0.0, 0.0, base_z=3.0).height_m is None
    assert CityBuilding(0, 0.0, 0.0).roof_type == ""


def test_the_roof_can_be_left_out_when_only_the_attributes_are_wanted():
    positions = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]
    mesh = decode_geometry(build_geometry(positions, [1], [(0, 0)]), SCHEMA)
    light = buildings_from_node(mesh, (0.0, 0.0, 0.0), {}, keep_roof=False)
    assert light[0].roof == [] and light[0].triangles == 1


def test_the_summary_counts_roof_types_sources_and_what_we_may_not_build():
    found = [CityBuilding(1, 0.0, 0.0, "Pitched", 0.0, 6.0, "NGA2011", 12),
             CityBuilding(2, 0.0, 0.0, "Flat", 0.0, 9.0, "NGA2011", 8),
             CityBuilding(3, 0.0, 0.0, "", 0.0, 3.0, "CyberCity", 4)]
    out = roof_summary(found)
    assert out["buildings"] == 3
    assert out["roof_type"] == {"Pitched": 1, "Flat": 1, "unstated": 1}
    assert out["source"] == {"NGA2011": 2, "CyberCity": 1}
    assert out["restricted"] == 1
    assert out["triangles"] == 24
    assert out["height_m"] == {"min": 3.0, "median": 6.0, "max": 9.0}


def test_a_header_field_naming_no_type_is_refused():
    broken = {**SCHEMA, "header": [{"property": "vertexCount", "units": "count"}]}
    with pytest.raises(ValueError, match="header field"):
        decode_geometry(b"\x00" * 64, broken)


# ---- joining the city's parts onto our buildings -----------------------------------


def _square(x0, y0, size):
    from shapely.geometry import Polygon
    return Polygon([(x0, y0), (x0 + size, y0), (x0 + size, y0 + size), (x0, y0 + size)])


def test_a_buildings_roof_type_is_the_one_covering_the_most_roof_not_the_most_parts():
    from campus_rover.scenelayer import roof_evidence
    # One big flat roof and three small pitched sheds, all inside one footprint.
    parts = [CityBuilding(1, 5.0, 5.0, "Flat", 10.0, 24.0, "NGA2011", triangles=900)]
    parts += [CityBuilding(i, 6.0 + i, 6.0, "Pitched", 10.0, 14.0, "NGA2011", triangles=20)
              for i in range(2, 5)]
    out = roof_evidence(parts, [("holmes", _square(0, 0, 20))])
    assert out["holmes"]["roof_type"] == "Flat"
    assert out["holmes"]["parts"] == 4
    assert out["holmes"]["height_m"] == 14.0, "tallest top above the lowest base"


def test_a_restricted_part_is_counted_but_not_used():
    from campus_rover.scenelayer import roof_evidence
    parts = [CityBuilding(1, 5.0, 5.0, "Flat", 10.0, 20.0, "CyberCity", triangles=500),
             CityBuilding(2, 6.0, 6.0, "Pitched", 10.0, 18.0, "NGA2011", triangles=30)]
    out = roof_evidence(parts, [("hall", _square(0, 0, 20))])
    assert out["hall"]["restricted_parts"] == 1
    assert out["hall"]["parts"] == 1
    assert out["hall"]["roof_type"] == "Pitched", "the restricted part does not vote"
    assert out["hall"]["sources"] == ["NGA2011"]
    assert out["hall"]["height_m"] == 8.0, "and does not set the height either"


def test_the_owner_can_choose_to_use_a_restricted_part():
    from campus_rover.scenelayer import roof_evidence
    parts = [CityBuilding(1, 5.0, 5.0, "Flat", 10.0, 20.0, "CyberCity", triangles=500)]
    out = roof_evidence(parts, [("hall", _square(0, 0, 20))], use_restricted=True)
    assert out["hall"]["parts"] == 1 and out["hall"]["roof_type"] == "Flat"


def test_a_building_whose_only_city_part_is_restricted_still_says_so():
    from campus_rover.scenelayer import roof_evidence
    parts = [CityBuilding(1, 5.0, 5.0, "Flat", 10.0, 20.0, "CyberCity", triangles=500)]
    out = roof_evidence(parts, [("hall", _square(0, 0, 20))])
    assert out["hall"] == {"parts": 0, "restricted_parts": 1, "roof_types": {},
                           "sources": [], "source": out["hall"]["source"]}
    assert "roof_type" not in out["hall"], "nothing is claimed about the roof"


def test_a_city_part_outside_every_footprint_is_dropped():
    from campus_rover.scenelayer import roof_evidence
    far = [CityBuilding(1, 500.0, 500.0, "Flat", 0.0, 9.0, "NGA2011", triangles=100)]
    assert roof_evidence(far, [("hall", _square(0, 0, 20))]) == {}


def test_the_caller_can_reproject_the_citys_coordinates_on_the_way_in():
    from campus_rover.scenelayer import roof_evidence
    parts = [CityBuilding(1, -17568119.0, 2427316.0, "Flat", 0.0, 9.0, "NGA2011", 100)]
    out = roof_evidence(parts, [("hall", _square(0, 0, 20))],
                        transform=lambda x, y: (x + 17568119.0 + 10.0, y - 2427316.0 + 10.0))
    assert out["hall"]["roof_type"] == "Flat"


def test_nothing_to_join_is_an_empty_answer_not_a_crash():
    from campus_rover.scenelayer import roof_evidence
    assert roof_evidence([], [("hall", _square(0, 0, 20))]) == {}
    assert roof_evidence([CityBuilding(1, 0.0, 0.0)], []) == {}


# --- is the city's roof type even about this building? ---------------------------

def test_the_year_named_in_a_source_string_is_read():
    from campus_rover.scenelayer import survey_year
    assert survey_year(["NGA2011"]) == 2011
    assert survey_year(["NGA2010", "NGA2011"]) == 2011      # the latest survey wins
    assert survey_year(["CyberCity"]) is None               # an undated source
    assert survey_year(["Honolulu Buildings 2 AGOL ArcGIS Urban"]) is None
    assert survey_year([]) is None and survey_year(None) is None


def test_a_survey_flown_before_the_building_was_built_says_nothing_about_it():
    """The RISE Center opened in 2023; the layer's parts there are NGA's 2011 flight."""
    from campus_rover.scenelayer import usable_roof_type
    said = {"roof_type": "Pitched", "sources": ["NGA2011"], "height_m": 12.55}
    roof, why = usable_roof_type(said, 19.6, 2023)
    assert roof == ""
    assert why == "surveyed 2011, built 2023"
    # the same record about a building that predates the flight is evidence
    assert usable_roof_type(said, 15.4, 1938) == ("Pitched", "")


def test_an_undated_source_is_not_treated_as_stale():
    """No year in the source is no grounds to throw the record away."""
    from campus_rover.scenelayer import usable_roof_type
    said = {"roof_type": "Flat", "sources": ["CyberCity"], "height_m": 30.0}
    assert usable_roof_type(said, 31.0, 2024) == ("Flat", "")


def test_a_city_model_covering_a_fraction_of_the_mass_does_not_vote():
    from campus_rover.scenelayer import MIN_HEIGHT_SHARE, usable_roof_type
    assert MIN_HEIGHT_SHARE == 0.6                  # a named assumption, not a dial
    said = {"roof_type": "Flat", "sources": ["NGA2011"], "height_m": 7.07}
    roof, why = usable_roof_type(said, 22.6)        # UH records no year for this one
    assert roof == ""
    assert "31%" in why and "23 m" in why
    # a gable read to its ridge still clears the bar
    assert usable_roof_type({"roof_type": "Pitched", "sources": ["NGA2011"],
                             "height_m": 4.74}, 7.5) == ("Pitched", "")


def test_a_record_with_no_roof_type_is_a_miss_not_a_rejection():
    """`unstated` must not be reported as the city describing another building."""
    from campus_rover.scenelayer import usable_roof_type
    assert usable_roof_type({"sources": ["NGA2011"], "height_m": 4.0}, 4.0) == ("", "")
    assert usable_roof_type({}, 10.0) == ("", "")
    assert usable_roof_type(None, 10.0) == ("", "")


def test_a_height_that_was_never_measured_cannot_reject_anything():
    from campus_rover.scenelayer import usable_roof_type
    said = {"roof_type": "Flat", "sources": ["NGA2011"]}
    assert usable_roof_type(said, 20.0) == ("Flat", "")         # city states no height
    assert usable_roof_type({**said, "height_m": 3.0}, 0.0) == ("Flat", "")  # no lidar


def test_an_unparseable_year_is_ignored_rather_than_raising():
    from campus_rover.scenelayer import usable_roof_type
    said = {"roof_type": "Flat", "sources": ["NGA2011"], "height_m": 10.0}
    for year in ("", None, "n/a", "unknown", 0):
        assert usable_roof_type(said, 10.0, year) == ("Flat", "")


def test_a_box_between_the_corners_of_a_large_site_is_found():
    """A 2 km campus was asked about at five points, and most of it was never read."""
    from campus_rover.scenelayer import obb_contains, probes

    spots = probes(0.0, 0.0, 2000.0, 1800.0, 60.0)
    small = {"center": [555.0, 1310.0, 0.0], "halfSize": [20.0, 20.0, 10.0],
             "quaternion": [0.0, 0.0, 0.0, 1.0]}
    assert any(obb_contains(small, x, y, 60.0) for x, y in spots)
    assert (0.0, 0.0) in spots and (2000.0, 1800.0) in spots
