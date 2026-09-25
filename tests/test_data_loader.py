import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString

from data_loader import (
    apply_filters,
    contractual_extent_km,
    data_quality_report,
    distinct_contracts,
    snv_extent_km,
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
            "dt_fim": pd.to_datetime(["2030-01-01", "2030-01-01", "2035-01-01"]),
            "pesquisa": ["001 a", "002 a", "003 b"],
        },
        geometry=[
            LineString([(0, 0), (1, 1)]),
            LineString([(1, 1), (2, 2)]),
            LineString([(2, 2), (3, 3)]),
        ],
        crs="EPSG:4326",
    )


def test_contractual_extent_is_not_repeated_per_feature():
    data = sample_data()
    assert snv_extent_km(data) == 35.0
    assert contractual_extent_km(data) == 150.0
    assert distinct_contracts(data) == 2
    assert distinct_contracts(data, "Concessão ativa") == 1


def test_uf_filter_returns_all_matching_features():
    filtered = apply_filters(sample_data(), ufs=["DF"])
    assert len(filtered) == 2
    assert set(filtered["sg_uf_concessoes"]) == {"DF"}


def test_extent_filter_uses_snv_segment_length():
    filtered = apply_filters(sample_data(), km_range=(0, 10))
    assert set(filtered["vl_codigo"]) == {"001", "003"}


def test_quality_report_accepts_consistent_sample():
    report = data_quality_report(sample_data())
    critical = report.loc[report["Classificação"] == "Crítico", "Ocorrências"]
    assert int(critical.sum()) == 0
