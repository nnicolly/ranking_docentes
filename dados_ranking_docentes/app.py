"""
ETAPA 4 - Sistema web do Ranking de Docentes da UFRN (Streamlit).

Rodar:  python -m streamlit run app.py
Lê o banco ranking_docentes.db (gerado por 04_banco.py).
"""
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

BASE = Path(__file__).parent
DB = BASE / "ranking_docentes.db"

PESOS = {"Ensino": 0.40, "Pesquisa": 0.35, "Extensão": 0.25}
COL_PERCENTIL = {"Ensino": "p_ensino", "Pesquisa": "p_pesquisa", "Extensão": "p_extensao"}
COL_BRUTO = {"Ensino": "ch_ensino", "Pesquisa": "n_projetos_pesquisa", "Extensão": "n_acoes_extensao"}
UNID_BRUTO = {"Ensino": "horas em turmas", "Pesquisa": "projetos com IC", "Extensão": "ações coordenadas"}

# Paleta (skill dataviz): 3 primeiros slots categóricos = únicos validados em todos os pares
COR_DIM = {"Ensino": "#257de0", "Pesquisa": "#f47230", "Extensão": "#00b894"}
COR_REF = "#8a8a8a"  # referência neutra (média do centro)
# Rampa ordinal de um só tom (azul 250 -> 650) para 1..5 estrelas
COR_ESTRELAS = {1: "#84b9f3", 2: "#519ced", 3: "#257de0", 4: "#1b64be", 5: "#0f4a96"}

st.set_page_config(page_title="Ranking de Docentes UFRN", page_icon="🎓", layout="wide")


@st.cache_data
def carregar() -> pd.DataFrame:
    if not DB.exists():
        st.error("Banco não encontrado. Rode antes: 01_coleta.py, 02_limpeza.py, 03_score.py e 04_banco.py")
        st.stop()
    with sqlite3.connect(DB) as con:
        df = pd.read_sql("SELECT * FROM vw_ranking", con)
    df["estrelas_txt"] = df.estrelas.map(lambda n: "★" * n + "☆" * (5 - n))
    return df


def layout_base(fig: go.Figure, altura: int = 420) -> go.Figure:
    fig.update_layout(
        height=altura, margin=dict(l=10, r=10, t=40, b=10),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        hoverlabel=dict(bgcolor="white"), bargap=0.25,
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.15)", zeroline=False)
    return fig


df = carregar()

st.sidebar.title("🎓 Ranking de Docentes")
st.sidebar.caption("UFRN · dados abertos · 2021–2025")
pagina = st.sidebar.radio(
    "Página", ["Ranking geral", "Buscar docente", "Gráficos por centro", "Metodologia"]
)


# ============================================================================ RANKING
if pagina == "Ranking geral":
    st.title("Ranking geral")
    st.caption("Score = 0,40 × Ensino + 0,35 × Pesquisa + 0,25 × Extensão — "
               "cada nota é o percentil (0–100) do docente dentro do seu centro.")

    c1, c2, c3, c4 = st.columns(4)
    centros = sorted(df.centro.unique())
    sel_centros = c1.multiselect("Centro", centros, placeholder="Todos")
    base_dep = df[df.centro.isin(sel_centros)] if sel_centros else df
    sel_deps = c2.multiselect("Departamento", sorted(base_dep.departamento.unique()), placeholder="Todos")
    dimensao = c3.selectbox("Ordenar por dimensão", ["Score final", "Ensino", "Pesquisa", "Extensão"])
    sel_estrelas = c4.multiselect("Estrelas", [5, 4, 3, 2, 1], default=[5, 4, 3, 2, 1],
                                  format_func=lambda n: "★" * n)

    f = base_dep
    if sel_deps:
        f = f[f.departamento.isin(sel_deps)]
    f = f[f.estrelas.isin(sel_estrelas)]
    col_ordem = "score" if dimensao == "Score final" else COL_PERCENTIL[dimensao]
    f = f.sort_values([col_ordem, "score"], ascending=False).reset_index(drop=True)
    f.insert(0, "posição", range(1, len(f) + 1))

    m1, m2, m3 = st.columns(3)
    m1.metric("Docentes no filtro", f"{len(f):,}".replace(",", "."))
    m2.metric("Score médio", f"{f.score.mean():.1f}" if len(f) else "–")
    m3.metric("Com 5 estrelas", int((f.estrelas == 5).sum()))

    st.dataframe(
        f[["posição", "nome", "departamento", "centro", "score", "estrelas_txt",
           "p_ensino", "p_pesquisa", "p_extensao", "ch_ensino", "n_projetos_pesquisa",
           "n_acoes_extensao"]],
        hide_index=True, width="stretch", height=560,
        column_config={
            "posição": st.column_config.NumberColumn("#", width="small"),
            "nome": "Docente", "departamento": "Departamento", "centro": "Centro",
            "score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.1f"),
            "estrelas_txt": "Estrelas",
            "p_ensino": st.column_config.NumberColumn("Ensino (pct)", format="%.0f"),
            "p_pesquisa": st.column_config.NumberColumn("Pesquisa (pct)", format="%.0f"),
            "p_extensao": st.column_config.NumberColumn("Extensão (pct)", format="%.0f"),
            "ch_ensino": st.column_config.NumberColumn("Horas em turmas"),
            "n_projetos_pesquisa": st.column_config.NumberColumn("Projetos c/ IC"),
            "n_acoes_extensao": st.column_config.NumberColumn("Ações de extensão"),
        },
    )
    st.download_button("Baixar CSV do filtro", f.to_csv(index=False).encode("utf-8"),
                       "ranking_filtrado.csv", "text/csv")


# ============================================================================ DOCENTE
elif pagina == "Buscar docente":
    st.title("Buscar docente")
    rotulos = (df.nome + " — " + df.centro).tolist()
    escolha = st.selectbox("Digite o nome do docente", rotulos, index=None,
                           placeholder="Comece a digitar um nome…")
    if escolha is None:
        st.info("Selecione um docente para ver as notas e o gráfico radar.")
        st.stop()

    d = df.iloc[rotulos.index(escolha)]
    colegas = df[df.centro == d.centro]

    st.subheader(d.nome)
    st.markdown(f"**{d.departamento}** · {d.nome_centro} ({d.centro})")

    m = st.columns(4)
    m[0].metric("Score", f"{d.score:.1f}")
    m[1].metric("Estrelas", d.estrelas_txt)
    m[2].metric("Posição no centro", f"{d.posicao_centro}º de {len(colegas)}")
    m[3].metric("Posição na UFRN", f"{d.posicao_geral}º de {len(df)}")
    if d.grupo_comparacao == "UFRN (geral)":
        st.warning("Este centro tem menos de 10 docentes ativos; os percentis foram "
                   "calculados em comparação com toda a UFRN.")

    esq, dir_ = st.columns([3, 2])
    dims = list(PESOS)
    valores = [d[COL_PERCENTIL[k]] for k in dims]
    medias = [colegas[COL_PERCENTIL[k]].mean() for k in dims]
    radar = go.Figure()
    radar.add_trace(go.Scatterpolar(
        r=medias + medias[:1], theta=dims + dims[:1], name=f"Média do {d.centro}",
        line=dict(color=COR_REF, width=2, dash="dot"), fill="none",
        hovertemplate="%{theta}: %{r:.1f}<extra>Média do centro</extra>"))
    radar.add_trace(go.Scatterpolar(
        r=valores + valores[:1], theta=dims + dims[:1], name="Docente",
        line=dict(color=COR_DIM["Ensino"], width=2), fill="toself",
        fillcolor="rgba(37,125,224,0.18)", marker=dict(size=8),
        hovertemplate="%{theta}: %{r:.1f}<extra>Docente</extra>"))
    radar.update_layout(polar=dict(radialaxis=dict(range=[0, 100], tickvals=[20, 40, 60, 80, 100],
                                                   gridcolor="rgba(128,128,128,0.25)"),
                                   angularaxis=dict(gridcolor="rgba(128,128,128,0.25)"),
                                   bgcolor="rgba(0,0,0,0)"))
    esq.plotly_chart(layout_base(radar, 440), width="stretch")

    tabela = pd.DataFrame({
        "Dimensão": dims,
        "Peso": [f"{PESOS[k]:.0%}" for k in dims],
        "Atividade (2021–2025)": [f"{int(d[COL_BRUTO[k]]):,} {UNID_BRUTO[k]}".replace(",", ".") for k in dims],
        "Mediana do centro": [f"{colegas[COL_BRUTO[k]].median():,.0f}".replace(",", ".") for k in dims],
        "Percentil no centro": [f"{v:.1f}" for v in valores],
        "Contribuição ao score": [f"{PESOS[k] * v:.1f}" for k, v in zip(dims, valores)],
    })
    dir_.markdown("##### Como o score foi formado")
    dir_.dataframe(tabela, hide_index=True, width="stretch")
    dir_.caption(f"Também registrado: {int(d.n_turmas)} turmas e {int(d.n_orientacoes_ic)} "
                 f"orientações de Iniciação Científica no período.")


# ============================================================================ CENTROS
elif pagina == "Gráficos por centro":
    st.title("Gráficos por centro")
    centros_ok = df[df.grupo_comparacao != "UFRN (geral)"]
    resumo = (centros_ok.groupby("centro")
              .agg(docentes=("siape", "size"), score_medio=("score", "mean"),
                   **{f"med_{k}": (COL_BRUTO[k], "median") for k in PESOS})
              .reset_index().sort_values("docentes"))

    st.markdown("##### Quantos docentes ativos cada centro tem")
    fig = px.bar(resumo, x="docentes", y="centro", orientation="h",
                 color_discrete_sequence=[COR_DIM["Ensino"]],
                 labels={"docentes": "Docentes ativos", "centro": ""})
    fig.update_traces(marker_cornerradius=4, hovertemplate="%{y}: %{x} docentes<extra></extra>")
    st.plotly_chart(layout_base(fig, 560), width="stretch")

    st.markdown("##### Distribuição de estrelas em cada centro")
    st.caption("Como as notas são percentis dentro do centro, todo centro tem uma distribuição "
               "parecida — é isso que torna justa a comparação entre áreas diferentes.")
    dist = (centros_ok.groupby(["centro", "estrelas"]).size()
            .groupby(level=0).transform(lambda s: s / s.sum() * 100)
            .rename("pct").reset_index())
    dist["Estrelas"] = dist.estrelas.map(lambda n: "★" * n)
    fig = px.bar(dist, x="pct", y="centro", color="Estrelas", orientation="h",
                 category_orders={"Estrelas": ["★" * n for n in range(1, 6)],
                                  "centro": resumo.centro.tolist()[::-1]},
                 color_discrete_map={"★" * n: c for n, c in COR_ESTRELAS.items()},
                 labels={"pct": "% dos docentes do centro", "centro": ""})
    fig.update_traces(marker_line_color="white", marker_line_width=2,
                      hovertemplate="%{y} · %{fullData.name}: %{x:.1f}%<extra></extra>")
    fig.update_layout(barmode="stack", xaxis_range=[0, 100])
    st.plotly_chart(layout_base(fig, 600), width="stretch")

    st.markdown("##### Atividade típica (mediana por docente, 2021–2025)")
    st.caption("Cada dimensão tem sua própria escala, por isso são três gráficos separados. "
               "As diferenças entre centros mostram por que a nota é calculada dentro de cada centro.")
    cols = st.columns(3)
    for col, k in zip(cols, PESOS):
        r = resumo.sort_values(f"med_{k}")
        fig = px.bar(r, x=f"med_{k}", y="centro", orientation="h",
                     color_discrete_sequence=[COR_DIM[k]],
                     labels={f"med_{k}": UNID_BRUTO[k], "centro": ""}, title=k)
        fig.update_traces(marker_cornerradius=4,
                          hovertemplate="%{y}: %{x:.0f} " + UNID_BRUTO[k] + "<extra></extra>")
        col.plotly_chart(layout_base(fig, 600), width="stretch")

    with st.expander("Ver tabela"):
        st.dataframe(resumo.sort_values("docentes", ascending=False).rename(columns={
            "centro": "Centro", "docentes": "Docentes", "score_medio": "Score médio",
            "med_Ensino": "Mediana horas em turmas", "med_Pesquisa": "Mediana projetos c/ IC",
            "med_Extensão": "Mediana ações de extensão"}).round(1),
            hide_index=True, width="stretch")
    pequenos = sorted(df.loc[df.grupo_comparacao == "UFRN (geral)", "centro"].unique())
    if pequenos:
        st.caption(f"Fora dos gráficos (menos de 10 docentes ativos): {', '.join(pequenos)}.")


# ============================================================================ METODOLOGIA
else:
    st.title("Metodologia")
    st.markdown("""
### O que o ranking mede
A atuação de cada docente ativo da UFRN entre **2021 e 2025** nas três atividades-fim da
universidade, usando só dados abertos do portal [dados.ufrn.br](https://dados.ufrn.br).

| Dimensão | Indicador | Base de dados | Como liga ao docente |
|---|---|---|---|
| **Ensino** | Horas dedicadas em turmas (graduação, técnico, especialização, mestrado/doutorado) | Turmas | SIAPE |
| **Pesquisa** | Nº de projetos de pesquisa com orientação de Iniciação Científica | Bolsistas de Iniciação Científica | Nome do orientador |
| **Extensão** | Nº de ações de extensão coordenadas (projetos, cursos, eventos, programas…) | Atividades de Extensão | Nome do coordenador |

### Fórmula
1. **Percentil dentro do centro.** Para cada indicador, a nota do docente é a porcentagem
   de colegas do **mesmo centro acadêmico** que tiveram valor menor (0 a 100). Quem tem o
   maior valor do centro tira 100; quem não tem nenhuma atividade registrada tira 0.
   Assim, um professor de Medicina é comparado com colegas da Saúde, e não com
   professores de Matemática, que têm rotinas bem diferentes.
2. **Score final (0–100):**
""")
    st.latex(r"\text{Score} = 0{,}40 \times \text{Ensino} + 0{,}35 \times \text{Pesquisa} + 0{,}25 \times \text{Extensão}")
    st.markdown("""
3. **Estrelas:** 80–100 = ★★★★★ · 60–79 = ★★★★ · 40–59 = ★★★ · 20–39 = ★★ · 0–19 = ★

### Por que esses pesos
- **Ensino — 40%.** É a atividade comum a todos os docentes e a finalidade principal da
  universidade.
- **Pesquisa — 35%.** Produz conhecimento e forma novos pesquisadores, e é uma atividade
  bem registrada nos dados.
- **Extensão — 25%.** Completa o tripé ensino-pesquisa-extensão previsto no art. 207 da
  Constituição. Tem peso menor porque nem todo docente atua nela, e um peso alto
  puniria áreas onde ela é menos comum.

### Limitações importantes
- O ranking mede **quantidade de atividade registrada**, não qualidade.
- **Pesquisa** só enxerga projetos que tiveram aluno de Iniciação Científica: a base de
  Projetos de Pesquisa do portal não informa o coordenador em 99,7% dos registros e
  quase não tem projetos depois de 2019. Publicações não estão nos dados abertos.
- **Pesquisa e Extensão** são ligadas pelo **nome**; cerca de 8% e 17% dos registros
  não casaram com docentes ativos (técnicos, aposentados, substitutos, grafias diferentes).
- O semestre **2024.1** não está disponível: o arquivo publicado com esse nome repete 2024.2.
- Docentes que entraram recentemente, ou estiveram afastados (licença, pós-doutorado,
  cargo de gestão), tendem a ter notas menores.
- Centros com menos de 10 docentes ativos (STI, SEDIS, IIF) são comparados com a UFRN inteira.

O documento completo está em `METODOLOGIA.md`.
""")
