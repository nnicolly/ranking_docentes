"""
ETAPA 1b - Limpeza, ligação das bases e base curada (uma linha por docente).

Entrada : data/raw/...   (gerado por 01_coleta.py)
Saídas  : data/processed/centros.csv
          data/processed/departamentos.csv
          data/processed/docentes_curados.csv   <- uma linha por docente, contagens por dimensão
          data/processed/relatorio_ligacao.txt  <- taxas de ligação de cada base (para a metodologia)

Decisões (detalhadas em METODOLOGIA.md):
  * Docente ativo  = vínculo "Ativo Permanente" na base de docentes.
  * Janela         = 2021 a 2025 (últimos 5 anos completos publicados).
  * Ensino         = carga horária dedicada em turmas não excluídas de graduação, técnico,
                     lato e stricto sensu (ligação por SIAPE). O nº de turmas fica como
                     informação: contar turmas favorecia quem tem muitas subturmas curtas
                     (ex.: internato de Medicina, ~7 h cada).
  * Pesquisa       = nº de projetos de pesquisa distintos com orientação de Iniciação
                     Científica/Tecnológica iniciada no período (ligação por nome do orientador).
  * Extensão       = nº de ações de extensão distintas coordenadas no período, em situação
                     válida (ligação por nome do coordenador).
  * Centro         = sobe pela cadeia "unidade-mãe" a partir da lotação até achar um centro
                     ou unidade acadêmica especializada de nível mais alto.
"""
import glob
import re
import unicodedata
from pathlib import Path

import pandas as pd

BASE = Path(__file__).parent
RAW = BASE / "data" / "raw"
OUT = BASE / "data" / "processed"

ANO_INICIO, ANO_FIM = 2021, 2025
ID_UFRN = "605"  # raiz da hierarquia de unidades

# Situações de extensão que indicam ação que de fato aconteceu / foi aprovada
SITUACOES_EXTENSAO_VALIDAS = {
    "CONCLUÍDA",
    "EM EXECUÇÃO",
    "APROVADO SEM RECURSOS",
    "APROVADO COM RECURSOS",
    "PENDENTE DE RELATÓRIO",
}

log: list[str] = []


def info(msg: str) -> None:
    print(msg)
    log.append(msg)


def ler(padrao: str) -> pd.DataFrame:
    arquivos = sorted(glob.glob(str(RAW / padrao)))
    if not arquivos:
        raise FileNotFoundError(f"Nada em {padrao}. Rode 01_coleta.py antes.")
    return pd.concat(
        (pd.read_csv(a, sep=";", dtype=str, low_memory=False) for a in arquivos),
        ignore_index=True,
    )


def normalizar_nome(s) -> str | None:
    """Maiúsculas, sem acentos, sem espaços duplicados: 'José  da Silva' -> 'JOSE DA SILVA'."""
    if pd.isna(s):
        return None
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().upper() or None


def limpar(s: pd.Series) -> pd.Series:
    return s.str.strip()


# --------------------------------------------------------------------------- unidades
def mapear_centros(docentes: pd.DataFrame) -> tuple[pd.Series, pd.DataFrame]:
    unidades = ler("unidades/*.csv")
    acad = ler("unidades-academicas/*.csv")
    pesq = ler("pesquisadores/*.csv")

    # "unidade-mãe" de cada unidade (as duas bases se completam)
    pai = dict(zip(unidades.id_unidade, unidades.id_unidade_responsavel))
    pai.update(dict(zip(acad.id_unidade, acad.id_unidade_responsavel)))
    ids_acad = set(acad.id_unidade)

    def subir_ate_centro(id_unidade):
        """Sobe a cadeia; guarda a ÚLTIMA unidade acadêmica encontrada antes de chegar
        a uma unidade não acadêmica. Assim o Instituto de Química (dentro do CCET) vira
        CCET, e o NEI (dentro do Centro de Educação) vira CE."""
        achado, atual, passos = None, id_unidade, 0
        while isinstance(atual, str) and atual != ID_UFRN and passos < 20:
            if atual in ids_acad:
                achado = atual
            elif achado is not None:
                break
            atual, passos = pai.get(atual), passos + 1
        return achado

    centro = docentes.id_unidade_lotacao.map(subir_ate_centro)

    # Complemento: 830 lotações não estão em unidades.csv. A base de pesquisadores
    # traz o par (id_unidade -> id_centro) para muitas delas.
    complemento = (
        pesq[pesq.id_centro != ID_UFRN]
        .drop_duplicates("id_unidade")
        .set_index("id_unidade")
        .id_centro
    )
    falta = centro.isna()
    centro[falta] = docentes.loc[falta, "id_unidade_lotacao"].map(complemento).map(
        lambda c: subir_ate_centro(c) if isinstance(c, str) else None
    )
    info(f"Centro encontrado pela hierarquia: {(~falta).sum()} | pelo complemento: "
         f"{(falta & centro.notna()).sum()} | sem centro: {centro.isna().sum()}")

    centros = acad[["id_unidade", "sigla", "nome", "tipo_academica"]].rename(
        columns={"id_unidade": "id_centro", "nome": "nome_centro", "tipo_academica": "tipo"}
    )
    centros["sigla"] = limpar(centros.sigla)
    centros["tipo"] = limpar(centros.tipo)
    return centro, centros


# --------------------------------------------------------------------------- ligação por nome
def ligar_por_nome(df: pd.DataFrame, col_nome: str, col_unidade: str,
                   docentes: pd.DataFrame, rotulo: str) -> pd.Series:
    """Devolve o SIAPE correspondente a cada linha de df, ligando pelo nome normalizado.
    Homônimos entre os docentes ativos só são ligados se a unidade da ação for a
    lotação de exatamente um deles; caso contrário a linha fica sem ligação."""
    nomes = docentes[["siape", "nome_norm", "id_unidade_lotacao"]]
    contagem = nomes.nome_norm.value_counts()
    unicos = nomes[nomes.nome_norm.map(contagem) == 1].set_index("nome_norm").siape
    homonimos = nomes[nomes.nome_norm.map(contagem) > 1]

    chave = df[col_nome].map(normalizar_nome)
    siape = chave.map(unicos)

    amb = chave.isin(set(homonimos.nome_norm))
    if amb.any():
        por_nome_unidade = homonimos.set_index(["nome_norm", "id_unidade_lotacao"]).siape
        por_nome_unidade = por_nome_unidade[~por_nome_unidade.index.duplicated(keep=False)]
        pares = list(zip(chave[amb], df.loc[amb, col_unidade]))
        siape[amb] = [por_nome_unidade.get(p) for p in pares]

    info(f"{rotulo}: {len(df)} linhas | ligadas a docente ativo: {siape.notna().mean():.1%} "
         f"| linhas de homônimos: {amb.sum()} (resolvidas: {siape[amb].notna().sum()})")
    return siape


# --------------------------------------------------------------------------- dimensões
def ensino(siapes: set) -> pd.DataFrame:
    t = ler("turmas/*.csv")
    t["ano"] = pd.to_numeric(t.ano, errors="coerce")
    t = t[t.ano.between(ANO_INICIO, ANO_FIM)]
    # O arquivo "2024.1" do portal contém na verdade turmas de 2024.2 (duplicadas):
    # remover duplicatas por (turma, docente) resolve.
    t = t.dropna(subset=["siape"])  # linhas sem SIAPE = docentes externos
    antes = len(t)
    t = t.drop_duplicates(["id_turma", "siape"], keep="last")
    info(f"Turmas: {antes - len(t)} linhas duplicadas removidas (arquivo '2024.1' repete 2024.2)")
    periodos = sorted(t.ano.astype(int).astype(str).str.cat(t.periodo, sep=".").unique())
    info(f"Turmas: períodos presentes após deduplicar: {', '.join(periodos)}")

    t = t[limpar(t.situacao_turma) != "EXCLUÍDA"]
    # Formação Complementar = cursos livres abertos à comunidade (ex.: línguas); não é
    # ensino regular e gerava cargas horárias irreais (9.720 h para um só docente).
    fc = limpar(t.nivel_ensino) == "FORMAÇÃO COMPLEMENTAR"
    info(f"Turmas: {fc.sum()} vínculos de Formação Complementar descartados")
    t = t[~fc]
    info(f"Turmas: {len(t)} vínculos turma-docente válidos | ligados a docente ativo: "
         f"{t.siape.isin(siapes).mean():.1%} (o resto são substitutos, aposentados etc.)")
    t = t[t.siape.isin(siapes)]
    t["ch"] = pd.to_numeric(t.ch_dedicada_periodo, errors="coerce").fillna(0)
    return t.groupby("siape").agg(n_turmas=("id_turma", "nunique"), ch_ensino=("ch", "sum"))


def pesquisa(docentes: pd.DataFrame) -> pd.DataFrame:
    b = ler("bolsistas-de-iniciacao-cientifica/*.csv")
    b["ano_inicio"] = pd.to_numeric(b.inicio.str[:4], errors="coerce")
    b = b[b.ano_inicio.between(ANO_INICIO, ANO_FIM)].copy()
    b["siape"] = ligar_por_nome(b, "orientador", "id_unidade", docentes, "Pesquisa (IC)")
    b = b.dropna(subset=["siape"])
    return b.groupby("siape").agg(
        n_projetos_pesquisa=("id_projeto_pesquisa", "nunique"),
        n_orientacoes_ic=("id_discente", "count"),
    )


def extensao(docentes: pd.DataFrame) -> pd.DataFrame:
    e = ler("atividades-de-extensao/*.csv")
    e["ano"] = pd.to_numeric(e.ano_projeto, errors="coerce")
    e = e[e.ano.between(ANO_INICIO, ANO_FIM)]
    antes = len(e)
    e = e[limpar(e.situacao).isin(SITUACOES_EXTENSAO_VALIDAS)].copy()
    info(f"Extensão: {antes - len(e)} ações descartadas por situação inválida "
         f"(removida, cancelada, não aprovada...)")
    e["siape"] = ligar_por_nome(e, "coordenador", "id_unidade", docentes, "Extensão")
    e = e.dropna(subset=["siape"])
    return e.groupby("siape").agg(n_acoes_extensao=("id_atividade", "nunique"))


# --------------------------------------------------------------------------- main
def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    d = ler("docentes/*.csv")
    for c in d.columns:
        d[c] = limpar(d[c])
    info(f"Docentes na base: {len(d)} | 'Ativo Permanente': {(d.vinculo == 'Ativo Permanente').sum()}")
    d = d[d.vinculo == "Ativo Permanente"].drop_duplicates("siape").copy()
    d["nome_norm"] = d.nome.map(normalizar_nome)

    d["id_centro"], centros = mapear_centros(d)
    sem_centro = d.id_centro.isna()
    if sem_centro.any():
        info(f"Excluídos por não ter centro acadêmico (lotados em órgãos administrativos): "
             f"{sem_centro.sum()} -> {sorted(d.loc[sem_centro, 'lotacao'].unique())}")
    d = d[~sem_centro].copy()

    siapes = set(d.siape)
    base = (
        d.set_index("siape")
        .join(ensino(siapes))
        .join(pesquisa(d))
        .join(extensao(d))
    )
    cont = ["n_turmas", "ch_ensino", "n_projetos_pesquisa", "n_orientacoes_ic", "n_acoes_extensao"]
    base[cont] = base[cont].fillna(0).astype(int)

    base = base.reset_index().rename(columns={"id_unidade_lotacao": "id_departamento",
                                              "lotacao": "departamento"})
    colunas = ["siape", "nome", "sexo", "formacao", "categoria", "classe_funcional",
               "tipo_jornada_trabalho", "admissao", "id_departamento", "departamento",
               "id_centro"] + cont
    base = base[colunas]
    base["admissao"] = base.admissao.str[:10].str.replace("/", "-")

    centros = centros[centros.id_centro.isin(set(base.id_centro))]
    deps = base[["id_departamento", "departamento", "id_centro"]].drop_duplicates("id_departamento")

    base.to_csv(OUT / "docentes_curados.csv", index=False, encoding="utf-8")
    centros.to_csv(OUT / "centros.csv", index=False, encoding="utf-8")
    deps.to_csv(OUT / "departamentos.csv", index=False, encoding="utf-8")

    info(f"\nBase curada: {len(base)} docentes, {len(deps)} departamentos, {len(centros)} centros")
    for c in ["ch_ensino", "n_turmas", "n_projetos_pesquisa", "n_acoes_extensao"]:
        info(f"  {c:22s} média={base[c].mean():5.1f}  mediana={base[c].median():4.0f}  "
             f"máx={base[c].max():4d}  zerados={(base[c] == 0).mean():.0%}")
    (OUT / "relatorio_ligacao.txt").write_text("\n".join(log), encoding="utf-8")


if __name__ == "__main__":
    main()
