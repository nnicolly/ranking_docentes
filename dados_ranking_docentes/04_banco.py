"""
ETAPA 3 - Cria o banco SQLite (ranking_docentes.db) e carrega os dados processados.

Tabelas: centro, departamento, docente, indicadores, score  (+ view vw_ranking)
Diagrama ER: modelo_banco.md
"""
import sqlite3
from pathlib import Path

import pandas as pd

BASE = Path(__file__).parent
PROC = BASE / "data" / "processed"
DB = BASE / "ranking_docentes.db"

ANO_INICIO, ANO_FIM = 2021, 2025

DDL = """
PRAGMA foreign_keys = ON;

CREATE TABLE centro (
    id_centro      INTEGER PRIMARY KEY,
    sigla          TEXT NOT NULL,
    nome           TEXT NOT NULL,
    tipo           TEXT NOT NULL          -- CENTRO ou UNIDADE ACADEMICA ESPECIALIZADA
);

CREATE TABLE departamento (
    id_departamento INTEGER PRIMARY KEY,
    nome            TEXT NOT NULL,
    id_centro       INTEGER NOT NULL REFERENCES centro(id_centro)
);

CREATE TABLE docente (
    siape            TEXT PRIMARY KEY,
    nome             TEXT NOT NULL,
    sexo             TEXT,
    formacao         TEXT,
    categoria        TEXT,
    classe_funcional TEXT,
    jornada          TEXT,
    data_admissao    TEXT,
    id_departamento  INTEGER NOT NULL REFERENCES departamento(id_departamento)
);

CREATE TABLE indicadores (
    siape               TEXT PRIMARY KEY REFERENCES docente(siape),
    ano_inicio          INTEGER NOT NULL,
    ano_fim             INTEGER NOT NULL,
    ch_ensino           INTEGER NOT NULL,  -- horas em turmas (indicador de Ensino)
    n_turmas            INTEGER NOT NULL,  -- informativo
    n_projetos_pesquisa INTEGER NOT NULL,  -- projetos com orientação de IC (indicador de Pesquisa)
    n_orientacoes_ic    INTEGER NOT NULL,  -- informativo
    n_acoes_extensao    INTEGER NOT NULL   -- ações coordenadas (indicador de Extensão)
);

CREATE TABLE score (
    siape            TEXT PRIMARY KEY REFERENCES docente(siape),
    grupo_comparacao TEXT NOT NULL,        -- sigla do centro ou 'UFRN (geral)'
    p_ensino         REAL NOT NULL CHECK (p_ensino   BETWEEN 0 AND 100),
    p_pesquisa       REAL NOT NULL CHECK (p_pesquisa BETWEEN 0 AND 100),
    p_extensao       REAL NOT NULL CHECK (p_extensao BETWEEN 0 AND 100),
    score            REAL NOT NULL CHECK (score      BETWEEN 0 AND 100),
    estrelas         INTEGER NOT NULL CHECK (estrelas BETWEEN 1 AND 5),
    posicao_geral    INTEGER NOT NULL,
    posicao_centro   INTEGER NOT NULL
);

CREATE INDEX ix_departamento_centro ON departamento(id_centro);
CREATE INDEX ix_docente_departamento ON docente(id_departamento);
CREATE INDEX ix_score_score ON score(score DESC);

CREATE VIEW vw_ranking AS
SELECT d.siape, d.nome, dep.id_departamento, dep.nome AS departamento,
       c.id_centro, c.sigla AS centro, c.nome AS nome_centro,
       i.ch_ensino, i.n_turmas, i.n_projetos_pesquisa, i.n_orientacoes_ic, i.n_acoes_extensao,
       s.grupo_comparacao, s.p_ensino, s.p_pesquisa, s.p_extensao,
       s.score, s.estrelas, s.posicao_geral, s.posicao_centro
FROM docente d
JOIN departamento dep ON dep.id_departamento = d.id_departamento
JOIN centro c         ON c.id_centro = dep.id_centro
JOIN indicadores i    ON i.siape = d.siape
JOIN score s          ON s.siape = d.siape;
"""


def main() -> None:
    r = pd.read_csv(PROC / "ranking.csv", dtype={"siape": str})
    centros = pd.read_csv(PROC / "centros.csv")
    deps = pd.read_csv(PROC / "departamentos.csv")

    DB.unlink(missing_ok=True)
    con = sqlite3.connect(DB)
    try:
        con.executescript(DDL)

        centros.rename(columns={"nome_centro": "nome"})[["id_centro", "sigla", "nome", "tipo"]] \
            .to_sql("centro", con, if_exists="append", index=False)
        deps.rename(columns={"departamento": "nome"})[["id_departamento", "nome", "id_centro"]] \
            .to_sql("departamento", con, if_exists="append", index=False)
        r.rename(columns={"tipo_jornada_trabalho": "jornada", "admissao": "data_admissao"})[
            ["siape", "nome", "sexo", "formacao", "categoria", "classe_funcional", "jornada",
             "data_admissao", "id_departamento"]
        ].to_sql("docente", con, if_exists="append", index=False)
        r.assign(ano_inicio=ANO_INICIO, ano_fim=ANO_FIM)[
            ["siape", "ano_inicio", "ano_fim", "ch_ensino", "n_turmas", "n_projetos_pesquisa",
             "n_orientacoes_ic", "n_acoes_extensao"]
        ].to_sql("indicadores", con, if_exists="append", index=False)
        r[["siape", "grupo_comparacao", "p_ensino", "p_pesquisa", "p_extensao", "score",
           "estrelas", "posicao_geral", "posicao_centro"]
          ].to_sql("score", con, if_exists="append", index=False)
        con.commit()

        problemas = con.execute("PRAGMA foreign_key_check").fetchall()
        if problemas:
            raise RuntimeError(f"Chaves estrangeiras inválidas: {problemas[:5]}")
        for t in ["centro", "departamento", "docente", "indicadores", "score"]:
            print(f"{t:13s} {con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]:>6} linhas")
        print("\nTop 5 (vw_ranking):")
        for linha in con.execute("SELECT posicao_geral, nome, centro, score, estrelas "
                                 "FROM vw_ranking ORDER BY score DESC LIMIT 5"):
            print("  ", linha)
    finally:
        con.close()
    print(f"\nBanco gerado: {DB.name}")


if __name__ == "__main__":
    main()
