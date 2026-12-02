# Ranking de Docentes da UFRN

Ranking dos docentes ativos da Universidade Federal do Rio Grande do Norte nas dimensões de ensino, pesquisa e extensão, calculado a partir dos dados abertos publicados em [dados.ufrn.br](https://dados.ufrn.br). O período analisado vai de 2021 a 2025.

O repositório contém o pipeline de dados (coleta, limpeza e cálculo), um banco SQLite com o resultado e uma aplicação Streamlit para consulta.

## Metodologia

Cada dimensão é representada por um indicador:

| Dimensão | Indicador | Fonte | Chave de ligação |
|---|---|---|---|
| Ensino | Carga horária dedicada em turmas | Turmas | SIAPE |
| Pesquisa | Projetos de pesquisa com orientação de iniciação científica | Bolsistas de Iniciação Científica | Nome do orientador |
| Extensão | Ações de extensão coordenadas | Atividades de Extensão | Nome do coordenador |

Os indicadores são convertidos em percentis (0 a 100) dentro do centro acadêmico de cada docente, de modo que a comparação ocorra apenas entre áreas afins. O score final é a média ponderada dos três percentis:

```
score = 0,40 × ensino + 0,35 × pesquisa + 0,25 × extensão
```

O ensino tem o maior peso por ser a atividade comum a todos os docentes e a finalidade principal da universidade. A pesquisa vem em seguida, por produzir conhecimento e formar pesquisadores, e por ser bem registrada nos dados. A extensão completa o tripé previsto no art. 207 da Constituição. Seu peso é menor porque nem todo docente atua nela, e um peso alto penalizaria as áreas em que ela é menos frequente.

O score é então convertido em estrelas: 80–100 (5), 60–79 (4), 40–59 (3), 20–39 (2) e 0–19 (1).

As decisões de tratamento dos dados estão documentadas em [METODOLOGIA.md](METODOLOGIA.md): critérios de inclusão, filtros aplicados, mapeamento de departamentos para centros e taxas de ligação entre as bases.

## Resultados

Foram avaliados 2.342 docentes com vínculo ativo permanente, distribuídos em 103 departamentos e 20 centros e unidades acadêmicas especializadas. A distribuição por estrelas ficou assim: 130 docentes com 5, 472 com 4, 688 com 3, 619 com 2 e 433 com 1.

## Execução

Requer Python 3.11 ou superior.

```bash
python -m venv .venv
source .venv/bin/activate        # no Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m streamlit run app.py
```

O banco `ranking_docentes.db` já está versionado, então a aplicação pode ser aberta sem rodar o pipeline. Para regenerar os dados a partir do portal:

```bash
python 01_coleta.py
python 02_limpeza.py
python 03_score.py
python 04_banco.py
```

A coleta baixa cerca de 114 MB para `data/raw/`, diretório que não é versionado.

## Estrutura

| Arquivo | Descrição |
|---|---|
| `01_coleta.py` | Download das bases pela API CKAN do portal |
| `02_limpeza.py` | Limpeza, ligação das bases ao docente e geração da base curada |
| `03_score.py` | Cálculo dos percentis, do score e das estrelas |
| `04_banco.py` | Criação e carga do banco SQLite |
| `app.py` | Aplicação Streamlit |
| `modelo_banco.md` | Diagrama entidade-relacionamento |
| `METODOLOGIA.md` | Documentação da metodologia |
| `data/processed/` | Base curada, ranking e relatório de ligação |

A aplicação tem quatro páginas: ranking geral com filtros por centro, departamento, dimensão e estrelas; consulta individual com gráfico radar; comparação entre centros; e descrição da metodologia.

## Banco de dados

O modelo tem as tabelas `centro`, `departamento`, `docente`, `indicadores` e `score`, além da view `vw_ranking`, que reúne tudo em uma linha por docente. Indicadores brutos e resultados do cálculo ficam em tabelas separadas, de modo que uma mudança na fórmula exige recalcular apenas `score`.

```mermaid
erDiagram
    CENTRO ||--o{ DEPARTAMENTO : possui
    DEPARTAMENTO ||--o{ DOCENTE : lota
    DOCENTE ||--|| INDICADORES : tem
    DOCENTE ||--|| SCORE : recebe
```

## Limitações

O ranking mede o volume de atividade registrada nos sistemas da universidade, e não a qualidade dessa atividade. Não deve ser usado isoladamente para avaliar docentes.

A base de Projetos de Pesquisa do portal não informa o coordenador em 99,7% dos registros e por isso não pôde ser usada. A pesquisa foi medida pelas orientações de iniciação científica, o que deixa de fora projetos sem bolsistas, publicações e orientações de pós-graduação.

Pesquisa e extensão foram ligadas aos docentes pelo nome normalizado, o que é menos preciso que a ligação por SIAPE usada no ensino. O semestre 2024.1 não pôde ser usado, porque o arquivo publicado com esse nome contém os dados de 2024.2. Como a base de docentes reflete a situação atual, quem foi contratado durante o período ou esteve afastado tende a ter notas mais baixas.

## Fonte dos dados

Portal de Dados Abertos da UFRN: bases Docentes, Turmas, Bolsistas de Iniciação Científica, Atividades de Extensão, Unidades, Unidades Acadêmicas e Pesquisadores.
