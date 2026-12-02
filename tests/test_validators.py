"""Tests unitarios de validadores y reglas puras de dominio."""

from datetime import date
from pathlib import Path

import pytest

from omnesia_classifier.domain.models import (
    ArchivedDocument,
    Document,
    DocumentType,
    DossierStatus,
)
from omnesia_classifier.domain.rules import (
    build_dossiers,
    evaluate_dossier_status,
    has_copy_suffix,
    normalize_client_name,
    resolve_document_group,
)
from omnesia_classifier.domain.validators import (
    extract_document_type_from_filename,
    is_valid_client,
    is_valid_mrn,
    is_valid_nif,
    normalize_document_type,
    parse_and_validate_date,
)


def _make_document(
    *,
    filename: str = "DUA_26ES13YWB77MXATXKP_20260615_75502037Y.txt",
    doc_type: DocumentType = DocumentType.DUA,
    mrn: str = "26ES13YWB77MXATXKP",
    doc_date: date = date(2026, 6, 15),
    nif_client: str = "75502037Y",
    client_name: str = "Aceites del Sur, S.L.",
    sha256: str = "a" * 64,
    note: str | None = None,
) -> Document:
    return Document(
        source_path=Path(filename),
        doc_type=doc_type,
        mrn=mrn,
        doc_date=doc_date,
        nif_client=nif_client,
        client_name=client_name,
        normalized_client=normalize_client_name(client_name),
        sha256=sha256,
        note=note,
    )


class TestMrnValidation:
    @pytest.mark.parametrize(
        "mrn",
        [
            "26ES13YWB77MXATXKP",
            "25FR00000000000001",
            "  26ESHGDBTXVL72JJAP  ",
        ],
    )
    def test_valid_mrn_18_chars(self, mrn: str) -> None:
        assert is_valid_mrn(mrn) is True

    @pytest.mark.parametrize(
        "mrn",
        [
            "26ES13YWB77MXATXK",      # 17 caracteres
            "26ES13YWB77MXATXKP9",    # 19 caracteres
            "26-ES-13YWB77MXATX",     # con guiones (18 caracteres)
            "26ES-13YWB77MXATXKP",    # con guion
            "26es13ywb77mxatxkp",     # minúsculas (no se autocorrige)
            "ASES13YWB77MXATXKP",     # no empieza por 2 dígitos
            "261213YWB77MXATXKP",     # posiciones 3-4 no son letras
            "",
        ],
    )
    def test_invalid_mrn(self, mrn: str) -> None:
        assert is_valid_mrn(mrn) is False


class TestNifValidation:
    @pytest.mark.parametrize(
        "nif",
        [
            "75502037Y",  # 75502037 % 23 == 6 -> Y
            "44582623K",  # 44582623 % 23 == 21 -> K
            "00000000T",  # 0 % 23 == 0 -> T
            "00000022E",  # 22 % 23 == 22 -> E
            "  75502037Y  ",
        ],
    )
    def test_valid_nif_modulo_23(self, nif: str) -> None:
        assert is_valid_nif(nif) is True

    @pytest.mark.parametrize(
        "nif",
        [
            "75502037A",   # letra incorrecta (debería ser Y)
            "44582623Z",   # letra incorrecta (debería ser K)
            "75502037y",   # minúscula (validación estricta)
            "75502037-Y",  # con guion
            "X1234567L",   # NIE rechazado en esta versión
            "B12345678",   # CIF rechazado en esta versión
            "1234567A",    # 7 dígitos
            "123456789A",  # 9 dígitos
            "",
        ],
    )
    def test_invalid_nif(self, nif: str) -> None:
        assert is_valid_nif(nif) is False


class TestDateValidation:
    def test_valid_past_and_equal_reference_date(self) -> None:
        ref = date(2026, 11, 30)
        assert parse_and_validate_date("2026-06-15", ref) == date(2026, 6, 15)
        assert parse_and_validate_date("2026-11-30", ref) == date(2026, 11, 30)

    @pytest.mark.parametrize(
        "raw_date",
        [
            "2026-02-30",  # 30 de febrero no existe
            "2025-02-29",  # 2025 no es bisiesto
            "2026-04-31",  # abril tiene 30 días
            "2026-13-01",  # mes 13
        ],
    )
    def test_impossible_calendar_dates_rejected(self, raw_date: str) -> None:
        with pytest.raises(ValueError, match="inexistente"):
            parse_and_validate_date(raw_date, date(2026, 11, 30))

    def test_future_date_rejected(self) -> None:
        ref = date(2026, 11, 30)
        with pytest.raises(ValueError, match="futura"):
            parse_and_validate_date("2027-01-15", ref)
        with pytest.raises(ValueError, match="futura"):
            parse_and_validate_date("2026-12-01", ref)

    @pytest.mark.parametrize("raw_date", ["20260615", "15-06-2026", "2026/06/15", ""])
    def test_invalid_date_format_rejected(self, raw_date: str) -> None:
        with pytest.raises(ValueError, match="Formato de fecha inválido"):
            parse_and_validate_date(raw_date, date(2026, 11, 30))


class TestDocumentTypeNormalization:
    @pytest.mark.parametrize(
        ("raw_type", "expected"),
        [
            ("DUA", DocumentType.DUA),
            ("dua", DocumentType.DUA),
            ("FACTURA", DocumentType.FACTURA),
            ("FRA", DocumentType.FACTURA),
            ("fra", DocumentType.FACTURA),
            ("PACKING", DocumentType.PACKING),
            ("PACKINGLIST", DocumentType.PACKING),
            ("plist", DocumentType.PACKING),
            ("TRANSPORTE", DocumentType.TRANSPORTE),
            ("CMR", DocumentType.TRANSPORTE),
            ("BL", DocumentType.TRANSPORTE),
            ("B/L", DocumentType.TRANSPORTE),
            ("AWB", DocumentType.TRANSPORTE),
            ("CERTORIGEN", DocumentType.CERTORIGEN),
            ("CERTIFICADO ORIGEN", DocumentType.CERTORIGEN),
            ("certificado_origen", DocumentType.CERTORIGEN),
        ],
    )
    def test_normalize_known_synonyms(
        self, raw_type: str, expected: DocumentType
    ) -> None:
        assert normalize_document_type(raw_type) is expected

    @pytest.mark.parametrize("raw_type", ["ALBARAN", "CONTRATO", ""])
    def test_unknown_document_type_returns_none(self, raw_type: str) -> None:
        assert normalize_document_type(raw_type) is None

    @pytest.mark.parametrize(
        ("filename", "expected"),
        [
            ("FRA_26ES13YWB77MXATXKP.txt", DocumentType.FACTURA),
            ("CMR_26ES13YWB77MXATXKP.txt", DocumentType.TRANSPORTE),
            ("CERTIFICADO ORIGEN_26ESHGDBTXVL72JJAP.txt", DocumentType.CERTORIGEN),
            ("CERTIFICADO_ORIGEN_26ESHGDBTXVL72JJAP.txt", DocumentType.CERTORIGEN),
            ("BLANCO_documento.txt", None),
            ("notas_reunion.txt", None),
        ],
    )
    def test_extract_document_type_from_filename(
        self, filename: str, expected: DocumentType | None
    ) -> None:
        assert extract_document_type_from_filename(filename) is expected


class TestClientAndDossierRules:
    def test_is_valid_client(self) -> None:
        assert is_valid_client("Aceites del Sur, S.L.") is True
        assert is_valid_client("   ") is False

    @pytest.mark.parametrize(
        ("raw_client", "expected"),
        [
            ("Aceites del Sur, S.L.", "Aceites_del_Sur_SL"),
            ("Logística Ibérica S.A.", "Logistica_Iberica_SA"),
            ("Exportación & Niño-2026", "Exportacion_Nino-2026"),
        ],
    )
    def test_normalize_client_name(self, raw_client: str, expected: str) -> None:
        assert normalize_client_name(raw_client) == expected

    @pytest.mark.parametrize(
        ("filename", "expected"),
        [
            ("DUA_26ES13YWB77MXATXKP.txt", False),
            ("DUA_26ES13YWB77MXATXKP_copia.txt", True),
            ("DUA_26ES13YWB77MXATXKP_COPIA.txt", True),
            ("DUA_26ES13YWB77MXATXKP (1).txt", True),
            ("DUA_26ES13YWB77MXATXKP(2).txt", True),
        ],
    )
    def test_has_copy_suffix(self, filename: str, expected: bool) -> None:
        assert has_copy_suffix(filename) is expected

    def test_evaluate_complete_dossier(self) -> None:
        archived = [
            ArchivedDocument(_make_document(doc_type=DocumentType.DUA), version=1),
            ArchivedDocument(_make_document(doc_type=DocumentType.FACTURA), version=1),
            ArchivedDocument(_make_document(doc_type=DocumentType.PACKING), version=1),
            ArchivedDocument(_make_document(doc_type=DocumentType.TRANSPORTE), version=1),
        ]
        status, missing = evaluate_dossier_status(archived)
        assert status is DossierStatus.COMPLETO
        assert missing == ()

    def test_evaluate_incomplete_dossier_sorted_missing(self) -> None:
        archived = [
            ArchivedDocument(_make_document(doc_type=DocumentType.TRANSPORTE), version=1),
            ArchivedDocument(_make_document(doc_type=DocumentType.FACTURA), version=1),
        ]
        status, missing = evaluate_dossier_status(archived)
        assert status is DossierStatus.INCOMPLETO
        assert missing == (DocumentType.DUA, DocumentType.PACKING)

    def test_resolve_exact_duplicate_and_rectification_versions(self) -> None:
        base = _make_document(
            filename="DUA_26ES13YWB77MXATXKP.txt",
            sha256="1" * 64,
        )
        exact_copy = _make_document(
            filename="DUA_26ES13YWB77MXATXKP_copia.txt",
            sha256="1" * 64,
        )
        rectification = _make_document(
            filename="DUA_26ES13YWB77MXATXKP (1).txt",
            sha256="2" * 64,
            note="RECTIFICACION",
        )
        rectification_copy = _make_document(
            filename="DUA_26ES13YWB77MXATXKP (2).txt",
            sha256="2" * 64,
            note="RECTIFICACION",
        )

        archived, incidents = resolve_document_group(
            [rectification_copy, exact_copy, rectification, base]
        )

        assert [a.target_filename for a in archived] == ["DUA.txt", "DUA_v2.txt"]
        assert archived[0].document == base
        assert archived[1].document == rectification
        assert len(incidents) == 3
        assert any(i.filename == exact_copy.filename and i.decision == "Ignorado" for i in incidents)
        assert any(
            i.filename == rectification.filename and "RECTIFICACION" in i.problem
            for i in incidents
        )
        assert any(
            i.filename == rectification_copy.filename and i.decision == "Ignorado"
            for i in incidents
        )

    def test_build_dossiers_resolves_client_conflict_by_strict_majority(self) -> None:
        doc_dua = _make_document(
            filename="DUA_26ES13YWB77MXATXKP.txt",
            doc_type=DocumentType.DUA,
            client_name="Aceites del Sur, S.L.",
            sha256="1" * 64,
        )
        doc_factura = _make_document(
            filename="FACTURA_26ES13YWB77MXATXKP.txt",
            doc_type=DocumentType.FACTURA,
            client_name="Aceites del Sur, S.L.",
            sha256="2" * 64,
        )
        doc_intruder = _make_document(
            filename="BL_26ES13YWB77MXATXKP.txt",  # nombre más corto que los legítimos
            doc_type=DocumentType.TRANSPORTE,
            client_name="Otro Cliente S.A.",
            sha256="3" * 64,
        )

        dossiers, incidents = build_dossiers([doc_intruder, doc_factura, doc_dua])

        assert len(dossiers) == 1
        assert dossiers[0].normalized_client == "Aceites_del_Sur_SL"
        assert dossiers[0].status is DossierStatus.INCOMPLETO
        assert dossiers[0].missing_types == (DocumentType.PACKING,)
        assert len(incidents) == 1
        assert incidents[0].filename == doc_intruder.filename
        assert incidents[0].decision == "Rechazado"

    def test_build_dossiers_rejects_all_on_client_tie(self) -> None:
        doc_a = _make_document(
            filename="DUA_26ES13YWB77MXATXKP.txt",
            doc_type=DocumentType.DUA,
            client_name="Aceites del Sur, S.L.",
            sha256="1" * 64,
        )
        doc_b = _make_document(
            filename="FACTURA_26ES13YWB77MXATXKP.txt",
            doc_type=DocumentType.FACTURA,
            client_name="Otro Cliente S.A.",
            sha256="2" * 64,
        )

        dossiers, incidents = build_dossiers([doc_b, doc_a])

        assert dossiers == ()
        assert len(incidents) == 2
        assert {inc.filename for inc in incidents} == {doc_a.filename, doc_b.filename}
        assert all(inc.decision == "Rechazado" for inc in incidents)
        assert all("irresoluble" in inc.problem for inc in incidents)
