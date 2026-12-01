import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from ingestion.contrato import CONTRATO, ContratoInvalido, aplicar_contrato


def test_formatos_de_2022_e_2025_saem_com_schema_identico_e_mesmos_valores(tmp_path):
    """Protege contra o erro cpp_type do BigQuery (INT64 x DOUBLE) e o contrato mudar valores."""
    formato_2022 = pa.table(
        {
            "VendorID": pa.array([2], pa.int64()),
            "passenger_count": pa.array([1.0], pa.float64()),
            "airport_fee": pa.array([0.0], pa.float64()),
        }
    )
    formato_2025 = pa.table(
        {
            "VendorID": pa.array([1], pa.int32()),
            "passenger_count": pa.array([3], pa.int64()),
            "Airport_fee": pa.array([1.75], pa.float64()),
            "cbd_congestion_fee": pa.array([0.75], pa.float64()),
        }
    )
    saidas = []
    for nome, tabela in [("2022", formato_2022), ("2025", formato_2025)]:
        pq.write_table(tabela, tmp_path / f"{nome}.parquet")
        aplicar_contrato(tmp_path / f"{nome}.parquet", tmp_path / f"{nome}-contrato.parquet")
        saidas.append(pq.read_table(tmp_path / f"{nome}-contrato.parquet"))

    assert saidas[0].schema == saidas[1].schema == CONTRATO
    colunas = ["vendorid", "passenger_count", "airport_fee", "cbd_congestion_fee", "request_source"]
    assert pa.concat_tables(saidas).select(colunas).to_pylist() == [
        {
            "vendorid": 2,
            "passenger_count": 1.0,
            "airport_fee": 0.0,
            "cbd_congestion_fee": None,
            "request_source": None,
        },
        {
            "vendorid": 1,
            "passenger_count": 3.0,
            "airport_fee": 1.75,
            "cbd_congestion_fee": 0.75,
            "request_source": None,
        },
    ]


def test_coluna_fora_do_contrato_falha(tmp_path):
    """Protege contra a TLC criar uma coluna nova e ela sumir em silêncio do bruto."""
    pq.write_table(pa.table({"VendorID": [1], "coluna_nova": [9.9]}), tmp_path / "mes.parquet")

    with pytest.raises(ContratoInvalido, match="coluna_nova"):
        aplicar_contrato(tmp_path / "mes.parquet", tmp_path / "saida.parquet")
