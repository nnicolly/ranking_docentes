# Documentação Técnica Completa: Sistema de Ranking de Docentes da UFRN (2021–2023)

Este documento consolida a arquitetura, os módulos do pipeline, a metodologia de cálculo, o tratamento e a auditoria dos dados abertos da Universidade Federal do Rio Grande do Norte (UFRN) no recorte temporal de **2021 a 2023**, bem como a modelagem detalhada do banco de dados SQLite e os campos utilizados em cada etapa.

---

## 1. Visão Geral e Arquitetura dos Módulos

O sistema segue um pipeline ETL (Extração, Transformação e Carga) em Python acoplado a um banco relacional SQLite e a uma interface analítica interativa em Streamlit:

| Módulo | Etapa | Entrada Principal | Saída Gerada | Responsabilidade |
| :--- | :--- | :--- | :--- | :--- |
| **`01_coleta.py`** | Coleta | API CKAN (`dados.ufrn.br`) | `data/raw/<base>/*.csv` | Descobre dinamicamente os CSVs via `package_show` e baixa as bases brutas, filtrando `turmas` entre `2021` e `2023`. |
| **`02_limpeza.py`** | Limpeza e Integração | `data/raw/.../*.csv` | `centros.csv`, `departamentos.csv`, `docentes_curados.csv`, `relatorio_ligacao.txt` | Filtra docentes ativos permanentes, resolve hierarquia de centros, normaliza nomes, trata duplicidades/ruídos e agrega indicadores por docente. |
| **`03_score.py`** | Pontuação e Ranking | `docentes_curados.csv`, `centros.csv` | `data/processed/ranking.csv` | Calcula percentis intra-centro (ou UFRN geral se `< 10` docentes), aplica pesos (`0,40 / 0,35 / 0,25`), atribui estrelas (`1–5`) e posições. |
| **`04_banco.py`** | Persistência Relacional | `ranking.csv`, `centros.csv`, `departamentos.csv` | `ranking_docentes.db` | Cria as 5 tabelas normalizadas, valida integridade referencial (`PRAGMA foreign_key_check`) e cria a view `vw_ranking`. |
| **`app.py`** | Visualização Web | `ranking_docentes.db` (`vw_ranking`) | Aplicação Streamlit | Disponibiliza 4 visões: *Ranking geral*, *Buscar docente* (com gráfico radar), *Gráficos por centro* e *Metodologia*. |

---

## 2. Coleta de Dados (`01_coleta.py`)

### 2.1. Estratégia de Extração
Em vez de depender de URLs estáticas que quebram quando o portal atualiza arquivos, o módulo consulta o endpoint `https://dados.ufrn.br/api/3/action/package_show` passando o identificador (`id`) de cada conjunto de dados, filtrando os recursos com `format == "CSV"` e realizando o download em *streaming* com arquivos temporários `.part` (garantindo atomicidade) e verificação SSL via `truststore`.

### 2.2. Bases Coletadas e Finalidade
1. **`docentes` (`docentes.csv`)**: Cadastro funcional dos docentes (`siape`, `nome`, `vinculo`, `id_unidade_lotacao`, `lotacao`, `admissao`, etc.) — **2.865 registros**.
2. **`unidades` (`unidades.csv`)**: Hierarquia organizacional completa da UFRN (`id_unidade`, `id_unidade_responsavel`).
3. **`unidades-academicas` (`unidadesacademica.csv`)**: Lista oficial dos centros e unidades acadêmicas especializadas (`id_unidade`, `sigla`, `nome`, `tipo_academica`, `id_unidade_responsavel`).
4. **`pesquisadores` (`pesquisadores.csv`)**: Tabela auxiliar de mapeamento (`id_unidade` $\rightarrow$ `id_centro`) usada como complemento quando a lotação do docente não está diretamente na árvore padrão de `unidades.csv`.
5. **`turmas` (`turmas-2021.1.csv` a `turmas-2023.2.csv`)**: Dimensão **Ensino**. Filtrada por regex `(\d{4})\.(\d)` no nome do recurso para baixar apenas os anos entre `ANO_INICIO = 2021` e `ANO_FIM = 2023` (6 arquivos semestrais).
6. **`bolsistas-de-iniciacao-cientifica` (`bolsistas-iniciacao-cientificia.csv`)**: Dimensão **Pesquisa**.
7. **`atividades-de-extensao` (`atividades-extensao.csv`)**: Dimensão **Extensão**.
8. **`projetos-de-pesquisa` (`projetos-de-pesquisa.csv`)**: Baixada apenas para documentação metodológica, pois o campo coordenador está vazio em 99,7% dos registros e há baixa cobertura após 2019.

---

## 3. Assimilação e Tratamento por Dimensão (`02_limpeza.py`)

### 3.1. Base Mestre de Docentes e Hierarquia de Centros
* **Filtro de população:** Mantém apenas registros com `vinculo == "Ativo Permanente"` (`2.380` dos `2.865` registros de `docentes.csv`), removendo duplicatas por `siape`.
* **Normalização de nomes (`normalizar_nome`):** Converte para maiúsculas, remove acentuação (`NFKD` $\rightarrow$ ASCII) e colapsa espaços múltiplos (`"José  da Silva"` $\rightarrow$ `"JOSE DA SILVA"`), gerando `nome_norm`.
* **Mapeamento para Centros (`mapear_centros`):**
  * Constrói o dicionário `pai` (`id_unidade` $\rightarrow$ `id_unidade_responsavel`) unindo `unidades.csv` e `unidadesacademica.csv`.
  * A partir de `id_unidade_lotacao`, sobe até 20 níveis até a raiz da UFRN (`ID_UFRN = "605"`), retendo a **última unidade acadêmica** encontrada antes de atingir uma unidade administrativa (ex.: Instituto de Química $\rightarrow$ CCET; NEI $\rightarrow$ CE). Isso resolve **1.759 docentes**.
  * Para lotações ausentes em `unidades.csv`, aplica o complemento via `pesquisadores.csv` (`id_unidade` $\rightarrow$ `id_centro`), resolvendo **583 docentes**.
  * **Exclusão de lotação administrativa:** **38 docentes** ativos permanentes lotados em órgãos administrativos sem centro acadêmico vinculado (ex.: Reitoria, Pró-Reitorias, EBSERH, Corregedoria, Museus/Núcleos administrativos) são removidos, resultando na população final de **2.342 docentes**, **103 departamentos** e **20 centros**.

---

### 3.2. Dimensão Ensino (`Turmas` $\rightarrow$ `SIAPE`)

| Atributo | Detalhamento |
| :--- | :--- |
| **Base de dados** | `data/raw/turmas/turmas-2021.1.csv` a `turmas-2023.2.csv` (6 arquivos, 26 colunas) |
| **Indicador principal** | `ch_ensino` (soma de `ch_dedicada_periodo` em horas) + `n_turmas` (informativo: `nunique(id_turma)`) |
| **Chave de ligação** | `siape` (ligação direta determinística) |

#### Auditoria e Funil de Limpeza (Recorte 2021–2023):
1. **Volume bruto inicial (6 semestres):** **87.327 linhas** (52.333 `id_turma` únicos; carga bruta total de `2.645.127 h`). Os arquivos de turmas **não possuem coluna de nome do docente nem de departamento**, exigindo cruzamento via `siape`.
2. **Filtro de `siape` preenchido (`dropna(subset=["siape"])`):** Remove **2.098 linhas** (`2,40%`), sendo `2.091` referentes a docentes externos (`matricula_docente_externo` preenchida, sempre mutuamente exclusiva com `siape`) e `7` linhas sem nenhum identificador. Restam **85.229 linhas** (`2.590.517 h`).
3. **Deduplicação por `(id_turma, siape)` (`keep="last"`):**
   * Uma mesma turma pode ter múltiplos docentes alocados (`10.678` turmas têm mais de um `siape` distinto, o que é legítimo e preservado).
   * Porém, registros repetidos para o **mesmo par `(id_turma, siape)`** são deduplicados. No recorte 2021–2023, o pipeline remove **2.295 linhas** na execução global (ou `1.720` linhas excedentes internas quando comparado ao recorte estrito sem overlaps), mantendo a última ocorrência (`keep="last"`).
4. **Exclusão de turmas canceladas (`situacao_turma != "EXCLUÍDA"`):** Descarta turmas com status `"EXCLUÍDA"` (`4.89%` da base bruta), mantendo turmas ativas/consolidadas.
5. **Exclusão de Formação Complementar (`nivel_ensino != "FORMAÇÃO COMPLEMENTAR"`):** Remove **401 vínculos** de cursos livres abertos à comunidade (ex.: cursos de línguas), que geravam cargas horárias distorcidas, mantendo **Graduação, Técnico, Lato Sensu e Stricto Sensu**.
6. **Restrição aos docentes ativos permanentes (`siape.isin(siapes)`):** Dos **78.528 vínculos** turma-docente válidos no pipeline, **79,4%** pertencem aos `2.342` docentes ativos permanentes curados (os demais referem-se a substitutos, visitantes, temporários, aposentados ou ativos lotados fora de centros acadêmicos).
7. **Agregação final (`groupby("siape")`):**
   * `n_turmas = id_turma.nunique()`
   * `ch_ensino = ch_dedicada_periodo.sum()` (preenchendo docentes sem turmas no período com `0`).

---

### 3.3. Dimensão Pesquisa (`Bolsistas de Iniciação Científica` $\rightarrow$ `Nome do Orientador`)

| Atributo | Detalhamento |
| :--- | :--- |
| **Base de dados** | `data/raw/bolsistas-de-iniciacao-cientifica/bolsistas-iniciacao-cientificia.csv` |
| **Indicador principal** | `n_projetos_pesquisa` (`nunique(id_projeto_pesquisa)`) + `n_orientacoes_ic` (informativo: `count(id_discente)`) |
| **Chave de ligação** | `orientador` $\rightarrow$ `nome_norm` (com desempate por `id_unidade` $\leftrightarrow$ `id_unidade_lotacao`) |

#### Tratamento e Ligação:
1. **Filtro temporal:** Extrai os 4 primeiros caracteres da coluna `inicio` (`ano_inicio = pd.to_numeric(b.inicio.str[:4])`) e filtra `2021 <= ano_inicio <= 2023`, resultando em **8.293 linhas** de orientações de IC iniciadas no triênio.
2. **Assimilação por nome (`ligar_por_nome`):** Como a base de bolsistas não traz o `SIAPE` do orientador, cruza `orientador` (normalizado) contra `docentes.nome_norm`.
3. **Taxa de sucesso:** **90,4%** das 8.293 linhas foram ligadas a docentes ativos permanentes (`0` casos ambíguos de homônimos nesse recorte; os `9,6%` não ligados correspondem a pesquisadores externos, técnicos, aposentados ou grafias divergentes).
4. **Agregação:** Agrupa por `siape` contando projetos distintos (`id_projeto_pesquisa`) e total de discentes orientados (`id_discente`).

---

### 3.4. Dimensão Extensão (`Atividades de Extensão` $\rightarrow$ `Nome do Coordenador`)

| Atributo | Detalhamento |
| :--- | :--- |
| **Base de dados** | `data/raw/atividades-de-extensao/atividades-extensao.csv` |
| **Indicador principal** | `n_acoes_extensao` (`nunique(id_atividade)`) |
| **Chave de ligação** | `coordenador` $\rightarrow$ `nome_norm` (com desempate por `id_unidade` $\leftrightarrow$ `id_unidade_lotacao`) |

#### Tratamento e Ligação:
1. **Filtro temporal:** Converte `ano_projeto` para numérico e filtra `2021 <= ano <= 2023`.
2. **Filtro de situação válida (`SITUACOES_EXTENSAO_VALIDAS`):** Descarta **2.962 ações** com situações inválidas (removida, cancelada, não aprovada, etc.), mantendo apenas:
   * `"CONCLUÍDA"`
   * `"EM EXECUÇÃO"`
   * `"APROVADO SEM RECURSOS"`
   * `"APROVADO COM RECURSOS"`
   * `"PENDENTE DE RELATÓRIO"`
   Restam **9.035 ações válidas**.
3. **Assimilação por nome (`ligar_por_nome`):** Cruza `coordenador` (normalizado) contra `docentes.nome_norm`, atingindo **81,6%** de ligação com docentes ativos permanentes (`0` homônimos pendentes).
4. **Agregação:** Agrupa por `siape` contando ações distintas (`id_atividade`).


## 4. Cálculos Matemáticos e Metodologia de Pontuação (`03_score.py`)

### 4.1. Definição do Grupo de Comparação
Cada docente é comparado prioritariamente com os colegas do seu próprio **Centro Acadêmico**, evitando distorções entre áreas com dinâmicas distintas (ex.: carga horária clínica na Saúde vs. pesquisa laboratorial em Exatas).
* Se o centro possui **$\ge 10$ docentes ativos** (`MIN_DOCENTES_CENTRO = 10`), `grupo_comparacao = sigla_centro`.
* Se o centro possui **$< 10$ docentes ativos** (`IIF` com 3, `SEDIS` com 2, `STI` com 1), o docente é comparado com toda a universidade: `grupo_comparacao = "UFRN (geral)"`.

### 4.2. Cálculo do Percentil Intra-Grupo ($0$ a $100$)
Para cada indicador bruto $x_i$ (`ch_ensino`, `n_projetos_pesquisa`, `n_acoes_extensao`) dentro de um grupo de referência $R$ com $n = |R|$ docentes, o percentil $P(x_i)$ é calculado como:

$$P(x_i) = \text{clip}\left(\frac{|\{x_j \in R : x_j < x_i\}|}{n - 1} \times 100,\ 0,\ 100\right)$$

* **Propriedades matemáticas:**
  * Implementado via busca binária à esquerda (`np.searchsorted(ref, valores, side="left")`), contando estritamente quantos valores são **menores** que $x_i$.
  * Docentes com valor zero ($x_i = 0$) possuem $0$ colegas com valor menor, recebendo exatamente **$P = 0{,}0$** (empates no zero não ganham pontos).
  * A divisão por $n - 1$ desconta o próprio docente, permitindo que o maior valor do centro alcance **$P = 100{,}0$**.
  * Por ser uma medida não paramétrica baseada em ordem, valores extremos (*outliers*) não comprimem a escala dos demais docentes.

### 4.3. Cálculo do Score Ponderado e Classificação em Estrelas
Os três percentis (`p_ensino`, `p_pesquisa`, `p_extensao`) são combinados pela média ponderada:

$$\text{Score} = \text{round}\Big(0{,}40 \times p_{\text{ensino}} + 0{,}35 \times p_{\text{pesquisa}} + 0{,}25 \times p_{\text{extensao}},\ 1\Big)$$

A partir da parte inteira (`int(score)`), atribui-se a classificação ordinal em estrelas:

| Faixa de Score | Estrelas | Justificativa da Faixa |
| :--- | :---: | :--- |
| **$80{,}0$ a $100{,}0$** | ★★★★★ (5) | Topo do desempenho relativo no centro nas três dimensões |
| **$60{,}0$ a $79{,}9$** | ★★★★☆ (4) | Desempenho consistentemente acima da mediana do centro |
| **$40{,}0$ a $59{,}9$** | ★★★☆☆ (3) | Desempenho intermediário / próximo à mediana |
| **$20{,}0$ a $39{,}9$** | ★★☆☆☆ (2) | Atuação concentrada em apenas uma dimensão ou abaixo da mediana |
| **$0{,}0$ a $19{,}9$** | ★☆☆☆☆ (1) | Baixa ou nenhuma atividade registrada no período |

Por fim, calculam-se `posicao_geral` (ranking na UFRN inteira) e `posicao_centro` (ranking dentro do próprio centro) usando `rank(ascending=False, method="min")`.

### 4.4. Resultados Consolidados Obtidos (2021–2023)
* **População curada:** `2.342` docentes, `103` departamentos, `20` centros.
* **Indicadores brutos (média / mediana / máx / zerados):**
  * `ch_ensino`: média `796,5 h` | mediana `845 h` | máx `2.487 h` | zerados `11%`
  * `n_turmas`: média `26,6` | mediana `19` | máx `275` | zerados `11%`
  * `n_projetos_pesquisa`: média `1,2` | mediana `0` | máx `13` | zerados `51%`
  * `n_acoes_extensao`: média `2,6` | mediana `1` | máx `71` | zerados `46%`
* **Score final:** média `40,3` | mediana `39,7` | mínimo `0,0` | máximo `98,4`.
* **Distribuição de estrelas:** 5★ (`113`) | 4★ (`450`) | 3★ (`598`) | 2★ (`646`) | 1★ (`535`).

---

## 5. Fluxo e Modelagem do Banco de Dados (`04_banco.py`)

### 5.1. Fluxo de Carga e Validação
1. Lê `centros.csv`, `departamentos.csv` e `ranking.csv` de `data/processed/`.
2. Remove qualquer instância anterior de `ranking_docentes.db` e abre conexão SQLite executando `PRAGMA foreign_keys = ON`.
3. Executa o DDL criando as 5 tabelas, 3 índices (`ix_departamento_centro`, `ix_docente_departamento`, `ix_score_score`) e a view `vw_ranking`.
4. Insere os dados respeitando a ordem hierárquica das chaves estrangeiras (`centro` $\rightarrow$ `departamento` $\rightarrow$ `docente` $\rightarrow$ `indicadores` e `score`).
5. Roda `PRAGMA foreign_key_check` para garantir integridade referencial absoluta (`0` violações).

### 5.2. Diagrama Entidade-Relacionamento e Campos Utilizados

```text
+-----------------------------------+
|              centro               |
+-----------------------------------+
| PK  id_centro         INTEGER     |
|     sigla             TEXT        |
|     nome              TEXT        |
|     tipo              TEXT        |
+-----------------------------------+
                 | 1
                 |
                 | N (FK: departamento.id_centro -> centro.id_centro)
+-----------------------------------+
|           departamento            |
+-----------------------------------+
| PK  id_departamento   INTEGER     |
|     nome              TEXT        |
| FK  id_centro         INTEGER     |
+-----------------------------------+
                 | 1
                 |
                 | N (FK: docente.id_departamento -> departamento.id_departamento)
+-----------------------------------+
|              docente              |
+-----------------------------------+
| PK  siape             TEXT        |
|     nome              TEXT        |
|     sexo              TEXT        |
|     formacao          TEXT        |
|     categoria         TEXT        |
|     classe_funcional  TEXT        |
|     jornada           TEXT        |
|     data_admissao     TEXT        |
| FK  id_departamento   INTEGER     |
+-----------------------------------+
          | 1              | 1
          |                |
          | 1              | 1
          v                v
+-------------------------------+   +-------------------------------+
|          indicadores          |   |             score             |
+-------------------------------+   +-------------------------------+
| PK/FK siape           TEXT    |   | PK/FK siape           TEXT    |
|       ano_inicio      INTEGER |   |       grupo_comparacao TEXT   |
|       ano_fim         INTEGER |   |       p_ensino        REAL    |
|       ch_ensino       INTEGER |   |       p_pesquisa      REAL    |
|       n_turmas        INTEGER |   |       p_extensao      REAL    |
|       n_projetos_pesq INTEGER |   |       score           REAL    |
|       n_orientacoes_ic INTEGER|   |       estrelas        INTEGER |
|       n_acoes_extensao INTEGER|   |       posicao_geral   INTEGER |
+-------------------------------+   |       posicao_centro  INTEGER |
                                    +-------------------------------+
```

### 5.3. Mapeamento de Campos (CSV Processado $\rightarrow$ Tabela SQLite)

#### Tabela `centro` (20 linhas)
* `centros.id_centro` $\rightarrow$ `centro.id_centro` (PK)
* `centros.sigla` $\rightarrow$ `centro.sigla`
* `centros.nome_centro` $\rightarrow$ `centro.nome`
* `centros.tipo` $\rightarrow$ `centro.tipo` (`CENTRO` ou `UNIDADE ACADEMICA ESPECIALIZADA`)

#### Tabela `departamento` (103 linhas)
* `departamentos.id_departamento` $\rightarrow$ `departamento.id_departamento` (PK)
* `departamentos.departamento` $\rightarrow$ `departamento.nome`
* `departamentos.id_centro` $\rightarrow$ `departamento.id_centro` (FK $\rightarrow$ `centro.id_centro`)

#### Tabela `docente` (2.342 linhas)
* `ranking.siape` $\rightarrow$ `docente.siape` (PK)
* `ranking.nome` $\rightarrow$ `docente.nome`
* `ranking.sexo` $\rightarrow$ `docente.sexo`
* `ranking.formacao` $\rightarrow$ `docente.formacao`
* `ranking.categoria` $\rightarrow$ `docente.categoria`
* `ranking.classe_funcional` $\rightarrow$ `docente.classe_funcional`
* `ranking.tipo_jornada_trabalho` $\rightarrow$ `docente.jornada`
* `ranking.admissao` $\rightarrow$ `docente.data_admissao`
* `ranking.id_departamento` $\rightarrow$ `docente.id_departamento` (FK $\rightarrow$ `departamento.id_departamento`)

#### Tabela `indicadores` (2.342 linhas)
* `ranking.siape` $\rightarrow$ `indicadores.siape` (PK/FK $\rightarrow$ `docente.siape`)
* Constante `2021` $\rightarrow$ `indicadores.ano_inicio`
* Constante `2023` $\rightarrow$ `indicadores.ano_fim`
* `ranking.ch_ensino` $\rightarrow$ `indicadores.ch_ensino`
* `ranking.n_turmas` $\rightarrow$ `indicadores.n_turmas`
* `ranking.n_projetos_pesquisa` $\rightarrow$ `indicadores.n_projetos_pesquisa`
* `ranking.n_orientacoes_ic` $\rightarrow$ `indicadores.n_orientacoes_ic`
* `ranking.n_acoes_extensao` $\rightarrow$ `indicadores.n_acoes_extensao`

#### Tabela `score` (2.342 linhas)
* `ranking.siape` $\rightarrow$ `score.siape` (PK/FK $\rightarrow$ `docente.siape`)
* `ranking.grupo_comparacao` $\rightarrow$ `score.grupo_comparacao`
* `ranking.p_ensino` $\rightarrow$ `score.p_ensino` (`CHECK BETWEEN 0 AND 100`)
* `ranking.p_pesquisa` $\rightarrow$ `score.p_pesquisa` (`CHECK BETWEEN 0 AND 100`)
* `ranking.p_extensao` $\rightarrow$ `score.p_extensao` (`CHECK BETWEEN 0 AND 100`)
* `ranking.score` $\rightarrow$ `score.score` (`CHECK BETWEEN 0 AND 100`)
* `ranking.estrelas` $\rightarrow$ `score.estrelas` (`CHECK BETWEEN 1 AND 5`)
* `ranking.posicao_geral` $\rightarrow$ `score.posicao_geral`
* `ranking.posicao_centro` $\rightarrow$ `score.posicao_centro`

#### View `vw_ranking` (Camada de Consumo do `app.py`)
Une todas as 5 tabelas via `INNER JOIN` (`docente` $\bowtie$ `departamento` $\bowtie$ `centro` $\bowtie$ `indicadores` $\bowtie$ `score`), expondo diretamente para o Streamlit os campos:
`siape`, `nome`, `id_departamento`, `departamento`, `id_centro`, `centro` (`c.sigla`), `nome_centro` (`c.nome`), `ch_ensino`, `n_turmas`, `n_projetos_pesquisa`, `n_orientacoes_ic`, `n_acoes_extensao`, `grupo_comparacao`, `p_ensino`, `p_pesquisa`, `p_extensao`, `score`, `estrelas`, `posicao_geral` e `posicao_centro`.

---

## 6. Funcionamento da Aplicação Web (`app.py`)

A interface em Streamlit consulta `SELECT * FROM vw_ranking` com cache em memória (`@st.cache_data`) e organiza a exploração em quatro abas:
1. **Ranking geral:** Permite filtrar por *Centro*, *Departamento* e *Estrelas*, ordenar por *Score final*, *Ensino*, *Pesquisa* ou *Extensão*, visualizar métricas agregadas do recorte filtrado e exportar o resultado em CSV (`ranking_filtrado.csv`).
2. **Buscar docente:** Exibe o cartão individual do docente com *Score*, *Estrelas*, *Posição no centro*, *Posição na UFRN*, um **gráfico radar polar** comparando os percentis do docente com a média do seu centro, e uma tabela de decomposição mostrando valores brutos (`2021–2023`), mediana do centro, percentil e contribuição ponderada de cada dimensão.
3. **Gráficos por centro:** Apresenta gráficos horizontais em Plotly com o número de docentes ativos por centro, a distribuição percentual empilhada de estrelas por centro e a mediana de atividade bruta por dimensão (excluindo centros com `< 10` docentes ativos).
4. **Metodologia:** Documenta as fontes de dados, a fórmula matemática, a justificativa dos pesos e as limitações conhecidas da análise.