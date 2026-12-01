# Pipeline de dados do case GRTS Digital

O case pede dois painéis para a Rede Mar Azul. O primeiro compara os reajustes da rede com a mediana do setor e mede o ganho real. O segundo verifica a quebra de caixa devida e paga e mostra onde estão as divergências. O enunciado menciona cinco consultas e enumera seis. O plano cobre as seis, incluindo a checagem de salários abaixo do piso.

## Diagnóstico das fontes

| Aba | Linhas de dados | Chave e achados da leitura |
| --- | ---: | --- |
| `instrumentos` | 399 | 396 IDs distintos após identificar três duplicatas exatas. São 348 CCTs e 48 ACTs, em 27 UFs e com datas-base de 2024 a 2026. Há sete grafias de setor para cinco categorias. |
| `clausulas_reajuste` | 457 | `id_clausula` único. Há 394 instrumentos com percentual, dos quais 63 também têm valor fixo acima do limite salarial. Dois instrumentos de outros setores estão sem regra de reajuste. |
| `pisos_salariais` | 1.584 | Chave `id_instrumento + funcao`. Os 396 instrumentos têm piso para quatro categorias, incluindo as três funções da folha. |
| `clausulas_quebra_caixa` | 351 | Uma linha por instrumento. 251 têm cláusula, 100 têm ausência explícita e 45 instrumentos de Indústria de Alimentos estão sem linha. |
| `indice_inflacao` | 46 | Um registro por mês, de jan/2023 a out/2026. Todas as datas-base observadas têm índice. |
| `lojas_cliente` | 30 | `id_loja` único. As lojas ficam em 12 municípios de cinco UFs. |
| `folha_quebra_caixa` | 1.440 | Chave `id_loja + competencia + id_empregado`. São 240 empregados e 240 registros por mês, de jan a jun/2026. |

A grafia de Jaboatão dos Guararapes diverge entre o cadastro de lojas e os instrumentos. A normalização recuperou 12 vínculos. As 180 combinações de loja e competência têm exatamente uma CCT cobrindo o mês inteiro. Em 18 combinações, a CCT foi registrada após o fim da competência. A análise é retrospectiva e usa o período de vigência. As 20 CCTs aplicadas têm reajuste, piso das funções da folha e registro de quebra de caixa. Em duas delas, a ausência da cláusula é explícita.

## Etapas da pipeline

1. **Carregar.** Ler as sete abas do Excel com `openpyxl` e criar uma tabela por aba no banco local `grts_case.duckdb`, com o mesmo nome. A carga confere os cabeçalhos e grava IDs como `VARCHAR`, datas como `DATE` e valores e percentuais como `DECIMAL`. Antes de calcular os resultados, a pipeline verifica as contagens, as chaves e as datas.
2. **Padronizar.** Remover as três cópias exatas na visão de instrumentos. Normalizar caixa, acentos e espaços para cruzar município junto com UF. Mapear `Supermercado` e `SUPERMERCADOS` para `Supermercados`. Aplicar a mesma normalização às funções do piso, da folha e da regra de elegibilidade. Manter os rótulos originais disponíveis para auditoria. Registrar chaves conflitantes, regras ausentes e vínculos sem correspondência.
3. **Executar as seis consultas.** Manter as consultas comentadas em `consultas.sql` e executá-las no DuckDB local. Usar CTEs para obter uma taxa representativa por instrumento e uma CCT por loja e competência. Reutilizar essa CCT para calcular quebra de caixa e conferir o piso.
4. **Validar e exportar.** Conferir as seis saídas e reconciliar os totais com a folha. Exportar com `COPY ... TO` dois CSVs completos, um para cada painel, conforme descrito abaixo. Usar UTF-8, cabeçalhos, vírgula como separador, ponto decimal e datas no padrão `AAAA-MM-DD`. [Exportação de CSV no DuckDB](https://duckdb.org/docs/current/guides/file_formats/csv_export)
5. **Publicar.** Importar cada CSV em uma fonte de dados própria no Looker Studio. Conferir tipos, filtros, contagens e totais nos painéis. Na atualização mensal, rodar a pipeline com o Excel consolidado e reconectar cada fonte à versão vigente do CSV completo. Adicionar arquivos ao mesmo conjunto de dados acumula registros. [Upload de CSV no Looker Studio](https://docs.cloud.google.com/data-studio/upload-csv-files)

Usar no upload os arquivos gerados diretamente em `saidas/`. Se precisar consultar um CSV em uma planilha, trabalhar com uma cópia. A conferência encontrou versões em que o separador virou ponto e vírgula, as datas mudaram para `DD/MM/AAAA` e algumas taxas perderam a escala esperada.

## Execução local

No PowerShell, a partir da pasta do projeto, criar o ambiente virtual e instalar as dependências uma vez. O único arquivo de entrada da execução é o Excel.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe pipeline.py gerar
.\.venv\Scripts\python.exe pipeline.py consultar 2
```

O comando `gerar` executa as seis consultas e salva o banco e os dois CSVs na pasta `saidas/`. Use `gerar --excel arquivo_atualizado.xlsx` para processar outro Excel com a mesma estrutura. O comando `consultar` aceita as questões de 1 a 6 e lê o banco já gerado. A pasta de saída pode ser indicada com `--saida` em ambos os comandos.

## Consultas e premissas

| Questão | Regra proposta |
| --- | --- |
| **1. Mediana do mercado** | Usar ACTs e CCTs da base, com peso igual por instrumento. Nos 63 casos com faixas, selecionar o percentual da faixa salarial inferior, que cobre toda a faixa salarial observada na folha. Excluir do cálculo os dois instrumentos sem regra. Por setor e ano da data-base, retornar a contagem de instrumentos com percentual válido, mediana, P25 e P75 por percentil contínuo. |
| **2. Rede x mercado** | Usar uma linha por CCT aplicada e cruzar a mediana do mesmo setor e ano. Calcular a diferença como reajuste menos mediana, em p.p. Buscar a inflação de 12 meses no mês da data-base e calcular o ganho real em % com `100 * ((1 + reajuste/100) / (1 + inflacao_12m/100) - 1)`. |
| **3. CCT aplicável** | Partir dos pares de loja e competência presentes na folha. Cruzar CCT de Supermercados pela chave UF e município. Exigir cobertura integral do mês com início e fim inclusivos. Usar a vigência mesmo quando o registro é posterior à competência, pois a leitura é retrospectiva. Em eventual sobreposição, escolher o início de vigência mais recente, seguido pela data de registro mais recente e pelo maior ID. Sinalizar sobreposições e períodos sem cobertura integral. |
| **4. Quebra de caixa devida x paga** | Verificar elegibilidade pela função completa na lista da cláusula. Aplicar valor fixo, percentual sobre o salário base da folha ou percentual sobre o piso da função. Considerar devido zero para função inelegível ou ausência explícita de cláusula. Quando faltar CCT ou dado necessário, manter o devido em branco e marcar como não avaliado. Arredondar o devido a centavos antes de comparar. Com diferença `devido - pago`, classificar zero como correto, positiva como a menor e negativa como a maior. A premissa inicial é contar toda diferença a partir de R$ 0,01. |
| **5. Resumo por loja** | Agregar os registros avaliados por loja, UF e município. Exibir total devido, total pago, diferença líquida e quantidade de registros divergentes. Ordenar pela diferença líquida decrescente para priorizar lojas com saldo a menor. No painel, mostrar também a soma das diferenças positivas e indicar a cobertura da avaliação. |
| **6. Salário abaixo do piso** | Cruzar folha e piso da CCT aplicável pela função. Listar os registros com salário base inferior ao piso, com competência, loja, empregado, função, salário base, piso e déficit. Sinalizar piso ausente quando inviabilizar a avaliação. |

## Painéis

- **Reajustes salariais.** Usar `painel_reajustes.csv` com uma linha por CCT aplicada, combinando as questões 1 e 2. Abrir com a mediana e a quantidade de instrumentos do mercado por ano. Detalhar reajuste, diferença em p.p. e ganho real por CCT. Filtrar as CCTs da rede por UF, município e ano da data-base. A referência do setor e ano vem pré-calculada.
- **Quebra de caixa.** Usar `painel_quebra_caixa.csv` com uma linha por empregado, loja e competência. Abrir com devido, pago, valores a menor e a maior, quantidade de divergências e cobertura. Priorizar o ranking de lojas pelo valor bruto a menor, mostrar a série mensal e permitir consultar o detalhe por empregado, loja, função e CCT. A visão `v_quebra_caixa` tem a regra de cálculo e a elegibilidade para aprofundar a investigação. Filtros por UF, loja, função e competência.

No CSV de reajustes, `5.4` representa 5,4%. Os campos de taxa podem ser divididos por 100 antes de aplicar o formato de porcentagem no Looker Studio. `diferenca_pp` já está em pontos percentuais. Ao agrupar as referências de mercado por ano, usar `MAX` para exibir o valor único repetido nas linhas das CCTs. No painel de quebra de caixa, somar `valor_pago_avaliado` para comparar com o devido e `registro_divergente` para contar ocorrências. `valor_pago` conserva o pagamento original da folha.

Os dois CSVs exibem **Jaboatão dos Guararapes** para as grafias encontradas em Pernambuco. No Looker Studio, configurar IDs e `motivo_nao_avaliado` como Texto, ano e mês da data-base como dimensões numéricas, e valores e indicadores `0/1` como números. `motivo_nao_avaliado` está vazio na carga atual, que teve cobertura de 100%.

Os dois CSVs cobrem o conteúdo mínimo dos painéis. A questão 6 fica disponível no DuckDB. Os diferenciais opcionais requerem preparar dados adicionais. Para pisos, comparar o valor de operador de caixa com a mediana do setor por ano da data-base. Para quebra de caixa, converter as regras a reais para um operador de caixa de referência, usando o piso de cada instrumento como proxy do salário base quando a regra incidir sobre salário. Um panorama de mercado que inclua 2024 requer a referência da consulta 1, pois o CSV de reajustes cobre os anos das CCTs aplicadas à rede.

### Datas no Looker Studio

O conector de CSV leu `competencia` como Texto e a conversão direta no menu de tipo retornou erro. A exportação usa `AAAA-MM-DD`. Na fonte de quebra de caixa, manter `competencia` como Texto e criar o campo calculado obrigatório `competencia_data` com tipo Data. [Conversão de texto para data](https://docs.cloud.google.com/data-studio/convert-text-and-numbers-to-date-and-date--time)

```text
PARSE_DATE("%Y-%m-%d", competencia)
```

Usar `competencia_data` com granularidade Ano-Mês na série e no seletor mensal. Para controles de intervalo de datas, usar o mesmo campo com a data completa como dimensão de intervalo. No painel de reajustes, se as vigências chegarem como Texto e forem usadas como datas, criar `vigencia_inicio_data` e `vigencia_fim_data` com a mesma fórmula aplicada a `vigencia_inicio` e `vigencia_fim`. [Granularidade das datas](https://docs.cloud.google.com/data-studio/dates-and-times) · [Dimensão de intervalo de datas](https://docs.cloud.google.com/data-studio/set-report-date-ranges)

## Resultados validados e prioridades

### Quebra de caixa

De janeiro a junho de 2026, os 1.440 registros da folha tiveram cobertura de avaliação. São **R$ 166.194,94 devidos** e **R$ 161.553,50 pagos**. Houve **214 divergências (14,9%)**, com **R$ 7.564,91 a menor em 130 registros** e **R$ 2.923,47 a maior em 84 registros**. O saldo líquido foi de **R$ 4.641,44**.

- **Recife e Salvador** concentram **R$ 6.015,20 a menor (79,5%)**. Em Recife, três fiscais elegíveis receberam zero nas seis competências, somando R$ 3.375,10 a menor. Em Salvador, o devido era R$ 150,00 e os registros a menor das lojas `LJ001` e `LJ002` tiveram pagamentos de R$ 120,00 ou zero, somando R$ 2.640,00 a menor. Priorizar a revisão da parametrização da folha nesses casos.
- **Repositores** receberam R$ 2.040,00 em 18 registros de funções inelegíveis segundo as cláusulas vigentes. Revisar a rubrica e verificar eventuais regras internas.
- **Diferenças de centavos.** Os valores pagos nos 18 registros com diferença de R$ 0,01 coincidem com o devido truncado a duas casas. Confirmar o método de cálculo configurado na folha. A contagem documentada usa o arredondamento e a tolerância da consulta 4.

### Reajustes e piso salarial

- **Reajustes.** Das 20 CCTs, 14 ficaram abaixo da mediana do setor, sendo seis de oito com data-base de 2025 e oito de 12 com data-base de 2026. Todas tiveram ganho real, de 0,03% a 1,80%. A mediana foi de 5,2% em 2025 (46 instrumentos) e 5,5% em 2026 (47 instrumentos).
- **Praças para a negociação.** Caruaru ficou 0,80 p.p. abaixo em 2025 e 0,90 p.p. abaixo em 2026. Vitória da Conquista e Feira de Santana também ficaram abaixo nos dois anos. Usar esses recortes para preparar a próxima negociação. Como teste de sensibilidade, excluir as CCTs usadas pela rede elevou a mediana de 2026 para 5,6% e manteve 14 CCTs abaixo. O painel usa a mediana do setor e ano da consulta 1.
- **Piso salarial.** Encaminhar à revisão da folha o caso da consulta 6 na loja `LJ015`, em Jaboatão dos Guararapes. Um operador ficou R$ 85,00 abaixo do piso em cada uma das seis competências, totalizando R$ 510,00.

Para confirmar as causas das divergências e verificar regularizações após junho, solicitar memória de cálculo, parâmetros da rubrica, datas de fechamento e lançamentos retroativos ou complementares. Para medir o reajuste efetivamente aplicado por empregado, solicitar o histórico salarial antes e depois do reajuste e os eventos salariais correspondentes.

## Validação dos painéis e apresentação

Os dois CSVs foram conferidos linha a linha com o DuckDB. Após importar no Looker Studio, reconciliar os totais e testar os filtros. Sem filtros, o painel de quebra de caixa deve manter 1.440 registros e os totais acima, inclusive o saldo líquido de R$ 4.641,44 na soma por loja e por mês. O painel de reajustes deve manter 20 CCTs distintas e as referências anuais da consulta 1.

Validar `competencia_data` em uma tabela de contagem sem filtros. A série deve mostrar os seis meses de janeiro a junho de 2026 em ordem cronológica, com 240 registros em cada mês e nenhuma data vazia.

Abrir os dois painéis pelos links de visualização no navegador do computador da banca. Antes da apresentação, testar os links com permissões de visualizador e conferir se os gráficos e filtros carregam. Usar o DuckDB na preparação dos dados e na execução do `consultas.sql` para a demonstração das consultas. [Links e permissões de visualização](https://docs.cloud.google.com/data-studio/get-a-link-to-your-report)
