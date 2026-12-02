# Omnesia Classifier

Herramienta CLI en Python para clasificar y archivar documentos aduaneros desde `inbox/` sin modificar los archivos originales, agrupándolos por cliente y expediente (`MRN`) y generando un informe en Markdown (`informe.md`).

Está construida solo con la librería estándar de Python 3.11+ (sin dependencias externas en ejecución) y pensada para ser idempotente: ejecutarla varias veces sobre el mismo `inbox/` deja exactamente los mismos archivos en destino y el mismo informe byte a byte.

## Requisitos e instalación

Necesitas **Python 3.11 o superior**. La única dependencia externa del proyecto es `pytest` (en el grupo opcional `dev`), utilizada únicamente para la suite de tests.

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

## Uso

Ejecución por defecto (lee `./inbox`, archiva en `./archivo`, escribe `./informe.md` y usa la fecha actual del sistema como referencia):

```bash
python -m omnesia_classifier
```

También se registra el comando `omnesia-classifier`. Para una ejecución reproducible fijando fecha de referencia (así es como se ha generado el `informe.md` incluido en el repositorio):

```bash
python -m omnesia_classifier --inbox ./inbox --output ./archivo --report ./informe.md --reference-date 2026-11-30
```

Opciones disponibles:

| Opción | Por defecto | Descripción |
| :--- | :--- | :--- |
| `--inbox` | `./inbox` | Directorio de entrada (solo lectura, primer nivel). |
| `--output` | `./archivo` | Directorio donde se crea la estructura `<CLIENTE>/<MRN>/`. |
| `--report` | `./informe.md` | Ruta del informe Markdown generado. |
| `--reference-date` | Hoy | Fecha límite (`YYYY-MM-DD`) para detectar documentos con fecha futura. |

### Tests

```bash
pytest -v
```

La suite tiene 94 tests repartidos en validadores de dominio, parseo, orquestación (incluyendo pruebas con distintos órdenes de entrada) e idempotencia end-to-end. Todos trabajan sobre directorios temporales (`tmp_path`) sin tocar el `inbox/` real.

## Estructura de salida

Al ejecutarse, la herramienta mantiene `inbox/` intacto y genera la siguiente jerarquía en `archivo/`:

```text
archivo/
└── <CLIENTE_NORMALIZADO>/
    └── <MRN>/
        ├── DUA.txt
        ├── DUA_v2.txt        # Solo si existe rectificación o versión con distinto contenido
        ├── FACTURA.txt
        ├── PACKING.txt
        ├── TRANSPORTE.txt    # Opcional
        └── CERTORIGEN.txt    # Opcional
```

El nombre del cliente se normaliza eliminando tildes, sustituyendo espacios por `_` y quitando caracteres no seguros para rutas (por ejemplo, `Aceites del Sur SL` pasa a `Aceites_del_Sur_SL`). Se mantiene la extensión `.txt` real de los archivos de entrada.

## Arquitectura del proyecto

He separado el código en tres capas para aislar las reglas de negocio del acceso a disco:

```text
src/omnesia_classifier/
├── __main__.py              # Entrada para `python -m omnesia_classifier`
├── cli.py                   # Argumentos CLI (argparse) y ejecución principal
├── domain/                  # Lógica pura, sin I/O
│   ├── models.py            # StrEnum y dataclasses inmutables (frozen=True)
│   ├── validators.py        # Validación de MRN, NIF (módulo 23), fechas y alias de tipo
│   └── rules.py             # Normalización de cliente, duplicados/versiones y estado del expediente
├── application/
│   └── processor.py         # Orquestación del flujo: parseo -> validación -> clasificación
└── infrastructure/          # Acceso a disco y salida
    ├── parser.py            # Filtros previos, lectura clave-valor UTF-8 y hash SHA-256
    ├── filesystem.py        # Copia y escritura idempotente comparando SHA-256
    └── reporter.py          # Generación del informe en Markdown
```

Los tests viven en `tests/` (`test_validators.py`, `test_parser.py`, `test_processor.py` y `test_idempotency.py`).

## Decisiones técnicas y casos límite

Al revisar los 96 archivos de `inbox/` aparecieron varios escenarios que no estaban cerrados en el enunciado. Estas son las decisiones que he tomado para resolverlos de forma consistente:

- **Descarte previo de ruido:** archivos ocultos (`.DS_Store`), temporales (`~$*.tmp`), vacíos (0 bytes), binarios o que fallen al decodificar en UTF-8 se ignoran antes de parsear y quedan registrados en la tabla de incidencias. Lo mismo ocurre con archivos de texto libre que no contienen la estructura clave-valor esperada (`notas_reunion.txt`).
- **Contenido interno como fuente de verdad:** los metadatos (`TIPO`, `MRN`, `FECHA`, `NIF-CLIENTE`, `CLIENTE`) se leen siempre del interior del archivo, tolerando cabeceras decorativas (`=== ... ===`) y claves en mayúsculas/minúsculas. Si el nombre del archivo usa un alias habitual (`FRA_`, `CMR_`, `PLIST_`, `PACKINGLIST_`, `CERTIFICADO ORIGEN_`), se acepta siempre que coincida con el tipo interno; si un prefijo reconocible contradice al `TIPO:` interno, el archivo se rechaza.
- **Validación estricta sin autocorrección:** el `MRN` debe cumplir exactamente 18 caracteres alfanuméricos (`^[0-9]{2}[A-Z]{2}[A-Z0-9]{14}$`) y el `NIF-CLIENTE` se valida como DNI español (`^[0-9]{8}[A-Z]$`) comprobando la letra de control mediante módulo 23. He evitado limpiar guiones o intentar "adivinar" códigos mal escritos porque en un entorno aduanero podría cruzar documentos entre operaciones distintas. NIE y CIF quedan fuera del alcance de esta versión.
- **Fechas reproducibles:** se exige formato `YYYY-MM-DD`, fecha real de calendario (rechaza casos como `2026-02-30`) y no posterior a `--reference-date` (rechaza fechas futuras como `2027-01-15`). Inyectar la fecha por CLI evita depender del reloj del sistema.
- **Duplicados exactos frente a rectificaciones:** al abrir los archivos `(1).txt` comprobé que no eran copias idénticas, sino rectificaciones reales de bultos (`NOTA: RECTIFICACION`). Para distinguir ambos casos comparo el SHA-256 dentro de cada grupo `(MRN, TIPO)`:
  - Si el hash ya existe en el grupo (ej. `_copia.txt`), se ignora como duplicado exacto y se reporta.
  - Si el hash es distinto, nunca se sobrescribe el original: se archivan ambas versiones (`DUA.txt` y `DUA_v2.txt`) y se añade una incidencia informativa para mantener la trazabilidad.
  - Para que el orden en que el sistema operativo devuelve los archivos (`iterdir()`) no altere qué archivo queda como `v1` y cuál como `v2`, los documentos se ordenan siempre por: sin `RECTIFICACION`, sin sufijo de copia (`_copia` o `(N)`), menor longitud de nombre y orden alfabético.
- **Un MRN pertenece a un único cliente:** si llegan documentos válidos con el mismo MRN pero distinto cliente normalizado (como ocurre con un `CERTORIGEN` cruzado en `inbox/`), el conflicto se resuelve por **mayoría estricta** de documentos sobre el cliente normalizado (evitando que un documento intruso con nombre más corto desplace al cliente legítimo). Si hay un único ganador mayoritario, los discrepantes se rechazan con incidencia; si hay empate en el máximo, no se asume ganador, se rechazan todos los documentos de ese MRN por conflicto irresoluble y no se crea expediente.
- **Idempotencia y escaneo:** se analiza únicamente el primer nivel de `inbox/`. Antes de copiar un archivo a `archivo/` o sobrescribir `informe.md`, se compara el SHA-256 con el destino; si coincide, no se vuelve a escribir, evitando I/O innecesario y preservando el `mtime`.

## Qué añadiría para llevarlo a producción

- Ampliar la validación fiscal para soportar **NIE** (`X/Y/Z`) y **CIF** de empresas españolas.
- Añadir un adaptador de extracción para documentos reales (PDF nativo u OCR) detrás de `parser.py` sin tocar la capa de dominio.
- Calcular hashes y copiar archivos grandes por bloques (p. ej. 64 KB) en lugar de leer el fichero entero en memoria.
- Incorporar logging estructurado en JSON y códigos de salida diferenciados para integrarlo en pipelines automáticos.
- Abstraer `filesystem.py` hacia almacenamiento de objetos (S3/GCS) y añadir un modo opcional de reconciliación mediante manifiesto si fuera necesario gestionar ficheros eliminados de `inbox/`.