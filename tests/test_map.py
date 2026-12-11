import json
from contextlib import nullcontext
from io import BytesIO
from types import SimpleNamespace
from zipfile import ZipFile

import pandas as pd

import app
import data_loader
from app import (
    FASE_EXPLANATIONS,
    LEILAO_EXPLANATIONS,
    STATUS_EXPLANATIONS,
    build_map_html,
    default_status_selection,
    export_metadata,
    map_geojson,
    map_needs_refresh,
    publish_filter_query,
    query_default,
    render_filter_summary,
    serialize_csv_package,
    valid_map_rows,
)
from test_data_loader import sample_data


def test_map_html_contains_leaflet_and_overlap_selector():
    data = sample_data()
    data["ds_referencias"] = ["Referência <A&B>", None, "Fonte C"]
    data["ds_referencias_url"] = ["https://example.com/ref-a", None, "javascript:alert(1)"]
    data["geometry_mapa"] = data.geometry
    html = build_map_html(valid_map_rows(data), "Sem mapa-base (mais leve)")
    assert "leaflet" in html.casefold()
    assert "indexedLayers" in html
    assert "map.on(\"click\", showFeatures)" in html
    assert "L.Tooltip" not in html
    assert "bindTooltip" not in html
    assert "GeoJsonTooltip" not in html
    assert "Previsão do fim da concessão" in html
    assert "ds_referencias" in html
    assert "Referências" in html
    assert "escapeHtml(properties[field])" in html
    assert "new URL(properties.ds_referencias_url)" in html
    assert 'target="_blank" rel="noopener noreferrer"' in html
    assert 'class="reference-link"' in html
    assert 'link.addEventListener("click", clickEvent => clickEvent.stopPropagation())' in html
    assert '["http:", "https:"]' in html


def test_map_html_uses_only_geojson_fields_for_new_schema_tooltip_and_popup():
    data = sample_data()
    data["dt_fim_original_previsto"] = pd.to_datetime(["2030-01-01"] * 3)
    data["dt_fim_aditivo_previsto"] = pd.to_datetime([None, "2032-01-01", None])
    data["previsao_dt_fim"] = data["dt_fim_aditivo_previsto"].combine_first(
        data["dt_fim_original_previsto"]
    )
    data["dt_assinatura_aditivo"] = pd.to_datetime([None, "2021-01-01", None])
    data["dt_inicio_aditivo"] = pd.to_datetime([None, "2022-01-01", None])
    data["dt_leilao"] = pd.to_datetime([None, None, "2025-01-01"])
    data["geometry_mapa"] = data.geometry

    html = build_map_html(valid_map_rows(data), "Sem mapa-base (mais leve)")

    assert '"dt_fim_original_previsto"' in html
    assert '"dt_fim_aditivo_previsto"' in html
    assert '"previsao_dt_fim"' not in html


def test_map_geojson_uses_only_expected_properties():
    data = sample_data()
    data["ds_referencias"] = ["Referência <A&B>", None, "Fonte C"]
    data["ds_referencias_url"] = ["https://example.com/ref-a", None, "https://example.com/ref-c"]
    data["geometry_mapa"] = data.geometry
    payload = map_geojson(data)
    assert len(payload["features"]) == 3
    assert "pesquisa" not in payload["features"][0]["properties"]
    assert "vl_extensao_km" not in payload["features"][0]["properties"]
    assert payload["features"][0]["properties"]["ds_referencias"] == "Referência <A&B>"
    assert payload["features"][1]["properties"]["ds_referencias"] is None
    assert payload["features"][0]["properties"]["ds_referencias_url"] == "https://example.com/ref-a"


def test_map_geojson_formats_all_seven_dates_for_the_new_schema():
    data = sample_data().drop(columns="previsao_dt_fim")
    data["dt_assinatura"] = pd.to_datetime(["2019-01-02"] * 3)
    data["dt_assinatura_aditivo"] = pd.to_datetime(["2021-02-03", None, None])
    data["dt_inicio_aditivo"] = pd.to_datetime(["2022-03-04", None, None])
    data["dt_fim_original_previsto"] = pd.to_datetime(["2030-01-01"] * 3)
    data["dt_fim_aditivo_previsto"] = pd.to_datetime(["2032-05-06", None, None])
    data["dt_leilao"] = pd.to_datetime(["2018-06-07"] * 3)
    data["geometry_mapa"] = data.geometry

    properties = map_geojson(data)["features"][0]["properties"]

    assert properties["dt_assinatura"] == "02/01/2019"
    assert properties["dt_assinatura_aditivo"] == "03/02/2021"
    assert properties["dt_inicio"] == "01/01/2020"
    assert properties["dt_inicio_aditivo"] == "04/03/2022"
    assert properties["dt_fim_original_previsto"] == "01/01/2030"
    assert properties["dt_fim_aditivo_previsto"] == "06/05/2032"
    assert properties["dt_leilao"] == "07/06/2018"
    assert "previsao_dt_fim" not in properties


def test_map_refreshes_only_when_filter_or_basemap_signature_changes():
    current = (app.MAP_RENDER_VERSION, "Sem mapa-base (mais leve)", (0, 2))

    assert not map_needs_refresh(current, current)
    assert map_needs_refresh(current, (app.MAP_RENDER_VERSION, "Sem mapa-base (mais leve)", (0,)))
    assert map_needs_refresh(current, (app.MAP_RENDER_VERSION, "OpenStreetMap (raster)", (0, 2)))
    assert map_needs_refresh(current, (app.MAP_RENDER_VERSION + 1, "Sem mapa-base (mais leve)", (0, 2)))


def test_filter_summary_renders_removable_filter_buttons_and_result_count(monkeypatch):
    rendered = {"markdown": [], "buttons": []}
    state = {"f_uf": ["DF"], "f_status": ["Concessão ativa"], "f_search": "<script>"}
    query_params = {"uf": '["DF"]', "busca": "<script>"}
    fake_streamlit = SimpleNamespace(
        session_state=state,
        query_params=query_params,
        container=lambda **_kwargs: nullcontext(),
        columns=lambda spec, **_kwargs: [nullcontext() for _ in range(spec if isinstance(spec, int) else len(spec))],
        markdown=lambda value, **_kwargs: rendered["markdown"].append(value),
        button=lambda label, **kwargs: rendered["buttons"].append((label, kwargs)) or False,
    )
    monkeypatch.setattr(app, "st", fake_streamlit)

    render_filter_summary(["DF"], [], [], ["Concessão ativa"], [], [], [], "<script>", 17)

    labels = [label for label, _kwargs in rendered["buttons"]]
    assert "UF: DF  ×" in labels
    assert "Status: Concessão ativa  ×" in labels
    assert "Busca: <script>  ×" in labels
    assert "Filtros ativos (3)" in rendered["markdown"][0]
    assert "17 trechos encontrados" in rendered["markdown"][0]
    assert not any("<script>" in value for value in rendered["markdown"])
    clear_button = next(
        kwargs
        for _label, kwargs in rendered["buttons"]
        if kwargs.get("key") == "clear_active_filters"
    )
    assert clear_button.get("on_click") is app.clear_all_filters
    assert all(
        kwargs.get("on_click") is app.remove_active_filter
        for label, kwargs in rendered["buttons"]
        if label != "Limpar tudo"
    )
    clear_button["on_click"]()
    assert state["f_uf"] == []
    assert state["f_status"] == []
    assert state["f_search"] == ""
    assert query_params == {}


def test_filter_summary_shows_neutral_empty_state(monkeypatch):
    rendered = []
    fake_streamlit = SimpleNamespace(
        container=lambda **_kwargs: nullcontext(),
        columns=lambda spec, **_kwargs: [nullcontext() for _ in range(spec if isinstance(spec, int) else len(spec))],
        markdown=lambda value, **_kwargs: rendered.append(value),
    )
    monkeypatch.setattr(app, "st", fake_streamlit)

    render_filter_summary([], [], [], [], [], [], [], "", 30)

    assert any(
        'class="filter-chip-empty">Todos os registros da base</span>' in value
        for value in rendered
    )


def test_removing_active_filter_preserves_other_values_and_prunes_invalid_options(monkeypatch):
    state = {"f_uf": ["DF", "GO"], "f_br": ["010", "020"]}
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state=state))

    app.remove_active_filter("f_uf", "DF")
    app.prune_filter_selection("f_br", ["020"])
    app.remove_active_filter("f_search", "trecho")

    assert state["f_uf"] == ["GO"]
    assert state["f_br"] == ["020"]
    assert state["f_search"] == ""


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
    from data_loader import FASE_COLORS, LEILAO_COLORS, STATUS_ORDER

    assert set(FASE_COLORS) == set(FASE_EXPLANATIONS)
    assert all(len(text) > 20 for text in FASE_EXPLANATIONS.values())
    assert set(STATUS_ORDER) == set(STATUS_EXPLANATIONS)
    assert set(LEILAO_COLORS) == set(LEILAO_EXPLANATIONS)
    assert all(len(text) > 20 for text in STATUS_EXPLANATIONS.values())
    assert all(len(text) > 20 for text in LEILAO_EXPLANATIONS.values())
    assert "previsão" in STATUS_EXPLANATIONS["Encerrado"]


def test_active_status_is_default_only_when_url_has_no_status(monkeypatch):
    fake_streamlit = SimpleNamespace(session_state={}, query_params={})
    monkeypatch.setattr(app, "st", fake_streamlit)
    options = ["Concessão ativa", "Encerrado"]

    requested = query_default("f_status", "status", options)
    assert requested is None
    assert default_status_selection(options, requested) == ["Concessão ativa"]
    assert default_status_selection(options, ["Encerrado"]) == ["Encerrado"]
    assert default_status_selection(options, []) == []
    assert default_status_selection(["Em processo"], None) == []

    fake_streamlit.query_params["status"] = '["Encerrado"]'
    requested = query_default("f_status", "status", options)
    assert default_status_selection(options, requested) == ["Encerrado"]
    fake_streamlit.query_params["status"] = "[]"
    requested = query_default("f_status", "status", options)
    assert default_status_selection(options, requested) == []


def test_shared_link_preserves_empty_status_selection(monkeypatch):
    fake_streamlit = SimpleNamespace(
        session_state={"active_view": "Mapa"}, query_params={"old": "value"}
    )
    monkeypatch.setattr(app, "st", fake_streamlit)

    publish_filter_query([], [], [], [], [], [], [], "")

    assert json.loads(fake_streamlit.query_params["status"]) == []
    assert fake_streamlit.query_params["visao"] == "Mapa"


def test_sidebar_filters_cascade_in_display_order(monkeypatch):
    state = {}
    query_params = {}
    rendered = []
    search_text = "001"

    class FakeSidebar:
        def header(self, *_args, **_kwargs):
            pass

        def text_input(self, _label, value="", key=None, **_kwargs):
            state[key] = search_text or value
            rendered.append((key, None))
            return state[key]

        def expander(self, *_args, **_kwargs):
            return nullcontext()

        def button(self, *_args, **_kwargs):
            return False

        def success(self, *_args, **_kwargs):
            pass

    fake_streamlit = SimpleNamespace(
        session_state=state,
        query_params=query_params,
        sidebar=FakeSidebar(),
        multiselect=lambda label, options, default=None, key=None, **_kwargs: (
            rendered.append((key, list(options)))
            or state.setdefault(key, list(default or []))
        ),
    )
    monkeypatch.setattr(app, "st", fake_streamlit)

    app.sidebar_filters(sample_data())

    labels = [key for key, _options in rendered]
    assert labels.index("f_search") < labels.index("f_uf")
    assert labels.index("f_status") < labels.index("f_fase")
    options = dict(rendered)
    assert options["f_uf"] == ["DF"]
    assert options["f_status"] == ["Concessão ativa"]
    assert options["f_fase"] == ["Concessão"]


def test_changing_status_clears_later_filter_selections(monkeypatch):
    state = {
        "f_search": "001",
        "f_status": ["Concessão ativa"],
        "f_fase": ["Concessão"],
        "f_concessao": ["A"],
        "f_empresa": ["Empresa A"],
        "f_ano": [2030],
    }
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state=state))

    app.clear_filter_keys(["f_fase", "f_concessao", "f_empresa", "f_ano"])

    assert state["f_search"] == "001"
    assert state["f_status"] == ["Concessão ativa"]
    assert not any(key in state for key in ("f_fase", "f_concessao", "f_empresa", "f_ano"))


def test_clear_all_filters_resets_search_widgets_and_shared_query(monkeypatch):
    state = {
        "f_search": "rodovia",
        "f_uf": ["DF"],
        "f_status": ["Concessão ativa"],
    }
    query_params = {"busca": "rodovia", "uf": '["DF"]'}
    monkeypatch.setattr(
        app,
        "st",
        SimpleNamespace(session_state=state, query_params=query_params),
    )

    app.clear_all_filters()

    assert state["f_search"] == ""
    for key in ("f_uf", "f_br", "f_fase", "f_status", "f_concessao", "f_empresa", "f_ano"):
        assert state[key] == []
    assert query_params == {}


def test_sidebar_clear_button_resets_filters_and_does_not_restore_defaults(monkeypatch):
    state = {
        "f_search": "",
        "f_uf": ["DF"],
        "f_br": ["010"],
        "f_status": ["Concessão ativa"],
        "f_fase": ["Concessão"],
        "f_concessao": ["A"],
        "f_empresa": ["Empresa A"],
        "f_ano": [2030],
        "_filters_initialized": True,
    }
    query_params = {"busca": "rodovia", "uf": '["DF"]'}
    sidebar_buttons = []

    class FakeSidebar:
        def header(self, *_args, **_kwargs):
            pass

        def text_input(self, _label, value="", key=None, **_kwargs):
            return state.setdefault(key, value)

        def expander(self, *_args, **_kwargs):
            return nullcontext()

        def button(self, label, **kwargs):
            sidebar_buttons.append((label, kwargs))
            return False

        def success(self, *_args, **_kwargs):
            pass

    fake_streamlit = SimpleNamespace(
        session_state=state,
        query_params=query_params,
        sidebar=FakeSidebar(),
        multiselect=lambda _label, options, default=None, key=None, **_kwargs: (
            state.setdefault(key, list(default or []))
        ),
    )
    monkeypatch.setattr(app, "st", fake_streamlit)

    app.sidebar_filters(sample_data())
    clear_button = next(kwargs for label, kwargs in sidebar_buttons if label == "Limpar filtros")
    assert clear_button.get("key") == "clear_sidebar_filters"
    assert clear_button.get("on_click") is app.clear_all_filters

    clear_button["on_click"]()
    filters = app.sidebar_filters(sample_data())

    assert filters == ([], [], [], [], [], [], [], "")
    assert all(state[key] == [] for key in (
        "f_uf", "f_br", "f_fase", "f_status", "f_concessao", "f_empresa", "f_ano"
    ))
    assert state["f_search"] == ""
    assert query_params == {}


