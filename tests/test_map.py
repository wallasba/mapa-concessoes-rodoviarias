from app import build_map_html, map_geojson, valid_map_rows
from test_data_loader import sample_data


def test_map_html_contains_leaflet_and_overlap_selector():
    data = sample_data()
    data["geometry_mapa"] = data.geometry
    html = build_map_html(valid_map_rows(data), "Sem mapa-base (mais leve)")
    assert "leaflet" in html.casefold()
    assert "indexedLayers" in html
    assert "map.on(\"click\", showFeatures)" in html


def test_map_geojson_uses_only_expected_properties():
    data = sample_data()
    data["geometry_mapa"] = data.geometry
    payload = map_geojson(data)
    assert len(payload["features"]) == 3
    assert "pesquisa" not in payload["features"][0]["properties"]
