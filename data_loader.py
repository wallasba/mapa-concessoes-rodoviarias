import re
import time
from datetime import datetime
from pathlib import Path

import geopandas as gpd
import pandas as pd
import streamlit as st
from pyproj import Geod
from shapely import union_all

PROJ_DIR = Path(__file__).resolve().parent
DATA_DIR = PROJ_DIR / "dados"
MONTHLY_FILE_PATTERN = re.compile(
    r"^base_concessoes_(\d{2}-\d{2}-\d{4})_?\.(gpkg|xlsx)$", re.IGNORECASE
)


def resolve_data_files(data_dir: Path | str = DATA_DIR) -> tuple[Path, Path]:
    """Retorna o par GPKG/XLSX completo mais recente encontrado na pasta de dados."""
    root = Path(data_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"A pasta de dados não foi encontrada: {root}")
    return _select_data_files(
        (path for path in root.iterdir() if path.is_file()), location=str(root)
    )


def _select_data_files(paths, location: str = "pasta informada") -> tuple[Path, Path]:
    """Seleciona o par mensal mais recente de uma coleção de caminhos."""
    monthly_files: dict[datetime, dict[str, list[Path]]] = {}
    for path in paths:
        match = MONTHLY_FILE_PATTERN.fullmatch(path.name)
        if not match:
            continue
        try:
            reference_date = datetime.strptime(match.group(1), "%d-%m-%Y")
        except ValueError:
            continue
        extension = match.group(2).lower()
        monthly_files.setdefault(reference_date, {}).setdefault(extension, []).append(path)

    complete_dates = [
        date for date, files in monthly_files.items()
        if "gpkg" in files and "xlsx" in files
    ]
    if not complete_dates:
        raise FileNotFoundError(
            "Nenhum par mensal de dados foi encontrado em "
            f"{location}. Esperados: base_concessoes_DD-MM-AAAA.gpkg e "
            "base_concessoes_DD-MM-AAAA.xlsx (sublinhado final opcional na planilha)."
        )

    files = monthly_files[max(complete_dates)]
    gpkg_path = sorted(files["gpkg"], key=lambda path: path.name.casefold())[0]
    xlsx_path = sorted(files["xlsx"], key=lambda path: path.name.casefold())[0]
    return gpkg_path, xlsx_path
# Aproximadamente 200 m em latitude. Mantém o desenho das rodovias para a
# visualização nacional e evita enviar mais de um milhão de vértices ao navegador.
MAP_SIMPLIFICATION_TOLERANCE = 0.002
REQUIRED_COLUMNS = {
    "vl_codigo",
    "vl_br",
    "vl_extensa",
    "id_concessao",
    "nm_fantasia",
    "sg_uf_concessoes",
    "ds_fase",
    "dt_inicio",
    "geometry",
}
END_DATE_COLUMNS = ("dt_fim_aditivo_previsto", "dt_fim_original_previsto", "previsao_dt_fim")
DATE_COLUMNS = (
    "dt_assinatura", "dt_assinatura_aditivo", "dt_inicio", "dt_inicio_aditivo",
    "dt_fim_original_previsto", "dt_fim_aditivo_previsto", "previsao_dt_fim", "dt_leilao",
)

COLUMN_LABELS = {
    "vl_codigo": "Código (PNV)",
    "vl_br": "BR",
    "sg_uf": "UF",
    "ds_local_i": "Local inicial",
    "ds_local_f": "Local final",
    "vl_km_inic": "Km inicial",
    "vl_km_fina": "Km final",
    "vl_extensa": "Extensão do trecho (km)",
    "id_concessao": "ID concessão",
    "nm_fantasia": "Concessionária (fantasia)",
    "nm_popular": "Nome popular",
    "ds_trecho": "Descrição do trecho",
    "dt_assinatura": "Data de assinatura",
    "dt_assinatura_aditivo": "Data de assinatura do aditivo",
    "dt_inicio": "Inicio da concessao",
    "dt_inicio_aditivo": "Início do aditivo",
    "dt_fim_original_previsto": "Previsão do fim original da concessão",
    "dt_fim_aditivo_previsto": "Previsão do fim com aditivo",
    "previsao_dt_fim": "Previsão do fim da concessão",
    "ds_referencias": "Referências",
    "dt_leilao": "Previsão de leilão",
    "vl_prazo_anos": "Prazo (anos)",
    "nm_empresa": "Empresa",
    "sg_uf_concessoes": "UF do contrato",
    "versao_snv": "Versão do SNV",
    "ds_fase": "Fase (original)",
    "fase_rotulo": "Fase",
    "status": "Status",
    "situacao_leilao": "Situação do leilão",
}

FASE_COLORS = {
    "Concessão": "#1f77b4",
    "Concessão – otimização": "#2ca02c",
    "Concessão – aditivo": "#17becf",
    "Concessão – termo de arrolamento": "#9467bd",
    "Processo de concessão": "#ff7f0e",
    "Processo de concessão – leiloado": "#e377c2",
    "Encerrado": "#d62728",
    "Sem informação": "#7f7f7f",
}

STATUS_COLORS = {
    "Concessão ativa": "#1f77b4",
    "Em processo": "#ff7f0e",
    "Encerrado": "#d62728",
    "Sem informação": "#7f7f7f",
}

STATUS_ORDER = ["Concessão ativa", "Em processo", "Encerrado", "Sem informação"]

LEILAO_COLORS = {
    "Leilão previsto": "#ff7f0e",
    "Leilão realizado": "#1f77b4",
    "Sem informação": "#7f7f7f",
}


@st.cache_resource(show_spinner="Carregando base de concessões...")
def _load_data(gpkg_path: str, mtime_ns: int, file_size: int) -> gpd.GeoDataFrame:
    """Carrega e normaliza o GeoPackage (cache em memória)."""
    gdf = gpd.read_file(gpkg_path)

    missing_columns = sorted(REQUIRED_COLUMNS.difference(gdf.columns))
    if not any(column in gdf.columns for column in END_DATE_COLUMNS):
        missing_columns.append("dt_fim_original_previsto ou dt_fim_aditivo_previsto (ou previsao_dt_fim)")
    if missing_columns:
        raise ValueError(
            "A base geográfica não contém as colunas obrigatórias: "
            + ", ".join(missing_columns)
        )

    gdf = drop_missing_contract_ids(gdf)

    has_new_end_dates = any(
        column in gdf.columns
        for column in ("dt_fim_aditivo_previsto", "dt_fim_original_previsto")
    )
    for c in DATE_COLUMNS:
        if c in gdf.columns:
            gdf[c] = pd.to_datetime(gdf[c], errors="coerce")

    if has_new_end_dates:
        aditivo = gdf.get("dt_fim_aditivo_previsto", pd.Series(pd.NaT, index=gdf.index))
        original = gdf.get("dt_fim_original_previsto", pd.Series(pd.NaT, index=gdf.index))
        legacy = gdf.get("previsao_dt_fim", pd.Series(pd.NaT, index=gdf.index))
        gdf["previsao_dt_fim"] = aditivo.combine_first(original).combine_first(legacy)

    for c in ["vl_km_inic", "vl_km_fina", "vl_extensa"]:
        if c in gdf.columns:
            gdf[c] = pd.to_numeric(gdf[c], errors="coerce")
    if "vl_prazo_anos" in gdf.columns:
        gdf["vl_prazo_anos"] = pd.to_numeric(gdf["vl_prazo_anos"], errors="coerce")

    gdf["fase_rotulo"] = gdf["ds_fase"].map(_normalize_fase)
    gdf["status"] = gdf.apply(_derive_status, axis=1)
    leilao_dates = gdf.get("dt_leilao", pd.Series(pd.NaT, index=gdf.index))
    gdf["situacao_leilao"] = leilao_dates.map(_derive_leilao)
    gdf["pesquisa"] = _build_search_haystack(gdf)
    # A geometria original é preservada. A versão simplificada é preparada uma
    # única vez no cache e é usada somente no mapa leve.
    gdf["geometry_mapa"] = (
        gdf.geometry.simplify(MAP_SIMPLIFICATION_TOLERANCE, preserve_topology=False)
        .set_precision(0.0001)
    )
    return gdf


def load_data() -> gpd.GeoDataFrame:
    """Resolve e carrega a base mensal mais recente, mantendo cache por versão."""
    gpkg_path, _ = resolve_data_files()
    stat = gpkg_path.stat()
    return _load_data(str(gpkg_path), stat.st_mtime_ns, stat.st_size)


def data_reference_date() -> str:
    """Extrai a data de referência do nome oficial da base."""
    gpkg_path, _ = resolve_data_files()
    match = re.search(r"(\d{2})-(\d{2})-(\d{4})", gpkg_path.stem)
    return "/".join(match.groups()) if match else "Não identificada"


def snv_extent_km(df: pd.DataFrame) -> float:
    """Calcula o comprimento geodésico único das geometrias SNV selecionadas."""
    geometries = _snv_geometries(df)
    if geometries is None:
        if "vl_extensa" not in df.columns:
            return 0.0
        return float(pd.to_numeric(df["vl_extensa"], errors="coerce").sum())
    return _unique_geodesic_length_km(geometries)


def snv_extent_by_group(df: pd.DataFrame, group_column: str) -> pd.Series:
    """Calcula a extensão espacial única por grupo, sem duplicar sobreposições internas."""
    if group_column not in df.columns:
        return pd.Series(dtype=float)
    values = {
        key: snv_extent_km(group)
        for key, group in df.groupby(group_column, dropna=True, sort=False)
    }
    return pd.Series(values, dtype=float)


def _snv_geometries(df: pd.DataFrame):
    """Retorna geometrias válidas em SIRGAS 2000; None indica ausência de coluna/CRS."""
    if "geometry" not in df.columns or not hasattr(df, "crs") or df.crs is None:
        return None
    geometries = df.geometry.dropna()
    geometries = geometries.loc[~geometries.is_empty]
    if geometries.empty:
        return []
    if geometries.crs.to_epsg() != 4674:
        geometries = geometries.to_crs("EPSG:4674")
    return list(geometries)


def _unique_geodesic_length_km(geometries) -> float:
    if not geometries:
        return 0.0
    merged = union_all(geometries)
    # EPSG:4674 usa o elipsoide GRS 80.
    return float(Geod(ellps="GRS80").geometry_length(merged) / 1000)


def distinct_contracts(df: pd.DataFrame, status: str | None = None) -> int:
    """Conta contratos distintos, opcionalmente limitados a um status."""
    selected = df if status is None else df.loc[df["status"] == status]
    return int(selected["id_concessao"].dropna().nunique())


def data_quality_report(gdf: gpd.GeoDataFrame) -> pd.DataFrame:
    """Produz indicadores objetivos de integridade para a base carregada."""
    geometry = gdf.geometry
    missing_contract = int(gdf["id_concessao"].isna().sum())
    missing_code = int(gdf["vl_codigo"].isna().sum())
    missing_geometry = int(geometry.isna().sum() + geometry.is_empty.sum())
    invalid_geometry = int((~geometry.isna() & ~geometry.is_empty & ~geometry.is_valid).sum())
    invalid_dates = int(
        (
            gdf["dt_inicio"].notna()
            & gdf["previsao_dt_fim"].notna()
            & (gdf["dt_inicio"] > gdf["previsao_dt_fim"])
        ).sum()
    )
    negative_extent = int((pd.to_numeric(gdf["vl_extensa"], errors="coerce") < 0).sum())
    crs_ok = bool(gdf.crs and gdf.crs.to_epsg() in {4326, 4674})

    checks = [
        ("Esquema obrigatório", 0, "OK"),
        (
            "CRS geográfico compatível (EPSG:4326/4674)",
            0 if crs_ok else 1,
            "OK" if crs_ok else "Crítico",
        ),
        ("Registros sem ID de concessão", missing_contract, "Atenção"),
        ("Registros sem código PNV", missing_code, "Atenção"),
        ("Geometrias ausentes ou vazias", missing_geometry, "Atenção"),
        ("Geometrias inválidas", invalid_geometry, "Crítico"),
        ("Datas de início posteriores à previsão do fim", invalid_dates, "Crítico"),
        ("Extensões de registro negativas", negative_extent, "Crítico"),
    ]
    return pd.DataFrame(checks, columns=["Verificação", "Ocorrências", "Classificação"])


def load_dicionario() -> pd.DataFrame:
    _, xlsx_path = resolve_data_files()
    stat = xlsx_path.stat()
    for attempt in range(3):
        try:
            return _load_dicionario(str(xlsx_path), stat.st_mtime_ns, stat.st_size)
        except PermissionError as error:
            if attempt == 2:
                raise PermissionError(
                    f"Não foi possível ler o dicionário em {xlsx_path}. "
                    "Feche a planilha no Excel ou aguarde a sincronização do OneDrive e tente novamente."
                ) from error
            time.sleep(0.5)


@st.cache_data(show_spinner=False)
def _load_dicionario(xlsx_path: str, mtime_ns: int, file_size: int) -> pd.DataFrame:
    sheet = pd.read_excel(xlsx_path, sheet_name="dicionario_de_dados")
    sheet.columns = [str(column).strip() for column in sheet.columns]
    return sheet


def _normalize_fase(fase: object) -> str:
    """Converte a fase original (sujeita a variações) em rótulo amigável."""
    if fase is None or (isinstance(fase, float) and pd.isna(fase)):
        return "Sem informação"
    f = str(fase).casefold().replace("_", " ").replace("&", " ")
    if "encerrado" in f:
        return "Encerrado"
    if "arrolamento" in f:
        return "Concessão – termo de arrolamento"
    if "leiloado" in f:
        return "Processo de concessão – leiloado"
    if "aditivo" in f:
        return "Concessão – aditivo"
    if "otimiza" in f:
        return "Concessão – otimização"
    if "processo" in f:
        return "Processo de concessão"
    return "Concessão"


def drop_missing_contract_ids(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Remove registros sem identificador de concessão, inclusive zero sentinela."""
    ids = gdf["id_concessao"]
    has_value = ids.notna() & ids.astype("string").str.strip().ne("").fillna(False)
    is_zero = pd.to_numeric(ids, errors="coerce").eq(0).fillna(False)
    return gdf.loc[has_value & ~is_zero].copy()


def _derive_status(row: pd.Series) -> str:
    fase = str(row["ds_fase"]).casefold() if pd.notna(row["ds_fase"]) else ""
    if "encerrado" in fase:
        return "Encerrado"
    if "processo" in fase:
        return "Em processo"
    hoje = pd.Timestamp.today().normalize()
    if pd.notna(row["previsao_dt_fim"]):
        return "Concessão ativa" if row["previsao_dt_fim"] >= hoje else "Encerrado"
    if pd.notna(row["dt_inicio"]):
        return "Concessão ativa"
    return "Sem informação"


def _derive_leilao(dt: object) -> str:
    """Classifica o trecho pela situação da data de leilão (se informada)."""
    if dt is None or pd.isna(dt):
        return "Sem informação"
    hoje = pd.Timestamp.today().normalize()
    return "Leilão realizado" if dt < hoje else "Leilão previsto"


def _build_search_haystack(gdf: gpd.GeoDataFrame) -> pd.Series:
    cols = [
        "vl_br",
        "ds_trecho",
        "ds_local_i",
        "ds_local_f",
        "vl_codigo",
        "nm_fantasia",
        "nm_empresa",
    ]
    parts = [gdf[c].fillna("").astype(str) for c in cols if c in gdf.columns]
    return pd.concat(parts, axis=1).agg(" ".join, axis=1).str.casefold()


def apply_filters(
    df: gpd.GeoDataFrame,
    ufs=None,
    brs=None,
    fases=None,
    statuses=None,
    concessions=None,
    search_text=None,
    anos_venc=None,
    empresas=None,
) -> gpd.GeoDataFrame:
    out = df.copy()
    if ufs:
        out = out[out["sg_uf_concessoes"].isin(ufs)]
    if brs:
        brs = {str(b) for b in brs}
        out = out[out["vl_br"].astype(str).isin(brs)]
    if fases:
        out = out[out["fase_rotulo"].isin(fases)]
    if statuses:
        out = out[out["status"].isin(statuses)]
    if concessions:
        out = out[out["nm_fantasia"].isin(concessions)]
    if empresas:
        out = out[out["nm_empresa"].isin(empresas)]
    if anos_venc:
        out = out[out["previsao_dt_fim"].dt.year.isin(anos_venc)]
    if search_text:
        t = search_text.strip().casefold()
        out = out[out["pesquisa"].str.contains(t, regex=False)]
    return out


def formatted_table(df: gpd.GeoDataFrame) -> pd.DataFrame:
    """Ordena colunas pelo esquema local sem depender da planilha XLSX."""
    excluded = {"geometry", "geometry_mapa", "pesquisa", "vl_extensao_km"}
    cols = [column for column in COLUMN_LABELS if column in df.columns]
    extras = [column for column in df.columns if column not in cols and column not in excluded]
    cols.extend(extras)
    return df[cols].copy()
