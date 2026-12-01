# Case GRTS Digital

Análise de reajustes salariais e quebra de caixa da Rede Mar Azul, uma rede fictícia de 30 lojas. O projeto carrega o Excel do desafio em DuckDB, executa as consultas SQL e gera dois CSVs para os painéis no Looker Studio.

[Relatório Rede Mar Azul no Looker Studio](https://datastudio.google.com/reporting/576519df-61d9-4d4e-8398-44c030736cf0/page/p_qvatrsur9d)

## Como executar

Pré-requisitos incluem Python 3.11 ou posterior e a planilha original `Case GRTS Digital - Reajustes e Quebra de Caixa.xlsx`, fornecida com o desafio. Coloque o arquivo na raiz do projeto ou indique o caminho com `--excel`. O repositório distribui o código e a documentação. O banco e os CSVs são gerados localmente.

No PowerShell, execute os comandos a partir da raiz do projeto.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe pipeline.py gerar
```

No macOS ou Linux, use `python3 -m venv .venv` e substitua `.\.venv\Scripts\python.exe` por `.venv/bin/python`. Para passar um Excel de outro diretório, rode `pipeline.py gerar --excel "caminho/arquivo.xlsx"` com o mesmo interpretador.

A geração carrega uma tabela por aba, confere o esquema e as chaves, executa as seis consultas e reconcilia os totais. Os arquivos ficam em `saidas/`.

| Arquivo gerado | Conteúdo |
| --- | --- |
| `grts_case.duckdb` | Sete tabelas de origem, views de preparação e respostas SQL |
| `painel_reajustes.csv` | Uma linha por CCT aplicada pela rede, com a referência de mercado |
| `painel_quebra_caixa.csv` | Uma linha por empregado, loja e competência, com valores e situação |

## Como executar as consultas

Depois de gerar o banco, execute `pipeline.py consultar` seguido do número da questão. `--limite` controla quantas linhas são exibidas no terminal. Por exemplo, a questão 4 tem 1.440 registros e o comando abaixo mostra dez.

```powershell
.\.venv\Scripts\python.exe pipeline.py consultar 4 --limite 10
.\.venv\Scripts\python.exe pipeline.py consultar 6
```

As seis respostas também estão disponíveis como views no banco. O [SQL comentado](consultas.sql) contém a lógica e pode ser aberto durante a demonstração.

| Questão | View | Resultado na base do case |
| --- | --- | --- |
| 1. Mediana de mercado | `q1_mediana_mercado` | 15 combinações de setor e ano, com quantidade de instrumentos, mediana, P25 e P75 |
| 2. Rede x mercado | `q2_rede_mercado` | 20 CCTs com reajuste, diferença em p.p., inflação e ganho real |
| 3. CCT aplicável | `q3_cct_aplicavel` | 180 vínculos de loja e competência |
| 4. Quebra de caixa | `q4_quebra_caixa` | 1.440 registros com devido, pago, diferença e situação |
| 5. Resumo por loja | `q5_resumo_loja` | 30 lojas ordenadas pela diferença líquida `devido − pago` |
| 6. Salário abaixo do piso | `q6_abaixo_piso` | Seis competências de um empregado, com déficit total de R$ 510,00 |

Para executar uma consulta própria no banco somente para leitura, por exemplo para conferir a CCT de uma loja, use o cliente Python do DuckDB instalado na preparação.

```powershell
.\.venv\Scripts\python.exe -c "import duckdb; db=duckdb.connect('saidas/grts_case.duckdb', read_only=True); db.sql('SELECT * FROM q3_cct_aplicavel WHERE id_loja = ?', params=['LJ001']).show()"
```

## Como as análises chegam aos painéis

| Página | Como responde ao desafio |
| --- | --- |
| Reajustes salariais | Compara cada CCT aplicada com a mediana de Supermercados no mesmo ano da data-base. Mostra a diferença em p.p. e o ganho real sobre a inflação do mês da data-base. Permite filtrar por UF, município e ano. |
| Quebra de caixa | Compara devido e pago, mostra divergências por loja e mês e apresenta os registros para revisão. Permite filtrar por UF, loja, função e competência. O ranking usa o valor bruto pago a menor. |

Importe os arquivos diretamente de `saidas/` no Looker Studio. Na fonte de quebra de caixa, crie `competencia_data` com `PARSE_DATE("%Y-%m-%d", competencia)` se a competência chegar como texto. Use Ano-Mês na série e ordene pelo mês em ordem crescente. As taxas no CSV usam escala percentual, como `5.4` para 5,4%. Divida por 100 ao usar o formato Percentual do Looker e use `diferenca_pp` na escala original. O [guia da pipeline](pipeline.md) detalha os tipos e as validações.

## Resultados e premissas

- **Reajustes.** Das 20 CCTs, 14 ficaram abaixo da mediana de Supermercados e todas tiveram ganho real. A mediana foi de 5,2% em 2025 e 5,5% em 2026. Caruaru, Vitória da Conquista e Feira de Santana ficaram abaixo nos dois anos.
- **Quebra de caixa.** Entre janeiro e junho de 2026, foram R$ 166.194,94 devidos e R$ 161.553,50 pagos. Houve 214 divergências, com R$ 7.564,91 a menor e R$ 2.923,47 a maior. Recife e Salvador concentram 79,5% do valor a menor.
- **Critérios.** O benchmark dá peso igual a ACTs e CCTs e usa o percentual da primeira faixa salarial quando existem faixas. A CCT de Supermercados cobre o mês inteiro e é vinculada por município e UF. O devido é arredondado a centavos. Registros com dados insuficientes ficam sem avaliação.

Veja [pipeline.md](pipeline.md) para o diagnóstico da base, o tratamento de duplicatas, as demais premissas e o plano de atualização mensal.
