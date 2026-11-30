import json
from io import BytesIO
from zipfile import ZipFile

import pandas as pd

import data_loader
from app import (
    FASE_EXPLANATIONS,
    build_map_html,
    export_metadata,
    map_geojson,
    serialize_csv_package,
    valid_map_rows,
)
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
    assert "vl_extensao_km" not in payload["features"][0]["properties"]


def test_export_metadata_contains_only_geometry_extent():
    metadata = export_metadata(sample_data())
    assert "extensao_registros_snv_km" in metadata
    assert "extensao_contratual_km" not in metadata


def test_csv_export_is_independent_of_xlsx_and_hides_contract_extent(monkeypatch):
    def fail_if_called():
        raise AssertionError("A exportação não deve abrir o XLSX.")

    monkeypatch.setattr(data_loader, "load_dicionario", fail_if_called)
    with ZipFile(BytesIO(serialize_csv_package(sample_data()))) as archive:
        table = pd.read_csv(BytesIO(archive.read("concessoes_filtradas.csv")))
        metadata = json.loads(archive.read("metadados.json"))
    assert "vl_extensao_km" not in table.columns
    assert "extensao_contratual_km" not in metadata


def test_every_normalized_phase_has_a_plain_language_explanation():
    from data_loader import FASE_COLORS

    assert set(FASE_COLORS) == set(FASE_EXPLANATIONS)
    assert all(len(text) > 20 for text in FASE_EXPLANATIONS.values())


