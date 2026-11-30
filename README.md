# Omnesia Classifier CLI

Aplicación de línea de comandos en Python para clasificar y archivar documentos aduaneros desde un directorio `inbox/` en **modo estrictamente de solo lectura**, agrupándolos por cliente y expediente (`MRN`), detectando incidencias y generando un informe trazable en Markdown (`informe.md`).

- **Cero dependencias externas en producción** (únicamente librería estándar de Python 3.11+).
- **Inmutabilidad de entrada:** `inbox/` nunca se modifica ni se eliminan archivos.
- **Idempotencia determinista:** ejecutar la CLI N veces consecutivas sobre el mismo `inbox/` produce exactamente el mismo árbol `archivo/` y el mismo `informe.md` byte a byte.

---

## 1. Requisitos previos

- **Python 3.11 o superior** (`python --version`).
- **`pytest`** (única dependencia de desarrollo, instalada automáticamente mediante el extra `[dev]`).

---

## 2. Instalación, ejecución y tests

### Instalación en modo editable

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### Ejecución de la CLI

Ejecución estándar (usa `./inbox`, `./archivo`, `./informe.md` y la fecha actual del sistema):
```bash
python -m omnesia_classifier
```

Ejecución determinista fijando fecha de referencia y rutas personalizadas:
```bash
python -m omnesia_classifier \
  --inbox ./inbox \
  --output ./archivo \
  --report ./informe.md \
  --reference-date 2026-11-30
```

También queda disponible el comando directo `omnesia-classifier` con los mismos argumentos:

| Opción | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `--inbox <ruta>` | `./inbox` | Directorio de entrada de solo lectura (primer nivel). |
| `--output <ruta>` | `./archivo` | Directorio raíz donde se genera `<CLIENTE_NORMALIZADO>/<MRN>/`. |
| `--report <ruta>` | `./informe.md` | Ruta del informe Markdown generado. |
| `--reference-date <YYYY-MM-DD>` | Fecha actual | Fecha límite para rechazar documentos con fecha futura. |

### Ejecución de tests

```bash
pytest -v
```

La suite ejecuta **94 tests automatizados** (validadores de dominio, parseo y descarte previo, orquestación con permutaciones de entrada e idempotencia end-to-end) usando exclusivamente directorios temporales (`tmp_path`), sin tocar el `inbox/` real.

---

## 3. Estructura del proyecto

El código sigue una separación por capas para mantener la lógica de negocio aislada del acceso a disco:

```text
.
├── pyproject.toml
├── README.md
├── src/
│   └── omnesia_classifier/
│       ├── __main__.py                  # Punto de entrada `python -m omnesia_classifier`
│       ├── cli.py                       # Parseo de argumentos (argparse) y wiring
│       ├── domain/                      # Lógica pura, sin I/O
│       │   ├── models.py                # StrEnum y dataclasses inmutables (frozen=True)
│       │   ├── validators.py            # Validación MRN, NIF (mód. 23), fecha, alias de tipo
│       │   └── rules.py                 # Normalización cliente, duplicados/versiones, expedientes
│       ├── application/
│       │   └── processor.py             # Orquestación de parseo, validación y clasificación
│       └── infrastructure/              # I/O de disco y presentación
│           ├── parser.py                # Descarte previo, clave-valor UTF-8 y SHA-256
│           ├── filesystem.py            # Copia y escritura idempotente por SHA-256
│           └── reporter.py              # Renderizado del informe en Markdown
└── tests/
    ├── test_validators.py               # Reglas puras y validadores de dominio
    ├── test_parser.py                   # Filtros previos, codificación, líneas malformadas y hash
    ├── test_processor.py                # Orquestación, versiones y permutaciones de orden
    └── test_idempotency.py              # Pruebas E2E de CLI, inmutabilidad e idempotencia
```

---

## 4. Decisiones de diseño y suposiciones ante casos límite

| Caso límite / Escenario | Decisión adoptada | Justificación |
| :--- | :--- | :--- |
| **Archivos ocultos, temporales, vacíos o binarios** (`.DS_Store`, `~$*.tmp`, 0 bytes, no UTF-8 o con bytes nulos) | Descarte previo antes de parsear; se registran en `Incidencias` como `Ignorado`. | Evita fallos de decodificación y mantiene trazabilidad de todos los archivos presentes en `inbox/`. |
| **Texto libre sin estructura aduanera** (ej. `notas_reunion.txt`) | Descarte si faltan claves obligatorias (`TIPO`, `MRN`, `FECHA`, `NIF-CLIENTE`, `CLIENTE`). Se ignoran líneas vacías, cabeceras `=== ... ===` y líneas sin `:`. | Protege frente a ruido documental manteniendo tolerancia a formato decorativo. |
| **Fuente de verdad y discrepancia nombre vs. contenido** | El contenido `CLAVE: valor` es la fuente de verdad. Los alias en prefijo (`FRA_`, `CMR_`, `CERTIFICADO ORIGEN_`) se aceptan si coinciden con el tipo interno; si un prefijo reconocible contradice al `TIPO:` interno, se rechaza. | Evita confiar en nombres de archivo inconsistentes pero alerta ante posibles archivos mal etiquetados. |
| **Validación estricta de `MRN` y `NIF-CLIENTE`** | `MRN`: exactamente 18 caracteres `^[0-9]{2}[A-Z]{2}[A-Z0-9]{14}$`. `NIF-CLIENTE`: `^[0-9]{8}[A-Z]$` con letra de control módulo 23 (`TRWAGMYFPDXBNJZSQVHLCKE`). Sin autocorrección ni limpieza de guiones/minúsculas; NIE y CIF quedan fuera de esta versión. | Evita falsos positivos en identificadores fiscales/aduaneros y garantiza trazabilidad estricta. |
| **Fechas imposibles o futuras** (`2026-02-30`, `2027-01-15`) | Se exige formato exacto `YYYY-MM-DD`, existencia real en calendario y `fecha <= --reference-date`. | `--reference-date` desacopla la validación del reloj del sistema y hace las ejecuciones reproducibles. |
| **Duplicados exactos vs. rectificaciones/conflictos** (`_copia`, `(1)`, `NOTA: RECTIFICACION`) | Dentro de `(MRN, TIPO)` se ordena de forma determinista: sin `RECTIFICACION` -> sin sufijo de copia -> menor longitud -> orden lexicográfico. Si el SHA-256 ya fue aceptado en ese grupo se ignora como `Duplicado exacto`; si difiere, **nunca se sobrescribe** y se archiva como `<TIPO>_v2.txt`, `<TIPO>_v3.txt`... con incidencia informativa. | Garantiza orden independiente del sistema de archivos (`iterdir()`) y cero pérdida de información ante rectificaciones. |
| **Mismo `MRN` con distinto `CLIENTE`** | Un `MRN` pertenece a un único cliente (el del primer documento válido según orden determinista); los documentos con distinto `CLIENTE_NORMALIZADO` se rechazan con incidencia de conflicto. | Mantiene la integridad de la jerarquía `archivo/<CLIENTE_NORMALIZADO>/<MRN>/`. |
| **Recorrido de `inbox/` e idempotencia** | Escaneo solo de primer nivel (no recursivo). Antes de copiar cada documento o escribir `informe.md`, se compara el SHA-256 con el destino; si coincide, no se reescribe el archivo. | Evita escrituras innecesarias, preserva `mtime` y garantiza igualdad byte a byte en ejecuciones repetidas. |

---

## 5. Posibles mejoras para producción

- **Validación fiscal ampliada:** incorporar validación de **NIE** (`X/Y/Z`) y **CIF** de personas jurídicas españolas además del DNI estándar.
- **Soporte de documentos reales (PDF/imágenes):** añadir un adaptador de extracción (PDF nativo / OCR) detrás de la interfaz del `parser`, manteniendo intacta la capa de dominio.
- **Lectura por bloques (streaming):** calcular SHA-256 y copiar archivos grandes por *chunks* (p. ej. 64 KB) en lugar de cargar el archivo completo en memoria.
- **Observabilidad y automatización:** añadir logging estructurado (JSON) con niveles (`--verbose`/`--quiet`), códigos de salida diferenciados (p. ej. distinguir error de ejecución vs. incidencias detectadas) y métricas exportables.
- **Integración cloud y reconciliación:** abstraer el almacenamiento (`filesystem.py`) para soportar buckets S3/GCS y, opcionalmente, un modo de sincronización con manifiesto que gestione archivos retirados del `inbox/` sin perder auditoría.
