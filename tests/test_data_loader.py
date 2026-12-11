from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from pyproj import Geod
from shapely.geometry import LineString

import data_loader
from data_loader import (
    apply_filters,
    data_quality_report,
    drop_missing_contract_ids,
    distinct_contracts,
    formatted_table,
    snv_extent_km,
    snv_extent_by_group,
    _build_search_haystack,
    _select_data_files,
)


def sample_data() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        {
            "vl_codigo": ["001", "002", "003"],
            "vl_br": ["010", "010", "020"],
            "vl_extensa": [10.0, 20.0, 5.0],
            "id_concessao": [1, 1, 2],
            "nm_fantasia": ["A", "A", "B"],
            "nm_empresa": ["Empresa A", "Empresa A", "Empresa B"],
            "vl_extensao_km": [100.0, 100.0, 50.0],
            "sg_uf_concessoes": ["DF", "DF", "GO"],
            "ds_fase": ["Concessão", "Concessão", "Processo"],
            "fase_rotulo": ["Concessão", "Concessão", "Processo de concessão"],
            "status": ["Concessão ativa", "Concessão ativa", "Em processo"],
            "situacao_leilao": ["Sem informação"] * 3,
            "dt_inicio": pd.to_datetime(["2020-01-01", "2020-01-01", "2025-01-01"]),
            "previsao_dt_fim": pd.to_datetime(["2030-01-01", "2030-01-01", "2035-01-01"]),
            "pesquisa": ["001 a", "002 a", "003 b"],
        },
        geometry=[
            LineString([(0, 0), (1, 1)]),
            LineString([(1, 1), (2, 2)]),
            LineString([(2, 2), (3, 3)]),
        ],
        crs="EPSG:4326",
    )


def test_snv_extent_uses_unique_geometry():
    data = sample_data()
    expected_km = sum(Geod(ellps="GRS80").geometry_length(geometry) for geometry in data.geometry) / 1000
    assert snv_extent_km(data) == expected_km
    assert distinct_contracts(data) == 2
    assert distinct_contracts(data, "Concessão ativa") == 1


def test_snv_extent_counts_coincident_geometry_once():
    line = LineString([(0, 0), (1, 0)])
    data = gpd.GeoDataFrame(
        {"vl_extensa": [111.0, 111.0]}, geometry=[line, line], crs="EPSG:4674"
    )
    expected_km = Geod(ellps="GRS80").geometry_length(line) / 1000
    assert snv_extent_km(data) == expected_km


def test_snv_extent_counts_partial_overlap_once_and_by_group():
    data = gpd.GeoDataFrame(
        {"vl_extensa": [222.0, 222.0], "grupo": ["A", "A"]},
        geometry=[LineString([(0, 0), (2, 0)]), LineString([(1, 0), (3, 0)])],
        crs="EPSG:4674",
    )
    expected_km = Geod(ellps="GRS80").geometry_length(
        LineString([(0, 0), (3, 0)])
    ) / 1000
    assert snv_extent_km(data) == expected_km
    assert snv_extent_by_group(data, "grupo")["A"] == expected_km


def test_uf_filter_returns_all_matching_features():
    filtered = apply_filters(sample_data(), ufs=["DF"])
    assert len(filtered) == 2
    assert set(filtered["sg_uf_concessoes"]) == {"DF"}


def test_drop_missing_contract_ids_removes_blank_and_zero_ids():
    data = sample_data().iloc[[0, 1, 2, 0]].reset_index(drop=True)
    data["id_concessao"] = pd.Series([1, None, "   ", 0], index=data.index, dtype=object)

    filtered = drop_missing_contract_ids(data)

    assert len(filtered) == 1
    assert filtered["id_concessao"].tolist() == [1]


def test_filtering_does_not_limit_records_by_snv_segment_length():
    data = sample_data()
    assert len(apply_filters(data)) == len(data)


def test_load_data_normalizes_new_end_dates_and_preserves_both_columns(monkeypatch):
    data = sample_data().drop(columns="previsao_dt_fim")
    data["dt_fim_original_previsto"] = pd.to_datetime(
        ["2030-01-01", "2030-01-01", "2035-01-01"]
    )
    data["dt_fim_aditivo_previsto"] = pd.to_datetime(
        ["2032-01-01", None, None]
    )
    monkeypatch.setattr(data_loader.gpd, "read_file", lambda _path: data.copy())

    loaded = data_loader._load_data.__wrapped__("base.gpkg", 1, 1)

    assert loaded["previsao_dt_fim"].tolist() == pd.to_datetime(
        ["2032-01-01", "2030-01-01", "2035-01-01"]
    ).tolist()
    assert "dt_fim_original_previsto" in loaded
    assert "dt_fim_aditivo_previsto" in loaded


def test_load_data_keeps_legacy_end_date_compatibility(monkeypatch):
    data = sample_data()
    monkeypatch.setattr(data_loader.gpd, "read_file", lambda _path: data.copy())

    loaded = data_loader._load_data.__wrapped__("base.gpkg", 1, 1)

    assert loaded["previsao_dt_fim"].tolist() == data["previsao_dt_fim"].tolist()


def test_search_haystack_includes_road_number():
    data = sample_data()
    data["pesquisa"] = _build_search_haystack(data)
    filtered = apply_filters(data, search_text="010")
    assert set(filtered["vl_codigo"]) == {"001", "002"}


def test_formatted_table_does_not_read_xlsx_or_expose_contract_extent(monkeypatch):
    data = sample_data()

    def fail_if_called():
        raise AssertionError("A tabela não deve depender do XLSX.")

    monkeypatch.setattr(data_loader, "load_dicionario", fail_if_called)
    table = formatted_table(data)
    assert "vl_extensao_km" not in table.columns
    assert "vl_codigo" in table.columns


def test_dictionary_retries_permission_error_and_returns_actionable_message(monkeypatch):
    attempts = 0

    def locked_workbook(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        raise PermissionError("locked")

    monkeypatch.setattr(data_loader, "_load_dicionario", locked_workbook)
    monkeypatch.setattr(data_loader.time, "sleep", lambda _: None)
    with pytest.raises(PermissionError, match="Feche a planilha no Excel"):
        data_loader.load_dicionario()
    assert attempts == 3


def test_quality_report_accepts_consistent_sample():
    report = data_quality_report(sample_data())
    critical = report.loc[report["Classificação"] == "Crítico", "Ocorrências"]
    assert int(critical.sum()) == 0


def test_resolve_data_files_selects_latest_complete_monthly_pair():
    older_gpkg = Path("base_concessoes_28-08-2026.gpkg")
    older_xlsx = Path("base_concessoes_28-08-2026_.xlsx")
    latest_gpkg = Path("base_concessoes_20-10-2026.gpkg")
    latest_xlsx = Path("base_concessoes_20-10-2026.xlsx")
    assert _select_data_files([older_gpkg, older_xlsx, latest_gpkg, latest_xlsx]) == (
        latest_gpkg,
        latest_xlsx,
    )


def test_resolve_data_files_ignores_incomplete_newer_month():
    complete_gpkg = Path("base_concessoes_28-08-2026.gpkg")
    complete_xlsx = Path("base_concessoes_28-08-2026.xlsx")
    incomplete_gpkg = Path("base_concessoes_20-10-2026.gpkg")
    assert _select_data_files([complete_gpkg, complete_xlsx, incomplete_gpkg]) == (
        complete_gpkg,
        complete_xlsx,
    )


def test_resolve_data_files_reports_when_no_complete_pair_exists():
    try:
        _select_data_files([Path("base_concessoes_20-10-2026.gpkg")], location="dados")
    except FileNotFoundError as error:
        assert "Nenhum par mensal" in str(error)
        assert "dados" in str(error)
    else:
        raise AssertionError("Era esperado erro quando não há um par GPKG/XLSX.")
