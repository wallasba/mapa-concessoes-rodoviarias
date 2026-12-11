import json
import math
from datetime import datetime
from html import escape
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import folium
import geopandas as gpd
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from data_loader import (
    COLUMN_LABELS,
    FASE_COLORS,
    LEILAO_COLORS,
    STATUS_ORDER,
    apply_filters,
    data_reference_date,
    distinct_contracts,
    formatted_table,
    load_data,
    load_dicionario,
    snv_extent_km,
    snv_extent_by_group,
)

st.set_page_config(
    page_title="Mapa de Concessões Rodoviárias",
    page_icon="🛣️",
    layout="wide",
    initial_sidebar_state="expanded",
)

MAP_WIDTH = 1200
MAP_HEIGHT = 660
PORTABLE_MAP_WIDTH = 1200
PORTABLE_MAP_HEIGHT = 660
MAP_RENDER_VERSION = 7
BASEMAPS = {
    "OpenStreetMap (raster)": "OpenStreetMap",
    "Sem mapa-base (mais leve)": None,
}
STATUS_CHART_COLORS = dict(
    zip(STATUS_ORDER, ["#2da77a", "#e3a83b", "#929aa4", "#697586"])
)
FASE_EXPLANATIONS = {
    "Concessão": "Trecho incluído em uma concessão rodoviária, com uma empresa responsável pela operação e pelas obrigações do contrato.",
    "Concessão – otimização": "Contrato existente em processo de ajustes para manter a prestação do serviço e viabilizar investimentos.",
    "Concessão – aditivo": "Contrato que recebeu uma alteração formal, como a inclusão, a mudança ou a reprogramação de obrigações.",
    "Concessão – termo de arrolamento": "Cadastro associado ao inventário e à transferência de bens ligados à rodovia ou à concessão.",
    "Processo de concessão": "Trecho em alguma etapa de preparação ou andamento para ser concedido. O rótulo, sozinho, não indica que a operação já começou.",
    "Processo de concessão – leiloado": "O cadastro indica que houve leilão. Esse rótulo, sozinho, não confirma a assinatura do contrato nem o início da operação.",
    "Encerrado": "Concessão marcada como encerrada na base. Consulte as datas e o status para entender a situação registrada.",
    "Sem informação": "A base não informa uma fase para este trecho.",
}
STATUS_EXPLANATIONS = {
    "Concessão ativa": "Classificação calculada pelo painel a partir da fase, da data de início e da previsão do fim do contrato informadas na base.",
    "Em processo": "A fase registrada indica que o trecho está em processo de concessão.",
    "Encerrado": "A fase informa encerramento ou a previsão registrada para o fim do contrato já passou.",
    "Sem informação": "A base não tem dados suficientes para atribuir um status.",
}
LEILAO_EXPLANATIONS = {
    "Leilão previsto": "A data de leilão registrada é hoje ou uma data futura.",
    "Leilão realizado": "A data registrada já passou. Isso reflete a data da base e não confirma, por si só, o resultado oficial do leilão.",
    "Sem informação": "A base não informa uma data de leilão.",
}


def apply_visual_theme() -> None:
    """Aplica ajustes visuais leves sobre o tema nativo do Streamlit."""
    st.markdown(
        """
        <style>
        .block-container { max-width: 1480px; padding-top: 1.8rem; padding-bottom: 3rem; }
        [data-testid="stSidebar"] { background: #121820; }
        [data-testid="stMetric"] {
            background: #151c24; border: 1px solid #303944;
            border-radius: 12px; padding: .85rem 1rem;
        }
        .filter-chip-empty {
            padding: .4rem .7rem; border-radius: 999px;
            border: 1px solid #475569; background: #202a35;
            color: #cbd5e1; font-size: .88rem;
        }
        .st-key-active-filter-chip-list [data-testid="stButton"] > button {
            width: auto; min-height: 1.6rem; justify-content: flex-start;
            padding: 0 .15rem; border: 0; border-radius: .25rem;
            background: transparent; color: var(--primary-color, #60a5fa);
            font-size: .84rem; white-space: normal; line-height: 1.15;
        }
        .st-key-active-filter-chip-list [data-testid="stButton"] > button:hover {
            background: transparent; color: #bfdbfe; text-decoration: underline;
        }
        .st-key-active-filter-chip-list [data-testid="stButton"] > button:focus-visible {
            outline: 2px solid #93c5fd; outline-offset: 2px;
        }
        .st-key-active-filter-summary {
            font-family: Arial, sans-serif;
            margin: 0 0 .35rem;
        }
        .st-key-active-filter-summary [data-testid="stVerticalBlock"] {
            gap: .3rem;
        }
        .st-key-active-filter-summary [data-testid="stMarkdownContainer"],
        .st-key-active-filter-summary [data-testid="stButton"] > button {
            font-family: Arial, sans-serif;
        }
        .st-key-active-filter-summary [data-testid="stMarkdownContainer"] p {
            margin: 0; font-size: .88rem; line-height: 1.25;
        }
        .st-key-active-filter-chip-list [data-testid="stVerticalBlock"] {
            gap: .2rem;
        }
        @media (max-width: 768px) {
            .block-container { padding: 1rem 1rem 2rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def style_figure(fig):
    """Aplica tipografia, margens e linhas consistentes aos gráficos Plotly."""
    fig.update_layout(
        template="plotly_dark",
        font={"family": "Arial, sans-serif", "size": 12, "color": "#e6edf3"},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 18, "r": 18, "t": 58, "b": 24},
        title={"x": 0.02, "xanchor": "left", "font": {"size": 17}},
        hoverlabel={"bgcolor": "#202a35", "font": {"color": "#e6edf3"}},
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor="#303944")
    fig.update_yaxes(gridcolor="#303944", zeroline=False)
    return fig


def show_chart(fig) -> None:
    with st.container(border=True):
        st.plotly_chart(style_figure(fig), width="stretch", config={"displaylogo": False})
MAP_PROPERTIES = [
    "vl_codigo",
    "vl_br",
    "sg_uf_concessoes",
    "id_concessao",
    "nm_fantasia",
    "nm_empresa",
    "ds_trecho",
    "fase_rotulo",
    "status",
    "dt_assinatura",
    "dt_assinatura_aditivo",
    "dt_inicio",
    "dt_inicio_aditivo",
    "dt_fim_original_previsto",
    "dt_fim_aditivo_previsto",
    "previsao_dt_fim",
    "dt_leilao",
    "ds_referencias",
]
MAP_SUPPORT_PROPERTIES = ["ds_referencias_url"]
MAP_DATE_PROPERTIES = (
    "dt_assinatura", "dt_assinatura_aditivo", "dt_inicio", "dt_inicio_aditivo",
    "dt_fim_original_previsto", "dt_fim_aditivo_previsto", "dt_leilao", "previsao_dt_fim",
)


def map_attribute_fields(gdf_data: gpd.GeoDataFrame, include_support: bool = True) -> list[str]:
    """Return fields available in map GeoJSON properties."""
    has_new_end_dates = any(
        column in gdf_data.columns
        for column in ("dt_fim_original_previsto", "dt_fim_aditivo_previsto")
    )
    candidates = MAP_PROPERTIES + (MAP_SUPPORT_PROPERTIES if include_support else [])
    return [
        column
        for column in candidates
        if column in gdf_data.columns
        and not (column == "previsao_dt_fim" and has_new_end_dates)
    ]


def map_geojson(gdf_data: gpd.GeoDataFrame) -> dict:
    """Prepara apenas os atributos necessários e a geometria simplificada."""
    properties = map_attribute_fields(gdf_data)
    map_data = gpd.GeoDataFrame(
        gdf_data[properties].copy(),
        geometry=gdf_data["geometry_mapa"],
        crs=gdf_data.crs,
    )
    for column in MAP_DATE_PROPERTIES:
        if column in map_data.columns:
            map_data[column] = pd.to_datetime(map_data[column], errors="coerce").dt.strftime(
                "%d/%m/%Y"
            ).fillna("Sem informação")
    return json.loads(map_data.to_json(na="null", drop_id=True))


def valid_map_rows(gdf_data: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Remove geometrias ausentes ou vazias antes de enviar dados ao Leaflet."""
    geometry = gdf_data["geometry_mapa"]
    return gdf_data.loc[~geometry.isna() & ~geometry.is_empty]


def add_overlap_selector(m: folium.Map, layer, fields: list[str], aliases: dict[str, str]) -> None:
    """Exibe todas as feições próximas ao mesmo ponto de clique no Leaflet."""
    fields_json = json.dumps(fields)
    aliases_json = json.dumps(aliases, ensure_ascii=False)
    script = """
    (function () {
        const fields = __FIELDS__;
        const aliases = __ALIASES__;
        const clickTolerance = 10;

        // Este script é inserido pelo Folium antes da criação das variáveis do
        // mapa e da camada. Esperar o iframe concluir o carregamento evita que
        // uma referência prematura interrompa todo o JavaScript do mapa.
        window.addEventListener("load", function () {
        const map = window["__MAP_NAME__"];
        const concessionLayer = window["__LAYER_NAME__"];
        if (!map || !concessionLayer) {
            console.error("Não foi possível inicializar o seletor de feições.");
            return;
        }
        const indexedLayers = [];
        concessionLayer.eachLayer(layer => {
            if (layer.feature && layer.getBounds) {
                indexedLayers.push({ layer, bounds: layer.getBounds() });
            }
        });

        function escapeHtml(value) {
            return String(value ?? "Sem informação")
                .replace(/&/g, "&amp;")
                .replace(/</g, "&lt;")
                .replace(/>/g, "&gt;")
                .replace(/\"/g, "&quot;")
                .replace(/'/g, "&#039;");
        }

        function squaredDistanceToSegment(point, start, end) {
            const dx = end.x - start.x;
            const dy = end.y - start.y;
            if (dx === 0 && dy === 0) {
                return (point.x - start.x) ** 2 + (point.y - start.y) ** 2;
            }
            const factor = Math.max(0, Math.min(1,
                ((point.x - start.x) * dx + (point.y - start.y) * dy) / (dx * dx + dy * dy)
            ));
            const x = start.x + factor * dx;
            const y = start.y + factor * dy;
            return (point.x - x) ** 2 + (point.y - y) ** 2;
        }

        function closestDistance(point, latLngs) {
            if (!latLngs || latLngs.length < 2) return Infinity;
            if (Array.isArray(latLngs[0])) {
                return Math.min(...latLngs.map(part => closestDistance(point, part)));
            }
            let minimum = Infinity;
            for (let index = 1; index < latLngs.length; index += 1) {
                const start = map.latLngToContainerPoint(latLngs[index - 1]);
                const end = map.latLngToContainerPoint(latLngs[index]);
                minimum = Math.min(minimum, squaredDistanceToSegment(point, start, end));
            }
            return minimum;
        }

        function details(properties) {
            return fields.map(field => {
                let value = escapeHtml(properties[field]);
                if (field === "ds_referencias" && properties[field]) {
                    try {
                        const url = new URL(properties.ds_referencias_url);
                        if (["http:", "https:"].includes(url.protocol)) {
                            value = `<a class="reference-link" href="${escapeHtml(url.href)}" target="_blank" rel="noopener noreferrer">${value}</a>`;
                        }
                    } catch (error) {
                        // Mantém o identificador como texto se a URL estiver ausente ou inválida.
                    }
                }
                return `<tr><th>${escapeHtml(aliases[field] || field)}</th><td>${value}</td></tr>`;
            }).join("");
        }

        function showFeatures(event) {
            const point = map.latLngToContainerPoint(event.latlng);
            const northWest = map.containerPointToLatLng(
                L.point(point.x - clickTolerance, point.y - clickTolerance)
            );
            const southEast = map.containerPointToLatLng(
                L.point(point.x + clickTolerance, point.y + clickTolerance)
            );
            const clickBounds = L.latLngBounds(northWest, southEast);
            const hits = [];
            indexedLayers.forEach(item => {
                if (!clickBounds.intersects(item.bounds)) return;
                const layer = item.layer;
                const distance = Math.sqrt(closestDistance(point, layer.getLatLngs()));
                if (distance <= clickTolerance && layer.feature) {
                    hits.push({ distance, properties: layer.feature.properties });
                }
            });
            if (!hits.length) return;

            hits.sort((first, second) => first.distance - second.distance);
            const cards = hits.map((hit, index) => `
                <section class="overlap-card">
                    <h4>Feição ${index + 1}</h4>
                    <table>${details(hit.properties)}</table>
                </section>`).join("");
            const title = hits.length === 1 ? "Feição selecionada" : `${hits.length} feições neste ponto`;
            const popup = L.popup({ maxWidth: 560, minWidth: 340, className: "overlap-popup" })
                .setLatLng(event.latlng)
                .setContent(`<style>
                    .overlap-popup .leaflet-popup-content { max-height: 360px; overflow-y: auto; }
                    .overlap-card { border-top: 1px solid #d1d5db; padding: 8px 0; }
                    .overlap-card:first-of-type { border-top: 0; padding-top: 0; }
                    .overlap-card h4 { margin: 0 0 6px; font-size: 14px; }
                    .overlap-card table { border-collapse: collapse; font-size: 12px; width: 100%; }
                    .overlap-card th { text-align: left; padding: 2px 8px 2px 0; vertical-align: top; white-space: nowrap; }
                    .overlap-card td { padding: 2px 0; }
                </style><strong>${title}</strong>${cards}`);
            popup.once("add", function () {
                popup.getElement().querySelectorAll("a.reference-link").forEach(link => {
                    link.addEventListener("click", clickEvent => clickEvent.stopPropagation());
                });
            });
            popup.openOn(map);
        }

        map.on("click", showFeatures);
        });
    })();
    """
    script = (
        script.replace("__MAP_NAME__", m.get_name())
        .replace("__LAYER_NAME__", layer.get_name())
        .replace("__FIELDS__", fields_json)
        .replace("__ALIASES__", aliases_json)
    )
    m.get_root().script.add_child(folium.Element(script))


def build_map_html(gdf_data: gpd.GeoDataFrame, basemap_key: str) -> str:
    """Cria um Folium dinâmico com o mapa-base selecionado."""
    m = folium.Map(
        location=[-14.5, -51.0],
        zoom_start=5,
        tiles=BASEMAPS[basemap_key],
        height=MAP_HEIGHT,
        prefer_canvas=True,
        control_scale=True,
    )
    bounds = gdf_data["geometry_mapa"].dropna().total_bounds
    if all(math.isfinite(value) for value in bounds):
        m.fit_bounds([[bounds[1], bounds[0]], [bounds[3], bounds[2]]])

    def style_fn(feature):
        fase = feature["properties"].get("fase_rotulo") or "Sem informação"
        return {
            "color": FASE_COLORS.get(fase, "#7f7f7f"),
            "weight": 2,
            "opacity": 0.85,
        }

    available_fields = set(map_attribute_fields(gdf_data))
    popup_fields = [field for field in MAP_PROPERTIES if field in available_fields]
    aliases = {field: COLUMN_LABELS.get(field, field) + ": " for field in popup_fields}
    geojson_layer = folium.GeoJson(
        map_geojson(gdf_data),
        name="Trechos de concessão",
        style_function=style_fn,
        smooth_factor=1.5,
    ).add_to(m)
    add_overlap_selector(m, geojson_layer, popup_fields, aliases)
    return m.get_root().render()


def map_signature(df: pd.DataFrame, basemap_key: str | None = None) -> tuple:
    """Identifica a seleção sem serializar a geometria completa na sessão."""
    return MAP_RENDER_VERSION, basemap_key, tuple(df.index.tolist())


def map_needs_refresh(current_signature: tuple | None, signature: tuple) -> bool:
    """Indica se filtros, mapa-base ou versão do mapa mudaram."""
    return current_signature != signature


def build_portable_map_html(gdf_data: gpd.GeoDataFrame) -> str:
    """Cria um HTML vetorial autocontido, sem tiles, CDN ou acesso externo."""
    geoms = gdf_data["geometry_mapa"]
    bounds = geoms.bounds
    min_x, min_y = bounds[["minx", "miny"]].min()
    max_x, max_y = bounds[["maxx", "maxy"]].max()
    span_x = max(max_x - min_x, 0.01)
    span_y = max(max_y - min_y, 0.01)
    padding = 18
    scale = min(
        (PORTABLE_MAP_WIDTH - 2 * padding) / span_x,
        (PORTABLE_MAP_HEIGHT - 2 * padding) / span_y,
    )
    offset_x = (PORTABLE_MAP_WIDTH - span_x * scale) / 2 - min_x * scale
    offset_y = (PORTABLE_MAP_HEIGHT - span_y * scale) / 2 + max_y * scale

    def point_to_svg(x, y):
        return f"{x * scale + offset_x:.1f},{-y * scale + offset_y:.1f}"

    paths = []
    for _, row in gdf_data.iterrows():
        geometry = row["geometry_mapa"]
        parts = geometry.geoms if hasattr(geometry, "geoms") else [geometry]
        title = escape(
            f"BR {row.get('vl_br', '—')} | {row.get('nm_fantasia', 'Sem informação')} | "
            f"{row.get('ds_trecho', 'Sem descrição')}"
        )
        color = FASE_COLORS.get(row.get("fase_rotulo"), "#7f7f7f")
        for part in parts:
            coords = list(part.coords)
            if len(coords) < 2:
                continue
            path = "M " + " L ".join(point_to_svg(x, y) for x, y in coords)
            paths.append(f'<path d="{path}" stroke="{color}"><title>{title}</title></path>')

    return f'''<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Mapa de Concessões Rodoviárias</title>
<style>
body {{ margin: 24px; font-family: Arial, sans-serif; color: #1f2937; }}
svg {{ width: 100%; max-height: 82vh; background: #f8fafc; border: 1px solid #dbe3eb; border-radius: 8px; }}
path {{ fill: none; stroke-width: 1.35; stroke-linecap: round; stroke-linejoin: round; opacity: .86; }}
path:hover {{ stroke: #111827; stroke-width: 3; opacity: 1; }}
</style></head><body>
<h1>Mapa de Concessões Rodoviárias</h1>
<p>Mapa vetorial portátil, sem raster ou recursos externos. Passe o mouse sobre um trecho para ver seu resumo.</p>
<p><small>Fonte: Base do SNV · Referência: {data_reference_date()} · Registros: {len(gdf_data):,}</small></p>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {PORTABLE_MAP_WIDTH} {PORTABLE_MAP_HEIGHT}" role="img" aria-label="Mapa de concessões rodoviárias">{''.join(paths)}</svg>
</body></html>'''


def serialize_geojson_export(df: gpd.GeoDataFrame) -> bytes:
    """Serializa GeoJSON com metadados de referência e da seleção."""
    geojson_export = gpd.GeoDataFrame(
        formatted_table(df), geometry=df.geometry, crs=df.crs
    )
    for column in geojson_export.select_dtypes(include=["datetime64", "datetimetz"]):
        geojson_export[column] = geojson_export[column].dt.strftime("%Y-%m-%d")
    payload = json.loads(geojson_export.to_json(na="null"))
    payload["metadata"] = export_metadata(df)
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def export_metadata(df: pd.DataFrame) -> dict:
    """Metadados comuns aos arquivos exportados pelo painel."""
    return {
        "titulo": "Concessões Rodoviárias Federais",
        "fonte": "Base do SNV",
        "data_referencia": data_reference_date(),
        "gerado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "quantidade_registros": int(len(df)),
        "quantidade_concessoes": distinct_contracts(df),
        "extensao_registros_snv_km": round(snv_extent_km(df), 2),
        "crs": str(getattr(df, "crs", "Não informado")),
    }


def serialize_csv_package(df: gpd.GeoDataFrame) -> bytes:
    """Empacota CSV e metadados em um ZIP reproduzível e autoexplicativo."""
    table = formatted_table(df)
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(
            "concessoes_filtradas.csv",
            table.to_csv(index=False).encode("utf-8-sig"),
        )
        archive.writestr(
            "metadados.json",
            json.dumps(export_metadata(df), ensure_ascii=False, indent=2).encode("utf-8"),
        )
    return output.getvalue()


def legend_html(items: list, colors: dict) -> str:
    badges = "".join(
        f'<span style="display:inline-flex;align-items:center;margin-right:14px;">'
        f'<span style="width:14px;height:5px;background:{colors[c]};'
        f'border-radius:2px;margin-right:6px;display:inline-block;"></span>{c}</span>'
        for c in items
    )
    return f'<div style="font-size:12px;color:#cbd5e1;padding:4px 0;">{badges}</div>'


def render_filter_summary(
    ufs, brs, fases, statuses, concessions, empresas, years, search, result_count
):
    selections = (
        ("UF", "f_uf", ufs),
        ("BR", "f_br", brs),
        ("Fase", "f_fase", fases),
        ("Status", "f_status", statuses),
        ("Concession\u00e1ria", "f_concessao", concessions),
        ("Empresa", "f_empresa", empresas),
        ("Vencimento", "f_ano", years),
    )
    active_chips = [
        (label, key, value)
        for label, key, values in selections
        for value in values
    ]
    if search.strip():
        active_chips.append(("Busca", "f_search", search.strip()))

    with st.container(key="active-filter-summary"):
        summary, actions = st.columns([4, 1], vertical_alignment="center")
        with summary:
            st.markdown(
                f"**Filtros ativos ({len(active_chips)})**  "
                f"{result_count:,} trechos encontrados"
            )
        if active_chips:
            with actions:
                st.button(
                    "Limpar tudo",
                    key="clear_active_filters",
                    on_click=clear_all_filters,
                    width="stretch",
                )
            with st.container(key="active-filter-chip-list"):
                for start in range(0, len(active_chips), 4):
                    chip_row = active_chips[start : start + 4]
                    columns = st.columns(len(chip_row))
                    for index, (column, (label, key, value)) in enumerate(zip(columns, chip_row)):
                        with column:
                            st.button(
                                f"{label}: {value}  \u00d7",
                                key=f"remove_active_{key}_{start + index}",
                                help="Remover esta sele\u00e7\u00e3o",
                                on_click=remove_active_filter,
                                args=(key, value),
                            )
        else:
            st.markdown(
                '<span class="filter-chip-empty">Todos os registros da base</span>',
                unsafe_allow_html=True,
            )


def kpis(df):
    total_snv_km = snv_extent_km(df)
    ativas = distinct_contracts(df, "Concessão ativa")
    concessoes = distinct_contracts(df)
    st.caption(f"{len(df):,} segmentos exibidos de {len(load_data()):,} na base completa")
    c1, c2, c3, c4 = st.columns(4)
    with c1.container(border=True):
        st.metric("Registros SNV", f"{len(df):,}", help="Feições da base após os filtros.")
    with c2.container(border=True):
        st.metric(
            "Extensão SNV (km)",
            f"{total_snv_km:,.0f}",
            help="Comprimento geodésico da união das geometrias SNV filtradas; sobreposições contam uma vez.",
        )
    with c3.container(border=True):
        st.metric("Concessões distintas", f"{concessoes:,}")
    with c4.container(border=True):
        st.metric("Concessões ativas", f"{ativas:,}")


def tab_mapa(df, basemap_key: str):
    if len(df) == 0:
        st.warning("Nenhum segmento atende aos filtros selecionados.")
        return
    map_rows = valid_map_rows(df)
    if map_rows.empty:
        st.warning("Os trechos filtrados não possuem geometria válida para exibição no mapa.")
        return
    fase_order = sys_fases(map_rows)
    st.markdown(
        f"**{len(map_rows):,} trechos** em mapa interativo. Arraste, amplie, clique em um segmento "
        f"para consultar os atributos.",
    )
    signature = map_signature(map_rows, basemap_key)
    current_signature = st.session_state.get("map_signature")
    if map_needs_refresh(current_signature, signature):
        with st.spinner("Preparando mapa interativo..."):
            st.session_state["map_html"] = build_map_html(map_rows, basemap_key)
            st.session_state["map_signature"] = signature
        current_signature = signature

    map_html = st.session_state["map_html"]
    # A API moderna recebe o HTML diretamente, sem data URL e sem depender do
    # componente legado que aceitava apenas largura numérica.
    st.iframe(map_html, height=MAP_HEIGHT, width="stretch")
    st.markdown(legend_html(fase_order, FASE_COLORS), unsafe_allow_html=True)
    leilao_present = sorted(
        {v for v in df["situacao_leilao"].dropna().unique() if v in LEILAO_COLORS},
        key=lambda v: list(LEILAO_COLORS).index(v),
    )
    if leilao_present:
        st.markdown(legend_html(leilao_present, LEILAO_COLORS), unsafe_allow_html=True)
    download_map, download_offline = st.columns(2)
    with download_map:
        st.download_button(
            "⬇️ Baixar mapa interativo com mapa-base (HTML)",
            map_html.encode("utf-8"),
            file_name="mapa_concessoes_com_mapa_base.html",
            mime="text/html",
            help="Mantém o mapa-base selecionado. É necessário acesso à internet para carregar os tiles e recursos do mapa.",
        )
    with download_offline:
        st.download_button(
            "Baixar mapa vetorial offline (HTML)",
            build_portable_map_html(map_rows).encode("utf-8"),
            file_name="mapa_concessoes_offline.html",
            mime="text/html",
            help="Arquivo leve e autocontido, sem mapa-base ou acesso à internet.",
        )


def sys_fases(df):
    present = [f for f in df["fase_rotulo"].dropna().unique() if f in FASE_COLORS]
    ordered = [f for f in FASE_COLORS if f in present]
    ordered += [f for f in present if f not in ordered]
    return ordered


def tab_conceitos() -> None:
    st.markdown(
        "Definições para interpretar as classificações e métricas do painel. "
        "Elas explicam os dados exibidos e não substituem contratos ou atos oficiais."
    )

    st.subheader("Fases")
    st.caption(
        "Fase descreve a classificação do trecho na base. Ela não substitui o status "
        "nem confirma, por si só, se a operação já começou."
    )
    phase_columns = st.columns(2)
    for index, phase in enumerate(FASE_COLORS):
        with phase_columns[index % 2].container(border=True):
            st.markdown(f"**{phase}**")
            st.write(FASE_EXPLANATIONS[phase])
    st.markdown(
        "Referências: [otimização de contratos](https://www.gov.br/antt/pt-br/cadeia-de-valor-antt/promocao-de-outorga-infraestrutura-rodoviaria-concedida/desenvolver-e-acompanhar-projetos-de-reestruturacao-da-infraestrutura-rodoviaria), "
        "[alterações contratuais](https://anttlegis.antt.gov.br/action/ActionDatalegis.php?acao=abrirTextoAto&cod_menu=10602&cod_modulo=422&link=S&numeroAto=00006063&orgao=DG%2FANTT%2FMT&seqAto=000&tipo=RES&valorAno=2025) e "
        "[termo de arrolamento e transferência de bens](https://anttlegis.antt.gov.br/action/TematicaAction.php?acao=abrirVinculos&cod_menu=7220&cod_modulo=392&cotematica=13446506)."
    )

    status_col, auction_col = st.columns(2)
    with status_col:
        st.subheader("Status")
        st.caption("Resumo calculado pelo painel a partir da fase e das datas da base.")
        for label in STATUS_ORDER:
            st.markdown(f"**{label}** — {STATUS_EXPLANATIONS[label]}")
    with auction_col:
        st.subheader("Situação do leilão")
        st.caption("O painel compara a data registrada com a data atual.")
        for label in LEILAO_COLORS:
            st.markdown(f"**{label}** — {LEILAO_EXPLANATIONS[label]}")

    st.subheader("Termos da base")
    st.markdown(
        "**SNV — Sistema Nacional de Viação:** sistema que organiza a infraestrutura de transportes do país; a versão do SNV informa a edição do cadastro usada. "
        "**PNV — Plano Nacional de Viação:** plano instituído por lei que orienta a organização da viação nacional; o código PNV identifica o trecho rodoviário na base. "
        "Veja a [página de PNV e SNV do DNIT](https://www.gov.br/dnit/pt-br/assuntos/atlas-e-mapas/pnv-e-snv)."
    )
    st.markdown(
        "**Trecho ou segmento:** parte da rodovia representada por um registro e uma geometria na base. "
        "Vários trechos podem estar associados à mesma concessão."
    )
    st.markdown(
        "**Extensão geométrica SNV:** comprimento geodésico das geometrias dos trechos filtrados. "
        "Geometrias coincidentes ou sobrepostas são contadas uma única vez no total. "
        "Nos gráficos por grupo, a união é calculada dentro de cada grupo; por isso, grupos diferentes podem compartilhar trechos."
    )


def tab_estatisticas(df):
    if len(df) == 0:
        st.warning("Nenhum segmento com os filtros atuais.")
        return
    c1, c2 = st.columns(2)
    with c1:
        uf_km = snv_extent_by_group(df, "sg_uf_concessoes").sort_values(ascending=False)
        fig = px.bar(
            x=uf_km.index,
            y=uf_km.values,
            labels={"x": "UF da concessão", "y": "km"},
            title="Extensão espacial única SNV por UF",
            color_discrete_sequence=["#176b5b"],
        )
        show_chart(fig)
    with c2:
        fase_cnt = df["fase_rotulo"].value_counts()
        fig2 = go.Figure(
            go.Pie(
                labels=fase_cnt.index,
                values=fase_cnt.values,
                hole=0.45,
                marker=dict(colors=[FASE_COLORS.get(f, "#7f7f7f") for f in fase_cnt.index]),
            )
        )
        fig2.update_layout(title="Trechos por fase")
        show_chart(fig2)

    c3, c4 = st.columns(2)
    with c3:
        top = snv_extent_by_group(df, "nm_fantasia").sort_values(ascending=True).tail(15)
        fig3 = px.bar(
            x=top.values,
            y=top.index,
            orientation="h",
            labels={"x": "km", "y": ""},
            title="Top 15 concessionárias por extensão geométrica única",
            color_discrete_sequence=["#176b5b"],
        )
        show_chart(fig3)
    with c4:
        anos = df.dropna(subset=["dt_inicio"])["dt_inicio"].dt.year.value_counts().sort_index()
        show_chart(
            px.bar(
                x=anos.index,
                y=anos.values,
                labels={"x": "Ano", "y": "Trechos"},
                title="Início de contratos por ano",
                color_discrete_sequence=["#176b5b"],
            )
        )

    c5, c6 = st.columns(2)
    with c5:
        br_km = (
            snv_extent_by_group(df, "vl_br").sort_values(ascending=False).head(12)
        )
        fig5 = px.bar(
            x=br_km.index,
            y=br_km.values,
            labels={"x": "BR", "y": "km"},
            title="Top 12 rodovias (BR) por extensão",
        )
        show_chart(fig5)
    with c6:
        status_km = (
            snv_extent_by_group(df, "status")
            .reindex([s for s in STATUS_ORDER if s in df["status"].unique()])
        )
        show_chart(
            px.bar(
                x=status_km.index,
                y=status_km.values,
                labels={"x": "Status", "y": "km"},
                title="Extensão espacial única SNV por status",
                color=status_km.index,
                color_discrete_map=STATUS_CHART_COLORS,
            ),
        )


def tab_dados(df):
    if len(df) == 0:
        st.warning("Nenhum segmento com os filtros atuais.")
        return
    tbl = formatted_table(df)
    st.dataframe(tbl.reset_index(drop=True), width="stretch", height=520)
    c1, c2 = st.columns(2)
    c1.download_button(
        "⬇️ Baixar dados e metadados (ZIP)",
        serialize_csv_package(df),
        file_name="concessoes_filtradas.zip",
        mime="application/zip",
        help="Inclui o CSV e um JSON com fonte, data de referência e indicadores da seleção.",
    )
    signature = map_signature(df)
    is_current = st.session_state.get("geojson_signature") == signature
    if c2.button("Preparar GeoJSON para download", key="prepare_geojson"):
        with st.spinner("Gerando arquivo GeoJSON..."):
            st.session_state["geojson_download"] = serialize_geojson_export(df)
            st.session_state["geojson_signature"] = signature
        is_current = True
    if is_current:
        c2.download_button(
            "⬇️ Baixar trechos filtrados (GeoJSON)",
            st.session_state["geojson_download"],
            file_name="concessoes_filtradas.geojson",
            mime="application/geo+json",
        )
    else:
        c2.caption("A geração do GeoJSON é feita somente quando solicitada.")


def tab_dicionario():
    try:
        dic = load_dicionario()
    except (FileNotFoundError, PermissionError, OSError) as error:
        st.error(str(error))
        return
    st.markdown("Dicionário de dados da base de concessões rodoviárias.")
    st.dataframe(dic, width="stretch", hide_index=True)


def clear_filter_keys(keys: list[str]) -> None:
    """Limpa escolhas dependentes quando um filtro anterior é alterado."""
    for key in keys:
        st.session_state.pop(key, None)


def remove_active_filter(key: str, value) -> None:
    """Remove uma seleção individual acionada na faixa de filtros ativos."""
    if key == "f_search":
        st.session_state[key] = ""
        return
    selected = st.session_state.get(key, [])
    if not isinstance(selected, (list, tuple, set)):
        selected = [selected]
    st.session_state[key] = [item for item in selected if item != value]


def prune_filter_selection(key: str, options: list) -> None:
    """Mantém somente seleções ainda disponíveis após filtros anteriores."""
    if key not in st.session_state:
        return
    selected = st.session_state[key]
    if not isinstance(selected, (list, tuple, set)):
        selected = [selected]
    valid = set(options)
    st.session_state[key] = [value for value in selected if value in valid]


def clear_all_filters() -> None:
    """Limpa o estado dos widgets e os parâmetros do link compartilhado."""
    for key in (
        "f_uf",
        "f_br",
        "f_fase",
        "f_status",
        "f_concessao",
        "f_empresa",
        "f_ano",
    ):
        st.session_state[key] = []
    st.session_state["f_search"] = ""
    st.query_params.clear()


def query_default(key: str, parameter: str, options: list, cast=str) -> list | None:
    """Lê seleções iniciais da URL sem sobrescrever o estado da sessão."""
    if key in st.session_state or st.session_state.get("_filters_initialized"):
        return None
    raw = st.query_params.get(parameter)
    if raw is None:
        return None
    if raw == "":
        return []
    valid = set(options)
    values = []
    try:
        decoded = json.loads(str(raw))
        requested = decoded if isinstance(decoded, list) else [decoded]
    except json.JSONDecodeError:
        requested = str(raw).split(",")
    for item in requested:
        try:
            value = cast(item)
        except (TypeError, ValueError):
            continue
        if value in valid:
            values.append(value)
    return values


def default_status_selection(options: list, requested: list | None) -> list:
    """Usa concessão ativa como padrão somente quando a URL não escolheu status."""
    if requested is not None:
        return requested
    return ["Concessão ativa"] if "Concessão ativa" in options else []


def publish_filter_query(
    ufs, brs, fases, statuses, concessions, empresas, anos, search
) -> None:
    """Atualiza a URL com os filtros para permitir compartilhamento da visão."""
    values = {
        "uf": ufs,
        "br": brs,
        "fase": fases,
        "status": statuses,
        "concessao": concessions,
        "empresa": empresas,
        "ano": anos,
    }
    params = {
        key: json.dumps(list(selected), ensure_ascii=False, separators=(",", ":"))
        for key, selected in values.items()
        if selected
    }
    params["status"] = json.dumps(
        list(statuses), ensure_ascii=False, separators=(",", ":")
    )
    if search.strip():
        params["busca"] = search.strip()
    if st.session_state.get("active_view"):
        params["visao"] = st.session_state["active_view"]
    st.query_params.clear()
    st.query_params.update(params)


def available_filter_options(df, column: str, order=None) -> list:
    """Retorna opções presentes no recorte atual, respeitando a ordem preferida."""
    present = set(df[column].dropna().unique())
    if order is not None:
        return [value for value in order if value in present]
    return sorted(present)


def sidebar_filters(df):
    st.sidebar.header("🛣️ Filtros")
    search_default = "" if "f_search" in st.session_state else str(st.query_params.get("busca", ""))
    search = st.sidebar.text_input(
        "🔎 Buscar (BR, trecho, local, código)",
        value=search_default,
        key="f_search",
        on_change=clear_filter_keys,
        args=(["f_uf", "f_br", "f_status", "f_fase", "f_concessao", "f_empresa", "f_ano"],),
    )
    after_search = apply_filters(df, search_text=search.strip() or None)

    with st.sidebar.expander("Localização", expanded=True):
        uf_options = available_filter_options(after_search, "sg_uf_concessoes")
        prune_filter_selection("f_uf", uf_options)
        ufs = st.multiselect(
            "UF da concessão",
            uf_options,
            default=query_default("f_uf", "uf", uf_options),
            placeholder="Todas as UFs de concessão",
            key="f_uf",
            on_change=clear_filter_keys,
            args=(["f_br", "f_status", "f_fase", "f_concessao", "f_empresa", "f_ano"],),
        )
        after_uf = apply_filters(after_search, ufs=ufs)
        br_options = sorted({str(value) for value in after_uf["vl_br"].dropna().unique()})
        prune_filter_selection("f_br", br_options)
        brs = st.multiselect(
            "Rodovias (BR)",
            br_options,
            default=query_default("f_br", "br", br_options),
            placeholder="Todas as BRs",
            key="f_br",
            on_change=clear_filter_keys,
            args=(["f_status", "f_fase", "f_concessao", "f_empresa", "f_ano"],),
        )
    after_location = apply_filters(after_uf, brs=brs)

    with st.sidebar.expander("Situação", expanded=True):
        status_options = available_filter_options(after_location, "status", STATUS_ORDER)
        prune_filter_selection("f_status", status_options)
        status_default = (
            st.session_state["f_status"]
            if "f_status" in st.session_state
            else default_status_selection(
                status_options, query_default("f_status", "status", status_options)
            )
        )
        statuses = st.multiselect(
            "Status",
            status_options,
            default=status_default,
            placeholder="Todos os status",
            key="f_status",
            on_change=clear_filter_keys,
            args=(["f_fase", "f_concessao", "f_empresa", "f_ano"],),
        )
        after_status = apply_filters(after_location, statuses=statuses)
        fase_options = available_filter_options(after_status, "fase_rotulo", FASE_COLORS)
        prune_filter_selection("f_fase", fase_options)
        fases = st.multiselect(
            "Fase",
            fase_options,
            default=query_default("f_fase", "fase", fase_options),
            placeholder="Todas as fases",
            key="f_fase",
            on_change=clear_filter_keys,
            args=(["f_concessao", "f_empresa", "f_ano"],),
        )
    after_situacao = apply_filters(after_status, fases=fases)

    with st.sidebar.expander("Concessão", expanded=False):
        concession_options = available_filter_options(after_situacao, "nm_fantasia")
        prune_filter_selection("f_concessao", concession_options)
        concessions = st.multiselect(
            "Concessionária",
            concession_options,
            default=query_default("f_concessao", "concessao", concession_options),
            placeholder="Todas",
            key="f_concessao",
            on_change=clear_filter_keys,
            args=(["f_empresa", "f_ano"],),
        )
        after_concessao = apply_filters(after_situacao, concessions=concessions)
        company_options = available_filter_options(after_concessao, "nm_empresa")
        prune_filter_selection("f_empresa", company_options)
        empresas = st.multiselect(
            "Empresa (razão social)",
            company_options,
            default=query_default("f_empresa", "empresa", company_options),
            placeholder="Todas",
            key="f_empresa",
            on_change=clear_filter_keys,
            args=(["f_ano"],),
        )
    after_empresa = apply_filters(after_concessao, empresas=empresas)

    with st.sidebar.expander("Vencimento", expanded=False):
        year_options = sorted(
            after_empresa["previsao_dt_fim"].dropna().dt.year.astype(int).unique().tolist()
        )
        prune_filter_selection("f_ano", year_options)
        anos = st.multiselect(
            "Ano da previsão do fim da concessão",
            year_options,
            default=query_default("f_ano", "ano", year_options, int),
            placeholder="Todos",
            key="f_ano",
        )

    if st.sidebar.button("🔗 Gerar link desta seleção", width="stretch"):
        publish_filter_query(
            ufs, brs, fases, statuses, concessions, empresas, anos, search
        )
        st.sidebar.success("A URL foi atualizada e já pode ser copiada.")
    st.sidebar.button(
        "Limpar filtros",
        key="clear_sidebar_filters",
        width="stretch",
        on_click=clear_all_filters,
    )
    st.session_state["_filters_initialized"] = True
    return ufs, brs, fases, statuses, concessions, empresas, anos, search


def main():
    apply_visual_theme()
    try:
        data = load_data()
    except (FileNotFoundError, ValueError, OSError) as error:
        st.error(f"Não foi possível carregar a base de concessões: {error}")
        st.stop()

    st.title("🛣️ Mapa de Concessões Rodoviárias Federais")
    st.caption(
        f"COLEP — concessionárias de rodovias federais no Brasil. "
        f"Referência: {data_reference_date()}."
    )

    basemap_key = st.sidebar.selectbox(
        "Mapa-base",
        list(BASEMAPS),
        help="OpenStreetMap usa tiles remotos; a opção sem mapa-base não faz essa requisição.",
    )
    ufs, brs, fases, statuses, concessions, empresas, anos, search = sidebar_filters(data)

    filtered = apply_filters(
        data,
        ufs,
        brs,
        fases,
        statuses,
        concessions,
        search_text=search.strip() or None,
        anos_venc=anos,
        empresas=empresas,
    )

    views = ["Mapa", "Estatísticas", "Dados", "Conceitos", "Dicionário"]
    requested_view = str(st.query_params.get("visao", views[0]))
    default_view = requested_view if requested_view in views else views[0]
    view = st.segmented_control(
        "Seção do painel",
        views,
        default=default_view,
        key="active_view",
        label_visibility="collapsed",
        width="stretch",
    )

    render_filter_summary(
        ufs, brs, fases, statuses, concessions, empresas, anos, search, len(filtered),
    )
    if view == "Mapa":
        tab_mapa(filtered, basemap_key)
        kpis(filtered)
    elif view == "Estatísticas":
        kpis(filtered)
        tab_estatisticas(filtered)
    elif view == "Dados":
        kpis(filtered)
        tab_dados(filtered)
    elif view == "Conceitos":
        kpis(filtered)
        tab_conceitos()
    elif view == "Dicionário":
        kpis(filtered)
        tab_dicionario()


if __name__ == "__main__":
    main()
