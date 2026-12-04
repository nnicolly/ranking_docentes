from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).parent
PROC = BASE / "data" / "processed"

# indicador usado em cada dimensão -> peso
DIMENSOES = {
    "ensino": ("ch_ensino", 0.40),
    "pesquisa": ("n_projetos_pesquisa", 0.35),
    "extensao": ("n_acoes_extensao", 0.25),
}
MIN_DOCENTES_CENTRO = 10


def percentil(valores: pd.Series, referencia: pd.Series) -> pd.Series:
    """% de valores da referência estritamente menores que cada valor, em 0-100.
    A divisão por (n-1) desconta o próprio docente: o maior valor chega a 100."""
    ref = np.sort(referencia.to_numpy())
    n = len(ref)
    if n <= 1:
        return pd.Series(np.nan, index=valores.index)
    menores = np.searchsorted(ref, valores.to_numpy(), side="left")
    return pd.Series(menores / (n - 1) * 100, index=valores.index).clip(0, 100)


def estrelas(score: float) -> int:
    s = int(score)  # 79,9 ainda é faixa 60-79 (4 estrelas)
    if s >= 80:
        return 5
    if s >= 60:
        return 4
    if s >= 40:
        return 3
    if s >= 20:
        return 2
    return 1


def main() -> None:
    d = pd.read_csv(PROC / "docentes_curados.csv", dtype={"siape": str, "id_centro": str,
                                                           "id_departamento": str})
    centros = pd.read_csv(PROC / "centros.csv", dtype=str)
    d = d.merge(centros[["id_centro", "sigla"]], on="id_centro", how="left")

    tamanho = d.groupby("id_centro").siape.transform("size")
    d["grupo_comparacao"] = np.where(tamanho >= MIN_DOCENTES_CENTRO, d.sigla, "UFRN (geral)")
    pequenos = sorted(d.loc[tamanho < MIN_DOCENTES_CENTRO, "sigla"].unique())
    print(f"Centros com < {MIN_DOCENTES_CENTRO} docentes comparados com a UFRN inteira: {pequenos}")

    for dim, (col, _) in DIMENSOES.items():
        d[f"p_{dim}"] = np.nan
        for grupo, idx in d.groupby("grupo_comparacao").groups.items():
            ref = d[col] if grupo == "UFRN (geral)" else d.loc[idx, col]
            d.loc[idx, f"p_{dim}"] = percentil(d.loc[idx, col], ref)

    d["score"] = sum(peso * d[f"p_{dim}"] for dim, (_, peso) in DIMENSOES.items()).round(1)
    for dim in DIMENSOES:
        d[f"p_{dim}"] = d[f"p_{dim}"].round(1)
    d["estrelas"] = d.score.map(estrelas)
    d["posicao_geral"] = d.score.rank(ascending=False, method="min").astype(int)
    d["posicao_centro"] = d.groupby("id_centro").score.rank(ascending=False, method="min").astype(int)

    d = d.sort_values(["score", "nome"], ascending=[False, True])
    d.drop(columns="sigla").to_csv(PROC / "ranking.csv", index=False, encoding="utf-8")

    print(f"\n{len(d)} docentes pontuados. Score: média={d.score.mean():.1f} "
          f"mediana={d.score.median():.1f} mín={d.score.min()} máx={d.score.max()}")
    print("Distribuição de estrelas:", d.estrelas.value_counts().sort_index(ascending=False).to_dict())
    print("\nScore médio por centro:")
    print(d.groupby("sigla").score.agg(["size", "mean"]).round(1).sort_values("mean").to_string())


if __name__ == "__main__":
    main()
