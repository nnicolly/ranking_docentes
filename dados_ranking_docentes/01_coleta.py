"""
ETAPA 1a - Coleta dos dados abertos da UFRN (portal CKAN dados.ufrn.br).

Usa a API do CKAN (package_show) para descobrir os arquivos CSV de cada base,
em vez de URLs fixas: se o portal trocar o arquivo, o script continua funcionando.

Bases baixadas:
  - docentes                          -> cadastro dos docentes (SIAPE, lotação, situação)
  - unidades                          -> unidades e unidade-mãe (departamento -> centro)
  - unidades-academicas               -> lista oficial de centros e unidades acadêmicas especializadas
  - pesquisadores                     -> tabela complementar unidade -> centro
  - bolsistas-de-iniciacao-cientifica -> dimensão PESQUISA (orientador de IC, com datas)
  - atividades-de-extensao            -> dimensão EXTENSÃO
  - turmas (um CSV/semestre)          -> dimensão ENSINO (só os semestres da janela de 5 anos)
  - projetos-de-pesquisa              -> baixada só para documentar que NÃO serve: o campo
                                         coordenador está vazio em 99,7% das linhas e a base
                                         quase não tem projetos depois de 2019.

Saída: data/raw/<base>/<arquivo>.csv
"""
import re
import sys
from pathlib import Path

import requests
import truststore

# O servidor dados.ufrn.br não envia a cadeia completa de certificados; o Windows
# a completa sozinho, o Python não. truststore faz o Python usar o repositório de
# certificados do sistema operacional (sem desligar a verificação SSL).
truststore.inject_into_ssl()

API = "https://dados.ufrn.br/api/3/action/"
RAW = Path(__file__).parent / "data" / "raw"

# Janela de análise: últimos 5 anos com dados publicados (ver METODOLOGIA.md)
ANO_INICIO, ANO_FIM = 2021, 2025

BASES_UNICAS = [
    "docentes",
    "unidades",
    "unidades-academicas",
    "pesquisadores",
    "bolsistas-de-iniciacao-cientifica",
    "atividades-de-extensao",
    "projetos-de-pesquisa",
]


def recursos_csv(pacote: str) -> list[dict]:
    r = requests.get(API + "package_show", params={"id": pacote}, timeout=60)
    r.raise_for_status()
    dados = r.json()
    if not dados.get("success"):
        raise RuntimeError(f"Base '{pacote}' não encontrada no portal")
    return [res for res in dados["result"]["resources"] if (res.get("format") or "").upper() == "CSV"]


def baixar(url: str, destino: Path) -> None:
    if destino.exists() and destino.stat().st_size > 0:
        print(f"  já existe: {destino.relative_to(RAW.parent.parent)}")
        return
    destino.parent.mkdir(parents=True, exist_ok=True)
    print(f"  baixando {url}")
    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        tmp = destino.with_suffix(".part")
        with open(tmp, "wb") as f:
            for bloco in r.iter_content(1 << 20):
                f.write(bloco)
        tmp.replace(destino)


def main() -> int:
    for pacote in BASES_UNICAS:
        print(f"[{pacote}]")
        for res in recursos_csv(pacote):
            baixar(res["url"], RAW / pacote / Path(res["url"]).name)

    print("[turmas]")
    for res in recursos_csv("turmas"):
        m = re.search(r"(\d{4})\.(\d)", res.get("name", ""))
        if m and ANO_INICIO <= int(m.group(1)) <= ANO_FIM:
            baixar(res["url"], RAW / "turmas" / f"turmas-{m.group(1)}.{m.group(2)}.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
