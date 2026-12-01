"""Tests end-to-end de CLI, inmutabilidad de inbox/ e idempotencia byte a byte."""

import subprocess
import sys
from pathlib import Path

from omnesia_classifier.cli import main


def _write_doc(
    directory: Path,
    filename: str,
    *,
    doc_type: str,
    mrn: str,
    doc_date: str,
    nif: str,
    client: str,
    note: str | None = None,
    extra: str = "",
) -> Path:
    lines = [
        "=== DOCUMENTO ADUANERO ===",
        f"TIPO: {doc_type}",
        f"MRN: {mrn}",
        f"FECHA: {doc_date}",
        f"NIF-CLIENTE: {nif}",
        f"CLIENTE: {client}",
    ]
    if note is not None:
        lines.append(f"NOTA: {note}")
    if extra:
        lines.append(extra)
    path = directory / filename
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _snapshot_tree(root: Path) -> dict[str, bytes]:
    """Captura un mapa determinista {ruta_relativa: bytes_exactos} de un árbol."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _populate_sample_inbox(inbox_dir: Path) -> None:
    inbox_dir.mkdir(parents=True, exist_ok=True)

    # Expediente completo con rectificación, duplicado exacto y alias CMR/FRA
    _write_doc(
        inbox_dir,
        "DUA_26ES13YWB77MXATXKP_20260615_75502037Y.txt",
        doc_type="DUA",
        mrn="26ES13YWB77MXATXKP",
        doc_date="2026-06-15",
        nif="75502037Y",
        client="Aceites del Sur, S.L.",
    )
    _write_doc(
        inbox_dir,
        "DUA_26ES13YWB77MXATXKP_20260615_75502037Y_copia.txt",
        doc_type="DUA",
        mrn="26ES13YWB77MXATXKP",
        doc_date="2026-06-15",
        nif="75502037Y",
        client="Aceites del Sur, S.L.",
    )
    _write_doc(
        inbox_dir,
        "DUA_26ES13YWB77MXATXKP_20260615_75502037Y (1).txt",
        doc_type="DUA",
        mrn="26ES13YWB77MXATXKP",
        doc_date="2026-06-15",
        nif="75502037Y",
        client="Aceites del Sur, S.L.",
        note="RECTIFICACION",
        extra="VALOR: 18500 EUR",
    )
    _write_doc(
        inbox_dir,
        "FRA_26ES13YWB77MXATXKP_20260615_75502037Y.txt",
        doc_type="FRA",
        mrn="26ES13YWB77MXATXKP",
        doc_date="2026-06-15",
        nif="75502037Y",
        client="Aceites del Sur, S.L.",
    )
    _write_doc(
        inbox_dir,
        "PACKING_26ES13YWB77MXATXKP_20260615_75502037Y.txt",
        doc_type="PACKINGLIST",
        mrn="26ES13YWB77MXATXKP",
        doc_date="2026-06-15",
        nif="75502037Y",
        client="Aceites del Sur, S.L.",
    )
    _write_doc(
        inbox_dir,
        "CMR_26ES13YWB77MXATXKP_20260615_75502037Y.txt",
        doc_type="CMR",
        mrn="26ES13YWB77MXATXKP",
        doc_date="2026-06-15",
        nif="75502037Y",
        client="Aceites del Sur, S.L.",
    )

    # Expediente incompleto
    _write_doc(
        inbox_dir,
        "CERTIFICADO ORIGEN_26ESHGDBTXVL72JJAP_20260412_44582623K.txt",
        doc_type="CERTIFICADO ORIGEN",
        mrn="26ESHGDBTXVL72JJAP",
        doc_date="2026-04-12",
        nif="44582623K",
        client="Logística Ibérica S.A.",
    )

    # Archivos descartados e inválidos
    (inbox_dir / ".DS_Store").write_bytes(b"\x00\x01\x02")
    (inbox_dir / "notas_reunion.txt").write_text("Pendiente revisar tarifas\n", encoding="utf-8")
    _write_doc(
        inbox_dir,
        "DUA_futuro.txt",
        doc_type="DUA",
        mrn="26ES13YWB77MXATXKP",
        doc_date="2027-01-15",
        nif="75502037Y",
        client="Aceites del Sur, S.L.",
    )


def test_cli_idempotency_and_inbox_immutability(tmp_path: Path) -> None:
    inbox_dir = tmp_path / "inbox"
    output_dir = tmp_path / "archivo"
    report_path = tmp_path / "informe.md"
    _populate_sample_inbox(inbox_dir)

    inbox_before = _snapshot_tree(inbox_dir)

    cli_args = [
        "--inbox",
        str(inbox_dir),
        "--output",
        str(output_dir),
        "--report",
        str(report_path),
        "--reference-date",
        "2026-11-30",
    ]

    # Primera ejecución
    assert main(cli_args) == 0
    archive_after_first = _snapshot_tree(output_dir)
    report_after_first = report_path.read_bytes()
    mtimes_after_first = {
        path.relative_to(output_dir).as_posix(): path.stat().st_mtime_ns
        for path in output_dir.rglob("*")
        if path.is_file()
    }
    report_mtime_first = report_path.stat().st_mtime_ns

    # Segunda ejecución consecutiva
    assert main(cli_args) == 0
    inbox_after_second = _snapshot_tree(inbox_dir)
    archive_after_second = _snapshot_tree(output_dir)
    report_after_second = report_path.read_bytes()
    mtimes_after_second = {
        path.relative_to(output_dir).as_posix(): path.stat().st_mtime_ns
        for path in output_dir.rglob("*")
        if path.is_file()
    }
    report_mtime_second = report_path.stat().st_mtime_ns

    # 1. inbox/ intacto byte a byte
    assert inbox_after_second == inbox_before

    # 2. Árbol de archivo/ idéntico y sin reescrituras innecesarias
    assert archive_after_second == archive_after_first
    assert mtimes_after_second == mtimes_after_first
    assert set(archive_after_second) == {
        "Aceites_del_Sur_SL/26ES13YWB77MXATXKP/DUA.txt",
        "Aceites_del_Sur_SL/26ES13YWB77MXATXKP/DUA_v2.txt",
        "Aceites_del_Sur_SL/26ES13YWB77MXATXKP/FACTURA.txt",
        "Aceites_del_Sur_SL/26ES13YWB77MXATXKP/PACKING.txt",
        "Aceites_del_Sur_SL/26ES13YWB77MXATXKP/TRANSPORTE.txt",
        "Logistica_Iberica_SA/26ESHGDBTXVL72JJAP/CERTORIGEN.txt",
    }

    # 3. informe.md idéntico byte a byte y sin reescritura innecesaria
    assert report_after_second == report_after_first
    assert report_mtime_second == report_mtime_first

    report_text = report_after_second.decode("utf-8")
    assert "**Fecha de referencia:** 2026-11-30" in report_text
    assert "**Total de archivos analizados:** 10" in report_text
    assert "**Documentos archivados:** 6" in report_text
    assert "**Total de expedientes:** 2 (1 completos, 1 incompletos)" in report_text
    assert "DUA (v1, v2), FACTURA, PACKING, TRANSPORTE" in report_text
    assert "| Aceites del Sur, S.L. | 26ES13YWB77MXATXKP | Completo | DUA (v1, v2), FACTURA, PACKING, TRANSPORTE | - |" in report_text
    assert "| Logística Ibérica S.A. | 26ESHGDBTXVL72JJAP | Incompleto | CERTORIGEN | DUA, FACTURA, PACKING |" in report_text


def test_python_module_entrypoint_executes_cleanly(tmp_path: Path) -> None:
    inbox_dir = tmp_path / "inbox"
    output_dir = tmp_path / "archivo"
    report_path = tmp_path / "informe.md"
    _populate_sample_inbox(inbox_dir)

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "omnesia_classifier",
            "--inbox",
            str(inbox_dir),
            "--output",
            str(output_dir),
            "--report",
            str(report_path),
            "--reference-date",
            "2026-11-30",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert report_path.exists()
    assert (output_dir / "Aceites_del_Sur_SL" / "26ES13YWB77MXATXKP" / "DUA.txt").exists()
