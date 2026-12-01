"""Carrega o Excel do case, executa as seis consultas e gera os CSVs dos painéis."""

from argparse import ArgumentParser
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory
import sys

import duckdb
from openpyxl import load_workbook


PROJETO = Path(__file__).resolve().parent
EXCEL = PROJETO / "Case GRTS Digital - Reajustes e Quebra de Caixa.xlsx"
BANCO = "grts_case.duckdb"
MOEDA = "DECIMAL(18, 2)"
TAXA = "DECIMAL(9, 4)"

ESQUEMAS = {
    "instrumentos": {
        "id_instrumento": "VARCHAR",
        "codigo_registro": "VARCHAR",
        "tipo_instrumento": "VARCHAR",
        "setor": "VARCHAR",
        "uf": "VARCHAR",
        "municipio": "VARCHAR",
        "sindicato_laboral": "VARCHAR",
        "parte_empregadora": "VARCHAR",
        "ano_data_base": "INTEGER",
        "mes_data_base": "INTEGER",
        "vigencia_inicio": "DATE",
        "vigencia_fim": "DATE",
        "data_registro": "DATE",
    },
    "clausulas_reajuste": {
        "id_clausula": "VARCHAR",
        "id_instrumento": "VARCHAR",
        "faixa_salarial_ate": MOEDA,
        "tipo_reajuste": "VARCHAR",
        "percentual_reajuste": TAXA,
        "valor_fixo_reajuste": MOEDA,
    },
    "pisos_salariais": {
        "id_instrumento": "VARCHAR",
        "funcao": "VARCHAR",
        "valor_piso": MOEDA,
    },
    "clausulas_quebra_caixa": {
        "id_instrumento": "VARCHAR",
        "possui_clausula": "VARCHAR",
        "base_calculo": "VARCHAR",
        "percentual_quebra_caixa": TAXA,
        "valor_fixo_quebra_caixa": MOEDA,
        "funcoes_elegiveis": "VARCHAR",
        "permite_desconto_diferencas": "VARCHAR",
        "exige_conferencia_presencial": "VARCHAR",
    },
    "indice_inflacao": {
        "mes_referencia": "DATE",
        "inflacao_acumulada_12m_pct": TAXA,
    },
    "lojas_cliente": {
        "id_loja": "VARCHAR",
        "nome_loja": "VARCHAR",
        "uf": "VARCHAR",
        "municipio": "VARCHAR",
        "setor": "VARCHAR",
        "data_inauguracao": "DATE",
    },
    "folha_quebra_caixa": {
        "competencia": "DATE",
        "id_loja": "VARCHAR",
        "id_empregado": "VARCHAR",
        "funcao": "VARCHAR",
        "salario_base": MOEDA,
        "valor_quebra_caixa_pago": MOEDA,
    },
}

CHAVES = {
    "v_instrumentos": ("id_instrumento",),
    "clausulas_reajuste": ("id_clausula",),
    "v_pisos": ("id_instrumento", "funcao_chave"),
    "clausulas_quebra_caixa": ("id_instrumento",),
    "indice_inflacao": ("mes_referencia",),
    "lojas_cliente": ("id_loja",),
    "folha_quebra_caixa": ("id_loja", "competencia", "id_empregado"),
}

CONSULTAS = (
    "q1_mediana_mercado",
    "q2_rede_mercado",
    "q3_cct_aplicavel",
    "q4_quebra_caixa",
    "q5_resumo_loja",
    "q6_abaixo_piso",
)

EXPORTACOES = {
    "painel_reajustes.csv": """
        SELECT * REPLACE (nome_municipio_exportacao(uf, municipio) AS municipio)
        FROM v_rede_mercado
        ORDER BY ano_data_base, municipio, id_instrumento
    """,
    "painel_quebra_caixa.csv": """
        SELECT
            competencia, id_loja, nome_loja, uf,
            nome_municipio_exportacao(uf, municipio) AS municipio,
            id_empregado, funcao, id_instrumento,
            valor_devido, valor_pago, diferenca, situacao, motivo_nao_avaliado,
            CASE WHEN diferenca IS NOT NULL THEN valor_pago END AS valor_pago_avaliado,
            CASE WHEN diferenca > 0 THEN diferenca ELSE 0 END AS valor_a_menor,
            CASE WHEN diferenca < 0 THEN -diferenca ELSE 0 END AS valor_a_maior,
            (diferenca IS NOT NULL)::INTEGER AS registro_avaliado,
            coalesce(diferenca <> 0, false)::INTEGER AS registro_divergente
        FROM v_quebra_caixa
        ORDER BY competencia, id_loja, id_empregado
    """,
}
ARQUIVOS = (BANCO, *EXPORTACOES)


def carregar_excel(conexao, caminho):
    pasta = load_workbook(caminho, read_only=True, data_only=True)
    try:
        for nome, esquema in ESQUEMAS.items():
            if nome not in pasta:
                raise RuntimeError(f"Aba obrigatória ausente: {nome}")

            linhas = pasta[nome].values
            cabecalho = next(linhas, ())
            if tuple(esquema) != tuple(cabecalho):
                raise RuntimeError(f"As colunas da aba {nome} divergem do esquema esperado.")

            colunas = ", ".join(f"{coluna} {tipo}" for coluna, tipo in esquema.items())
            parametros = ", ".join("?" for _ in esquema)
            conexao.execute(f"CREATE TABLE {nome} ({colunas})")
            dados = [linha for linha in linhas if any(valor is not None for valor in linha)]
            if dados:
                conexao.executemany(f"INSERT INTO {nome} VALUES ({parametros})", dados)

            carregadas = conexao.execute(f"SELECT count(*) FROM {nome}").fetchone()[0]
            if carregadas != len(dados):
                raise RuntimeError(f"Contagem divergente na carga da aba {nome}.")
            print(f"Carga | {nome}: {carregadas}")
    finally:
        pasta.close()


def validar_chaves_e_datas(conexao):
    for tabela, chaves in CHAVES.items():
        agrupamento = ", ".join(chaves)
        vazios = " OR ".join(f"nullif(trim({chave}::VARCHAR), '') IS NULL" for chave in chaves)
        erro = conexao.execute(f"""
            SELECT {agrupamento}
            FROM {tabela}
            GROUP BY {agrupamento}
            HAVING count(*) > 1 OR {vazios}
            LIMIT 1
        """).fetchone()
        if erro:
            raise RuntimeError(f"Chave vazia ou duplicada em {tabela}: {erro}")

    erro_de_data = conexao.execute("""
        SELECT
            EXISTS (
                FROM v_instrumentos
                WHERE ano_data_base IS NULL OR ano_data_base NOT BETWEEN 1 AND 9999
                    OR mes_data_base IS NULL OR mes_data_base NOT BETWEEN 1 AND 12
                    OR vigencia_inicio IS NULL OR vigencia_fim IS NULL
                    OR vigencia_inicio > vigencia_fim
            )
            OR EXISTS (FROM folha_quebra_caixa WHERE day(competencia) <> 1)
            OR EXISTS (FROM indice_inflacao WHERE day(mes_referencia) <> 1)
    """).fetchone()[0]
    if erro_de_data:
        raise RuntimeError("Data-base ou vigência inválida, ou competência/índice fora do início do mês.")


def executar_e_validar(conexao):
    for numero, nome in enumerate(CONSULTAS, start=1):
        linhas = conexao.execute(f"SELECT * FROM {nome}").fetchall()
        print(f"Consulta {numero} | {len(linhas)} linhas")

    folha = conexao.execute("""
        SELECT count(*), sum(valor_quebra_caixa_pago) FROM folha_quebra_caixa
    """).fetchone()
    analise = conexao.execute("""
        SELECT count(*), sum(valor_pago) FROM q4_quebra_caixa
    """).fetchone()
    if analise != folha:
        raise RuntimeError("A análise de quebra de caixa diverge da contagem ou do total pago da folha.")

    detalhe = conexao.execute("""
        SELECT sum(valor_devido), sum(valor_pago), sum(diferenca),
            count(*) FILTER (WHERE diferenca <> 0)
        FROM q4_quebra_caixa
        WHERE diferenca IS NOT NULL
    """).fetchone()
    lojas = conexao.execute("""
        SELECT sum(total_devido), sum(total_pago), sum(diferenca),
            coalesce(sum(qtd_registros_divergentes), 0)
        FROM q5_resumo_loja
    """).fetchone()
    if detalhe != lojas:
        raise RuntimeError("O resumo por loja diverge dos registros avaliados na folha.")

    for descricao, total in conexao.execute("""
        SELECT 'Duplicatas exatas de instrumentos',
            (SELECT count(*) FROM instrumentos) - (SELECT count(*) FROM v_instrumentos)
        UNION ALL
        SELECT 'Instrumentos sem percentual de reajuste', count(*)
        FROM v_instrumentos AS i ANTI JOIN v_reajustes AS r USING (id_instrumento)
        UNION ALL
        SELECT 'Instrumentos sem registro de quebra de caixa', count(*)
        FROM v_instrumentos AS i ANTI JOIN clausulas_quebra_caixa AS c USING (id_instrumento)
        UNION ALL
        SELECT 'Lojas e competências sem CCT', count(*)
        FROM v_cct_loja_competencia WHERE qtd_ccts_candidatas = 0
        UNION ALL
        SELECT 'Lojas e competências com sobreposição de CCTs', count(*)
        FROM v_cct_loja_competencia WHERE qtd_ccts_candidatas > 1
        UNION ALL
        SELECT 'CCTs aplicadas com dados incompletos para comparar reajuste', count(*)
        FROM v_rede_mercado WHERE ganho_real IS NULL OR mediana_setor IS NULL
        UNION ALL
        SELECT 'Registros sem avaliação da quebra de caixa', count(*)
        FROM v_quebra_caixa WHERE motivo_nao_avaliado IS NOT NULL
        UNION ALL
        SELECT 'Registros sem avaliação de piso', count(*)
        FROM v_folha_contexto WHERE valor_piso IS NULL OR salario_base IS NULL
    """).fetchall():
        print(f"Auditoria | {descricao}: {total}")


def publicar(temporario, saida):
    trava = saida / ".geracao.lock"
    try:
        with trava.open("x"):
            pass
    except FileExistsError as erro:
        raise RuntimeError(f"Há uma publicação em curso em {saida}.") from erro

    try:
        anterior = temporario / "anterior"
        anterior.mkdir()
        for nome in ARQUIVOS:
            if (saida / nome).exists():
                copy2(saida / nome, anterior / nome)

        publicados = []
        try:
            for nome in ARQUIVOS:
                (temporario / nome).replace(saida / nome)
                publicados.append(nome)
        except OSError:
            for nome in reversed(publicados):
                if (anterior / nome).exists():
                    (anterior / nome).replace(saida / nome)
                else:
                    (saida / nome).unlink()
            raise
    finally:
        trava.unlink()


def gerar(excel, saida):
    saida.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".geracao-", dir=saida) as temporario_str:
        temporario = Path(temporario_str)
        with duckdb.connect(str(temporario / BANCO)) as conexao:
            conexao.begin()
            carregar_excel(conexao, excel)
            conexao.execute((PROJETO / "consultas.sql").read_text(encoding="utf-8"))
            validar_chaves_e_datas(conexao)
            executar_e_validar(conexao)
            conexao.commit()
            for nome, consulta in EXPORTACOES.items():
                caminho = (temporario / nome).as_posix().replace("'", "''")
                conexao.execute(f"""
                    COPY ({consulta}) TO '{caminho}'
                    (FORMAT CSV, HEADER TRUE, DELIMITER ',', DATEFORMAT '%Y-%m-%d')
                """)
        publicar(temporario, saida)

    print(f"Saídas geradas em {saida}")


def main():
    parser = ArgumentParser(description=__doc__)
    comandos = parser.add_subparsers(dest="comando", required=True)

    geracao = comandos.add_parser("gerar", help="Executa a pipeline completa.")
    geracao.add_argument("--excel", type=Path, default=EXCEL)
    geracao.add_argument("--saida", type=Path, default=PROJETO / "saidas")

    consulta = comandos.add_parser("consultar", help="Exibe uma consulta do banco já gerado.")
    consulta.add_argument("questao", type=int, choices=range(1, len(CONSULTAS) + 1))
    consulta.add_argument("--limite", type=int, default=20)
    consulta.add_argument("--saida", type=Path, default=PROJETO / "saidas")

    args = parser.parse_args()
    saida = args.saida.expanduser().resolve()
    try:
        if args.comando == "gerar":
            gerar(args.excel.expanduser().resolve(), saida)
        else:
            if args.limite < 1:
                consulta.error("--limite deve ser positivo.")
            tabela = CONSULTAS[args.questao - 1]
            with duckdb.connect(str(saida / BANCO), read_only=True) as conexao:
                conexao.sql(f"SELECT * FROM {tabela}").show(max_rows=args.limite)
    except (duckdb.Error, RuntimeError, OSError) as erro:
        print(f"Erro na pipeline: {erro}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
