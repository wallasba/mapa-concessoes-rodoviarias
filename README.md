# Mapa de Concessões Rodoviárias Federais

[![Quality checks](https://github.com/wallasba/mapa-concessoes-rodoviarias/actions/workflows/quality.yml/badge.svg)](https://github.com/wallasba/mapa-concessoes-rodoviarias/actions/workflows/quality.yml)

Painel Streamlit para exploração da base georreferenciada de concessões rodoviárias federais associada ao SNV.

## Funcionalidades

- mapa Folium com OpenStreetMap opcional;
- seleção de múltiplas feições coincidentes no mesmo ponto;
- filtros em cascata por UF contratual, BR, fase, status e concessão;
- indicadores e estatísticas de extensão calculados pela união das geometrias SNV;
- tabela de dados independente da planilha, aba de conceitos em linguagem simples e dicionário técnico dos campos;
- exportação ZIP com CSV e metadados, GeoJSON com metadados e mapa HTML portátil;
- filtros compartilháveis pela URL;
- execução automatizada de testes no GitHub Actions.

## Métricas de extensão

- **Extensão geométrica SNV:** comprimento geodésico da união das geometrias filtradas; trechos coincidentes ou parcialmente sobrepostos contam uma única vez.

Nos gráficos por categoria, a união é calculada dentro de cada grupo; por isso, categorias distintas podem compartilhar trechos e seus valores não são necessariamente aditivos.

O dashboard usa tema escuro por padrão. A tabela e os arquivos CSV/GeoJSON usam o esquema local e não precisam abrir a planilha mensal; o XLSX é consultado somente pela aba **Dicionário**.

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

O raster OpenStreetMap necessita de acesso à internet, mas não exige chave de API. A opção **Sem mapa-base (mais leve)** elimina a requisição de tiles no painel. O download **Mapa com OpenStreetMap (ZIP)** inclui o HTML e um inicializador local; extraia o ZIP e execute `abrir_mapa.bat` para abrir via HTTP local e permitir o carregamento dos tiles. É necessário ter Python 3 e acesso à internet. O **Mapa vetorial offline (HTML)** é autocontido e não inclui raster ou mapa-base.

## Dados

Os arquivos de origem ficam em `dados/`. A data de referência é extraída automaticamente do nome do GeoPackage e incluída no painel e nos arquivos exportados.
