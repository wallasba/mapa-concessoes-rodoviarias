import json
import math
from html import escape

import folium
import geopandas as gpd
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from streamlit.components.v1 import html as st_html

from data_loader import (
    COLUMN_LABELS,
    FASE_COLORS,
    LEILAO_COLORS,
    STATUS_ORDER,
    apply_filters,
    formatted_table,
    load_data,
    load_dicionario,
    load_historico,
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
MAP_RENDER_VERSION = 3
BASEMAPS = {
    "OpenStreetMap (raster)": "OpenStreetMap",
    "Sem mapa-base (mais leve)": None,
}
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
    "vl_extensao_km",
    "dt_assinatura",
    "dt_inicio",
    "dt_fim",
]


def map_geojson(gdf_data: gpd.GeoDataFrame) -> dict:
    """Prepara apenas os atributos necessários e a geometria simplificada."""
    properties = [column for column in MAP_PROPERTIES if column in gdf_data.columns]
    map_data = gpd.GeoDataFrame(
        gdf_data[properties].copy(),
        geometry=gdf_data["geometry_mapa"],
        crs=gdf_data.crs,
    )
    map_data["vl_extensao_km"] = pd.to_numeric(
        map_data["vl_extensao_km"], errors="coerce"
    ).round(1)
    for column in ("dt_assinatura", "dt_inicio", "dt_fim"):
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
            return fields.map(field => `
                <tr><th>${escapeHtml(aliases[field] || field)}</th>
                <td>${escapeHtml(properties[field])}</td></tr>`).join("");
        }

        function showFeatures(event) {
            const point = map.latLngToContainerPoint(event.latlng);
            const hits = [];
            concessionLayer.eachLayer(layer => {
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
            L.popup({ maxWidth: 560, minWidth: 340, className: "overlap-popup" })
                .setLatLng(event.latlng)
                .setContent(`<style>
                    .overlap-popup .leaflet-popup-content { max-height: 360px; overflow-y: auto; }
                    .overlap-card { border-top: 1px solid #d1d5db; padding: 8px 0; }
                    .overlap-card:first-of-type { border-top: 0; padding-top: 0; }
                    .overlap-card h4 { margin: 0 0 6px; font-size: 14px; }
                    .overlap-card table { border-collapse: collapse; font-size: 12px; width: 100%; }
                    .overlap-card th { text-align: left; padding: 2px 8px 2px 0; vertical-align: top; white-space: nowrap; }
                    .overlap-card td { padding: 2px 0; }
                </style><strong>${title}</strong>${cards}`)
                .openOn(map);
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

    tooltip_fields = [
        field for field in (
            "vl_br",
            "nm_fantasia",
            "ds_trecho",
            "fase_rotulo",
            "dt_assinatura",
            "dt_inicio",
            "dt_fim",
        )
        if field in gdf_data.columns
    ]
    popup_fields = [field for field in MAP_PROPERTIES if field in gdf_data.columns]
    aliases = {field: COLUMN_LABELS.get(field, field) + ": " for field in popup_fields}
    geojson_layer = folium.GeoJson(
        map_geojson(gdf_data),
        name="Trechos de concessão",
        style_function=style_fn,
        tooltip=folium.GeoJsonTooltip(
            fields=tooltip_fields,
            aliases=[aliases[field] for field in tooltip_fields],
            sticky=False,
        ),
        smooth_factor=1.5,
    ).add_to(m)
    add_overlap_selector(m, geojson_layer, popup_fields, aliases)
    return m.get_root().render()


def map_signature(df: pd.DataFrame, basemap_key: str | None = None) -> tuple:
    """Identifica a seleção sem serializar a geometria completa na sessão."""
    return MAP_RENDER_VERSION, basemap_key, tuple(df.index.tolist())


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
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {PORTABLE_MAP_WIDTH} {PORTABLE_MAP_HEIGHT}" role="img" aria-label="Mapa de concessões rodoviárias">{''.join(paths)}</svg>
</body></html>'''


def serialize_geojson_export(df: gpd.GeoDataFrame) -> bytes:
    """Serializa GeoJSON apenas quando o usuário pede o download."""
    geojson_export = gpd.GeoDataFrame(
        formatted_table(df), geometry=df.geometry, crs=df.crs
    )
    for column in geojson_export.select_dtypes(include=["datetime64", "datetimetz"]):
        geojson_export[column] = geojson_export[column].dt.strftime("%Y-%m-%d")
    return geojson_export.to_json(na="null").encode("utf-8")


def legend_html(items: list, colors: dict) -> str:
    badges = "".join(
        f'<span style="display:inline-flex;align-items:center;margin-right:14px;">'
        f'<span style="width:14px;height:5px;background:{colors[c]};'
        f'border-radius:2px;margin-right:6px;display:inline-block;"></span>{c}</span>'
        for c in items
    )
    return f'<div style="font-size:12px;color:#555;padding:4px 0;">{badges}</div>'


def kpis(df):
    total_km = float(df["vl_extensao_km"].sum()) if len(df) else 0.0
    ativas = len(df[df["status"] == "Concessão ativa"])
    processo = len(df[df["status"] == "Em processo"])
    concessoes = df["id_concessao"].dropna().nunique()
    st.markdown(f"**{len(df):,} segmentos** exibidos de um total de {len(load_data()):,} na base completa.", )
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Segmentos", f"{len(df):,}")
    c2.metric("Extensão total (km)", f"{total_km:,.0f}")
    c3.metric("Concessões distintas", f"{concessoes:,}")
    c4.metric("Concessão ativa", f"{ativas:,}")
    c5.metric("Em processo", f"{processo:,}")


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
        f"para os atributos e passe o mouse para um resumo.",
    )
    signature = map_signature(map_rows, basemap_key)
    current_signature = st.session_state.get("map_signature")
    refresh = st.button("Atualizar mapa com os filtros atuais", type="primary", key="map_refresh")
    if current_signature is None or refresh:
        with st.spinner("Preparando mapa interativo..."):
            st.session_state["map_html"] = build_map_html(map_rows, basemap_key)
            st.session_state["map_signature"] = signature
        current_signature = signature
    if current_signature != signature:
        st.info("Os filtros foram alterados. Clique em “Atualizar mapa com os filtros atuais”.")
        return

    map_html = st.session_state["map_html"]
    # Não informe ``width``: a API aceita apenas pixels nesse argumento e o
    # iframe do componente ocupará automaticamente a largura disponível.
    st_html(map_html, height=MAP_HEIGHT)
    st.markdown(legend_html(fase_order, FASE_COLORS), unsafe_allow_html=True)
    leilao_present = sorted(
        {v for v in df["situacao_leilao"].dropna().unique() if v in LEILAO_COLORS},
        key=lambda v: list(LEILAO_COLORS).index(v),
    )
    if leilao_present:
        st.markdown(legend_html(leilao_present, LEILAO_COLORS), unsafe_allow_html=True)
    st.download_button(
        "⬇️ Baixar mapa portátil (HTML)",
        build_portable_map_html(map_rows).encode("utf-8"),
        file_name="mapa_concessoes_portatil.html",
        mime="text/html",
    )


def sys_fases(df):
    present = [f for f in df["fase_rotulo"].dropna().unique() if f in FASE_COLORS]
    ordered = [f for f in FASE_COLORS if f in present]
    ordered += [f for f in present if f not in ordered]
    return ordered


def tab_estatisticas(df):
    if len(df) == 0:
        st.warning("Nenhum segmento com os filtros atuais.")
        return
    c1, c2 = st.columns(2)
    with c1:
        uf_km = df.groupby("sg_uf_concessoes")["vl_extensao_km"].sum().sort_values(ascending=False)
        fig = px.bar(
            x=uf_km.index,
            y=uf_km.values,
            labels={"x": "UF da concessão", "y": "km"},
            title="Extensão total por UF",
            color=uf_km.index,
            color_discrete_sequence=px.colors.qualitative.Set2,
        )
        st.plotly_chart(fig, width="stretch")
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
        st.plotly_chart(fig2, width="stretch")

    c3, c4 = st.columns(2)
    with c3:
        top = (
            df.groupby("nm_fantasia")["vl_extensao_km"]
            .sum()
            .sort_values(ascending=True)
            .tail(15)
        )
        fig3 = px.bar(
            x=top.values,
            y=top.index,
            orientation="h",
            labels={"x": "km", "y": ""},
            title="Top 15 concessionárias por extensão",
            color_discrete_sequence=px.colors.qualitative.Bold,
        )
        st.plotly_chart(fig3, width="stretch")
    with c4:
        anos = df.dropna(subset=["dt_inicio"])["dt_inicio"].dt.year.value_counts().sort_index()
        st.plotly_chart(
            px.bar(
                x=anos.index,
                y=anos.values,
                labels={"x": "Ano", "y": "Trechos"},
                title="Início de contratos por ano",
                color_discrete_sequence=["#2ca02c"],
            ),
            width="stretch",
        )

    c5, c6 = st.columns(2)
    with c5:
        br_km = (
            df.groupby("vl_br")["vl_extensao_km"].sum().sort_values(ascending=False).head(12)
        )
        fig5 = px.bar(
            x=br_km.index,
            y=br_km.values,
            labels={"x": "BR", "y": "km"},
            title="Top 12 rodovias (BR) por extensão",
        )
        st.plotly_chart(fig5, width="stretch")
    with c6:
        status_km = (
            df.groupby("status")["vl_extensao_km"]
            .sum()
            .reindex([s for s in STATUS_ORDER if s in df["status"].unique()])
        )
        st.plotly_chart(
            px.bar(
                x=status_km.index,
                y=status_km.values,
                labels={"x": "Status", "y": "km"},
                title="Extensão por status",
                color=status_km.index,
                color_discrete_map={
                    "Concessão ativa": "#1f77b4",
                    "Em processo": "#ff7f0e",
                    "Encerrado": "#d62728",
                    "Sem informação": "#7f7f7f",
                },
            ),
            width="stretch",
        )


def tab_dados(df):
    if len(df) == 0:
        st.warning("Nenhum segmento com os filtros atuais.")
        return
    tbl = formatted_table(df)
    st.dataframe(tbl.reset_index(drop=True), width="stretch", height=520)
    c1, c2 = st.columns(2)
    c1.download_button(
        "⬇️ Baixar dados filtrados (CSV)",
        tbl.to_csv(index=False).encode("utf-8-sig"),
        file_name="concessoes_filtradas.csv",
        mime="text/csv",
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
    dic = load_dicionario()
    st.markdown("Dicionário de dados da base de concessões rodoviárias.")
    st.dataframe(dic, width="stretch", hide_index=True)


def tab_historico():
    hist = load_historico()
    st.markdown("Histórico de alterações recentes na base.")
    for _, r in hist.iterrows():
        data = r["DATA"].strftime("%d/%m/%Y") if pd.notna(r["DATA"]) else str(r["DATA"])
        with st.container(border=True):
            st.markdown(f"##### ID {r['ID']} — {data}")
            st.write(r["ALTERAÇÕES"])


def clear_filter_keys(keys: list[str]) -> None:
    """Limpa escolhas dependentes quando um filtro anterior é alterado."""
    for key in keys:
        st.session_state.pop(key, None)


def sidebar_filters(df):
    st.sidebar.header("🛣️ Filtros")
    with st.sidebar.expander("Localização", expanded=True):
        ufs = st.multiselect(
            "UF da concessão",
            sorted(df["sg_uf_concessoes"].dropna().unique()),
            placeholder="Todas as UFs de concessão",
            key="f_uf",
            on_change=clear_filter_keys,
            args=(["f_br", "f_fase", "f_status", "f_concessao", "f_empresa", "f_ano", "f_km", "f_search"],),
        )
        after_uf = apply_filters(df, ufs=ufs)
        brs = st.multiselect(
            "Rodovias (BR)",
            sorted({str(x) for x in after_uf["vl_br"].dropna().unique()}),
            placeholder="Todas as BRs",
            key="f_br",
            on_change=clear_filter_keys,
            args=(["f_fase", "f_status", "f_concessao", "f_empresa", "f_ano", "f_km", "f_search"],),
        )
    after_location = apply_filters(after_uf, brs=brs)
    with st.sidebar.expander("Situação", expanded=True):
        fases = st.multiselect(
            "Fase",
            [f for f in FASE_COLORS if f in set(after_location["fase_rotulo"].unique())],
            placeholder="Todas as fases",
            key="f_fase",
            on_change=clear_filter_keys,
            args=(["f_status", "f_concessao", "f_empresa", "f_ano", "f_km", "f_search"],),
        )
        after_fase = apply_filters(after_location, fases=fases)
        statuses = st.multiselect(
            "Status",
            [s for s in STATUS_ORDER if s in set(after_fase["status"].unique())],
            placeholder="Todos os status",
            key="f_status",
            on_change=clear_filter_keys,
            args=(["f_concessao", "f_empresa", "f_ano", "f_km", "f_search"],),
        )
    after_situacao = apply_filters(after_fase, statuses=statuses)
    with st.sidebar.expander("Concessão", expanded=False):
        concessions = st.multiselect(
            "Concessionária",
            sorted(after_situacao["nm_fantasia"].dropna().unique()),
            placeholder="Todas",
            key="f_concessao",
            on_change=clear_filter_keys,
            args=(["f_empresa", "f_ano", "f_km", "f_search"],),
        )
        after_concessao = apply_filters(after_situacao, concessions=concessions)
        empresas = st.multiselect(
            "Empresa (razão social)",
            sorted(after_concessao["nm_empresa"].dropna().unique()),
            placeholder="Todas",
            key="f_empresa",
            on_change=clear_filter_keys,
            args=(["f_ano", "f_km", "f_search"],),
        )
    after_empresa = apply_filters(after_concessao, empresas=empresas)
    with st.sidebar.expander("Vencimento", expanded=False):
        anos = st.multiselect(
            "Ano de vencimento (dt_fim)",
            sorted(after_empresa["dt_fim"].dropna().dt.year.astype(int).unique().tolist()),
            placeholder="Todos",
            key="f_ano",
        )
    max_km = int(df["vl_extensao_km"].fillna(0).max()) or 1
    km_range = st.sidebar.slider(
        "Extensão do trecho (km)", 0, max_km, (0, max_km), step=10, key="f_km"
    )
    search = st.sidebar.text_input("🔎 Buscar (BR, trecho, local, código)", key="f_search")
    if st.sidebar.button("Limpar filtros", width="stretch"):
        for key in [
            "f_uf",
            "f_br",
            "f_fase",
            "f_status",
            "f_concessao",
            "f_empresa",
            "f_ano",
            "f_km",
            "f_search",
        ]:
            st.session_state.pop(key, None)
        st.rerun()
    return ufs, brs, fases, statuses, concessions, empresas, anos, km_range, search


def main():
    data = load_data()

    st.title("🛣️ Mapa de Concessões Rodoviárias Federais")
    st.caption("Base do SNV — concessionárias de rodovias federais no Brasil.")

    basemap_key = st.sidebar.selectbox(
        "Mapa-base",
        list(BASEMAPS),
        help="OpenStreetMap usa tiles remotos; a opção sem mapa-base não faz essa requisição.",
    )
    ufs, brs, fases, statuses, concessions, empresas, anos, km_range, search = sidebar_filters(data)

    filtered = apply_filters(
        data,
        ufs,
        brs,
        fases,
        statuses,
        concessions,
        km_range,
        search.strip() or None,
        anos_venc=anos,
        empresas=empresas,
    )

    kpis(filtered)

    tab1, tab2, tab3, tab4, tab5 = st.tabs(
        ["🗺️ Mapa", "📊 Estatísticas", "📋 Dados", "📖 Dicionário de Dados", "🕓 Histórico de Alterações"]
    )

    with tab1:
        tab_mapa(filtered, basemap_key)
    with tab2:
        tab_estatisticas(filtered)
    with tab3:
        tab_dados(filtered)
    with tab4:
        tab_dicionario()
    with tab5:
        tab_historico()


if __name__ == "__main__":
    main()
