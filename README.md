# Mapa de Concessões Rodoviárias Federais

[![Quality checks](https://github.com/wallasba/mapa-concessoes-rodoviarias/actions/workflows/quality.yml/badge.svg)](https://github.com/wallasba/mapa-concessoes-rodoviarias/actions/workflows/quality.yml)

Painel Streamlit para exploração da base georreferenciada de concessões rodoviárias federais associada ao SNV.

## Funcionalidades

- mapa Folium com OpenStreetMap opcional;
- seleção de múltiplas feições coincidentes no mesmo ponto;
- filtros em cascata por UF contratual, BR, fase, status e concessão;
- indicadores com distinção entre extensão dos registros SNV e extensão contratual;
- estatísticas, tabela, dicionário, histórico e painel de qualidade dos dados;
- exportação ZIP com CSV e metadados, GeoJSON com metadados e mapa HTML portátil;
- filtros compartilháveis pela URL;
- execução automatizada de testes no GitHub Actions.

## Métricas de extensão

- **Extensão SNV:** soma de `vl_extensa` nos registros filtrados.
- **Extensão contratual:** soma de `vl_extensao_km` uma única vez por `id_concessao`.

Essa separação evita multiplicar a extensão total de uma concessão pela quantidade de feições do SNV vinculadas ao contrato.

## Execução local

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Acesse `http://localhost:8501`.

## Testes

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

## Dependências externas do mapa

O raster OpenStreetMap necessita de acesso à internet, mas não exige chave de API. A opção **Sem mapa-base (mais leve)** elimina a requisição de tiles. O download **Mapa portátil (HTML)** é vetorial e não depende de raster, CDN ou acesso externo depois de gerado.

## Dados

Os arquivos de origem ficam em `dados/`. A data de referência é extraída automaticamente do nome do GeoPackage e incluída no painel e nos arquivos exportados.
