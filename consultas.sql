-- Padronização das chaves. As tabelas de origem preservam os rótulos recebidos.
CREATE OR REPLACE MACRO normalizar_texto(valor) AS
    NULLIF(trim(regexp_replace(lower(strip_accents(valor)), '\s+', ' ', 'g')), '');

-- Rótulo comum aos dois CSVs para as grafias observadas em Pernambuco.
CREATE OR REPLACE MACRO nome_municipio_exportacao(uf, municipio) AS
    CASE
        WHEN normalizar_texto(uf) = 'pe'
            AND normalizar_texto(municipio) = 'jaboatao dos guararapes'
            THEN 'Jaboatão dos Guararapes'
        ELSE municipio
    END;

CREATE OR REPLACE MACRO nome_setor(valor) AS
    CASE normalizar_texto(valor)
        WHEN 'supermercado' THEN 'Supermercados'
        WHEN 'supermercados' THEN 'Supermercados'
        WHEN 'comercio varejista' THEN 'Comércio Varejista'
        WHEN 'farmacias' THEN 'Farmácias'
        WHEN 'industria de alimentos' THEN 'Indústria de Alimentos'
        WHEN 'postos de combustiveis' THEN 'Postos de Combustíveis'
        ELSE normalizar_texto(valor)
    END;

CREATE OR REPLACE VIEW v_instrumentos AS
WITH instrumentos_distintos AS (
    SELECT DISTINCT * FROM instrumentos
)
SELECT
    *,
    nome_setor(setor) AS setor_padronizado,
    normalizar_texto(municipio) AS municipio_chave
FROM instrumentos_distintos;

CREATE OR REPLACE VIEW v_pisos AS
SELECT *, normalizar_texto(funcao) AS funcao_chave
FROM pisos_salariais;

-- Uma taxa por instrumento. Havendo faixas, representa a primeira faixa percentual.
CREATE OR REPLACE VIEW v_reajustes AS
SELECT id_instrumento, percentual_reajuste AS reajuste
FROM clausulas_reajuste
WHERE normalizar_texto(tipo_reajuste) = 'percentual'
    AND percentual_reajuste IS NOT NULL
QUALIFY row_number() OVER (
    PARTITION BY id_instrumento
    ORDER BY faixa_salarial_ate ASC NULLS LAST, id_clausula
) = 1;

-- Questão 1. Benchmark de ACTs e CCTs, com um voto por instrumento e interpolação contínua.
CREATE OR REPLACE VIEW q1_mediana_mercado AS
SELECT
    i.setor_padronizado AS setor,
    i.ano_data_base,
    count(*) AS qtd_instrumentos,
    median(r.reajuste::DOUBLE)::DECIMAL(14, 6) AS mediana_reajuste,
    quantile_cont(r.reajuste::DOUBLE, 0.25)::DECIMAL(14, 6) AS percentil_25,
    quantile_cont(r.reajuste::DOUBLE, 0.75)::DECIMAL(14, 6) AS percentil_75
FROM v_instrumentos AS i
JOIN v_reajustes AS r USING (id_instrumento)
GROUP BY i.setor_padronizado, i.ano_data_base
ORDER BY setor, i.ano_data_base;

-- Vigência inclusiva no mês inteiro. A data de registro só atua no desempate.
CREATE OR REPLACE VIEW v_cct_loja_competencia AS
WITH lojas_mes AS (
    SELECT DISTINCT id_loja, competencia
    FROM folha_quebra_caixa
)
SELECT
    p.id_loja,
    p.competencia,
    i.id_instrumento,
    count(i.id_instrumento) OVER (
        PARTITION BY p.id_loja, p.competencia
    ) AS qtd_ccts_candidatas
FROM lojas_mes AS p
LEFT JOIN lojas_cliente AS l USING (id_loja)
LEFT JOIN v_instrumentos AS i
    ON nome_setor(l.setor) = 'Supermercados'
    AND i.setor_padronizado = 'Supermercados'
    AND normalizar_texto(i.tipo_instrumento) = 'cct'
    AND upper(trim(i.uf)) = upper(trim(l.uf))
    AND i.municipio_chave = normalizar_texto(l.municipio)
    AND i.vigencia_inicio <= date_trunc('month', p.competencia)
    AND i.vigencia_fim >= last_day(p.competencia)
QUALIFY row_number() OVER (
    PARTITION BY p.id_loja, p.competencia
    ORDER BY i.vigencia_inicio DESC NULLS LAST,
        i.data_registro DESC NULLS LAST,
        i.id_instrumento DESC NULLS LAST
) = 1;

CREATE OR REPLACE VIEW v_rede_mercado AS
WITH ccts_rede AS (
    SELECT DISTINCT id_instrumento
    FROM v_cct_loja_competencia
    WHERE id_instrumento IS NOT NULL
)
SELECT
    i.id_instrumento,
    i.uf,
    i.municipio,
    i.setor_padronizado AS setor,
    i.ano_data_base,
    i.mes_data_base,
    i.vigencia_inicio,
    i.vigencia_fim,
    r.reajuste,
    m.mediana_reajuste AS mediana_setor,
    r.reajuste - m.mediana_reajuste AS diferenca_pp,
    inf.inflacao_acumulada_12m_pct AS inflacao_12m,
    (
        100 * ((100 + r.reajuste) / nullif(100 + inf.inflacao_acumulada_12m_pct, 0) - 1)
    )::DECIMAL(14, 6) AS ganho_real,
    m.qtd_instrumentos AS qtd_instrumentos_mercado,
    m.percentil_25,
    m.percentil_75
FROM ccts_rede AS c
JOIN v_instrumentos AS i USING (id_instrumento)
LEFT JOIN v_reajustes AS r USING (id_instrumento)
LEFT JOIN q1_mediana_mercado AS m
    ON m.setor = i.setor_padronizado AND m.ano_data_base = i.ano_data_base
LEFT JOIN indice_inflacao AS inf
    ON inf.mes_referencia = make_date(i.ano_data_base, i.mes_data_base, 1);

-- Questão 2. Ganho real deflacionado pelo índice de 12 meses no mês da data-base.
CREATE OR REPLACE VIEW q2_rede_mercado AS
SELECT municipio, ano_data_base, reajuste, mediana_setor, diferenca_pp, inflacao_12m, ganho_real
FROM v_rede_mercado
ORDER BY ano_data_base, municipio, id_instrumento;

-- Questão 3. Um resultado para cada loja e competência, inclusive quando não há CCT.
CREATE OR REPLACE VIEW q3_cct_aplicavel AS
SELECT id_loja, competencia, id_instrumento
FROM v_cct_loja_competencia
ORDER BY id_loja, competencia;

CREATE OR REPLACE VIEW v_folha_contexto AS
WITH folha_normalizada AS (
    SELECT *, normalizar_texto(funcao) AS funcao_chave
    FROM folha_quebra_caixa
)
SELECT
    f.competencia,
    f.id_loja,
    l.nome_loja,
    l.uf,
    l.municipio,
    f.id_empregado,
    f.funcao,
    f.funcao_chave,
    c.id_instrumento,
    f.salario_base,
    p.valor_piso,
    f.valor_quebra_caixa_pago AS valor_pago
FROM folha_normalizada AS f
JOIN v_cct_loja_competencia AS c USING (id_loja, competencia)
LEFT JOIN lojas_cliente AS l USING (id_loja)
LEFT JOIN v_pisos AS p
    ON p.id_instrumento = c.id_instrumento AND p.funcao_chave = f.funcao_chave;

CREATE OR REPLACE VIEW v_quebra_caixa AS
WITH regras AS (
    SELECT
        f.*,
        normalizar_texto(c.possui_clausula) AS possui_clausula,
        normalizar_texto(c.base_calculo) AS base_calculo,
        c.percentual_quebra_caixa,
        c.valor_fixo_quebra_caixa,
        list_contains(
            list_transform(string_split(c.funcoes_elegiveis, ';'), lambda item: normalizar_texto(item)),
            f.funcao_chave
        ) AS funcao_elegivel
    FROM v_folha_contexto AS f
    LEFT JOIN clausulas_quebra_caixa AS c USING (id_instrumento)
),
diferencas AS (
    SELECT
        *,
        (
            CASE
                WHEN id_instrumento IS NULL OR valor_pago IS NULL THEN NULL
                WHEN possui_clausula = 'nao' THEN 0
                WHEN possui_clausula IS DISTINCT FROM 'sim' OR funcao_elegivel IS NULL THEN NULL
                WHEN NOT funcao_elegivel THEN 0
                WHEN base_calculo = 'valor fixo' THEN valor_fixo_quebra_caixa
                WHEN base_calculo = 'salario base' THEN salario_base * percentual_quebra_caixa * 0.01
                WHEN base_calculo = 'piso da funcao' THEN valor_piso * percentual_quebra_caixa * 0.01
            END
        ) AS devido_sem_arredondar,
        round(devido_sem_arredondar, 2)::DECIMAL(18, 2) AS valor_devido
    FROM regras
)
SELECT
    *,
    valor_devido - valor_pago AS diferenca,
    CASE
        WHEN diferenca IS NULL THEN 'não avaliado'
        WHEN diferenca > 0 THEN 'a menor'
        WHEN diferenca < 0 THEN 'a maior'
        ELSE 'correto'
    END AS situacao,
    CASE
        WHEN valor_devido IS NOT NULL THEN NULL
        WHEN id_instrumento IS NULL THEN 'CCT ausente'
        WHEN valor_pago IS NULL THEN 'Valor pago ausente'
        WHEN possui_clausula IS NULL THEN 'Regra de quebra de caixa ausente'
        WHEN possui_clausula <> 'sim' THEN 'Indicador de cláusula inválido'
        WHEN funcao_elegivel IS NULL THEN 'Função ou lista de elegibilidade ausente'
        WHEN base_calculo = 'salario base' AND salario_base IS NULL THEN 'Salário base ausente'
        WHEN base_calculo = 'piso da funcao' AND valor_piso IS NULL THEN 'Piso da função ausente'
        ELSE 'Base de cálculo ou valor da regra ausente ou inválido'
    END AS motivo_nao_avaliado
FROM diferencas;

-- Questão 4. Diferenças a partir de um centavo contam após arredondar o valor devido.
CREATE OR REPLACE VIEW q4_quebra_caixa AS
SELECT competencia, id_loja, id_empregado, funcao, valor_devido, valor_pago, diferenca, situacao
FROM v_quebra_caixa
ORDER BY competencia, id_loja, id_empregado;

-- Questão 5. Usar o mesmo conjunto avaliado para os dois totais comparáveis.
CREATE OR REPLACE VIEW q5_resumo_loja AS
SELECT
    id_loja,
    uf,
    municipio,
    sum(valor_devido) AS total_devido,
    sum(valor_pago) FILTER (WHERE diferenca IS NOT NULL) AS total_pago,
    sum(diferenca) AS diferenca,
    count(*) FILTER (WHERE diferenca <> 0) AS qtd_registros_divergentes
FROM v_quebra_caixa
GROUP BY id_loja, uf, municipio
ORDER BY diferenca DESC NULLS LAST, id_loja;

-- Questão 6. Piso para a função exata dentro da CCT vigente.
CREATE OR REPLACE VIEW q6_abaixo_piso AS
SELECT
    competencia,
    id_loja,
    id_empregado,
    funcao,
    salario_base,
    valor_piso,
    valor_piso - salario_base AS deficit
FROM v_folha_contexto
WHERE salario_base < valor_piso
ORDER BY competencia, id_loja, id_empregado;
