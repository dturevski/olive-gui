# yacpdb-common

The shared Python library lives in the public Olive repository and has its own
version in the root `pyproject.toml`. Only the `yacpdb` package is installed;
the desktop GUI, configuration/startup, Qt and exporters are excluded.

## Public interfaces

- `yacpdb.chess_ocr`: local screenshot recognition with the optional `ocr` extra.
- `yacpdb.board`: board and piece model; packaged fairy-piece and font data.
- `yacpdb.model`: shared entry helpers, normalization and Popeye transformations.
- `yacpdb.entry`: YAML entry loading, conversion and transliteration.
- `yacpdb.validation`: `load_schema`, `validate`, `validateEntity` and CLI.
- `yacpdb.p2w`: solution lexer, parser and node traversal.
- `yacpdb.legacy`: existing Popeye input/output and chess helpers.
- `yacpdb.indexer`: query parser, predicates, documentation and analyzers.
- `yacpdb.storage`: existing MySQL execution/indexer adapter; connections are lazy.

Web consumers call `Connection.start_request()` before database work. It checks
the cached session without implicit reconnection, replaces a stale connection,
and ends any previous read transaction. `Connection.get()` within transaction
work never reconnects automatically. New connections explicitly use UTF-8 and
disable autocommit. `Connection.discard()` removes a failed cached session.

Since 0.3.2, a validated QL expression's `expr.sql(storage).execute_yaml(limit)`
returns up to `limit` stored YAML strings. It runs the same predicate setup as
`execute(page)` and skips display conversion and total counting. Callers that
require a complete collection can request one row above their maximum and
reject an oversized result.

Version 0.3.1 adds `Reprint(STRING name, STRING type, DATE publishedAfter)` to
the QL metadata predicates. It requires the wiki's derived `reprints` table
(migration 2-4 and `tools/rebuild_reprints.php`). Each parameter accepts `*`;
name/type support SQL LIKE patterns and the date follows `PublishedAfter`.
All filters match one reprint occurrence, using the current source entity type.

Importing these modules does not change cwd or sys.path, configure logging,
load desktop settings, or require Qt. Data files are resolved relative to the
installed package. Parser construction writes no tables or debug output.
`PredicateStorage()` uses packaged documentation; its old optional checkout
argument remains compatible for callers that deliberately supply alternate docs.

`validate(entry, propagate_exceptions=False)` returns structured failures;
its default raises validation exceptions. Explicit validation uses the schema's
Draft 7 dialect. Olive local draft editing remains lenient and does not invoke
this strict validation implicitly.

```sh
python -m yacpdb.validation --validate request.json
python -m yacpdb.validation --validate person.json person
yacpdb-validate --validate request.json
python -m yacpdb.indexer.cruncher --crunch
```

To rebuild the stored orthodox/fairy flags from YAML, use
`python -m yacpdb.indexer.cruncher --calculate-ortho-globally`.
The rebuild commits its updates together on success and rolls them back on failure
or interruption. It changes the derived `problems2.orthodox` flags, not YAML or
revision history. Run against an inactive deployment database to avoid concurrent
entry edits. The focused MySQL regression check is
`python -m unittest tests.integration.orthodox_rebuild`; it uses a disposable database.

The validator retains the existing JSON response format and conversion command.
Schemas and their format documentation remain in `yacpdb/schemas/`.
Olive's root `model.py` retains collection state and reexports shared helpers;
root `validate.py` is a compatibility launcher. Application startup and logging
remain in desktop `base.py`. `FairyHelper(config_dir=...)` permits explicit desktop
configuration overrides with packaged defaults; Olive initializes those at startup.

## Installation and checks

```sh
python -m pip install -e /path/to/olive-gui
python -m pip wheel --no-deps /path/to/olive-gui -w /path/to/wheels
```

Use a recent pip (21.3 or later) for editable pyproject installation. The package
supports Python 3.8 and later and declares its library dependencies independently
of desktop `requirements.txt`. Bump the library version for a released API/data
change; consuming applications install the tested wheel version. Repository
extraction is not required.

From the private sibling YACPDB checkout, run `python tools/check_common.py` with
an interpreter that has the packaging tools and dependencies installed. This
builds and installs a wheel and tests it outside both source trees, including wiki
consumers. `tests/unit/common_package.py` in Olive can also run against an installed
package with `python -I /path/to/olive-gui/tests/unit/common_package.py`.

Frozen desktop builds include `yacpdb` data in their specs and Windows build
command. The old py2exe-only setup script is named `setup_py2exe.py` so it cannot
interfere with modern library builds.

## Chess diagram recognition

Install `yacpdb-common[ocr]` to enable `yacpdb.chess_ocr.recognize(image_bytes)`.
It returns a list of piece-placement FEN strings, with the first detected diagram
first. `RecognitionError` (a `ValueError`) exposes a stable `code` for translated
presentation and an English diagnostic for web consumers. Other runtime failures
should be presented as recognition unavailability, without library exception text.

Images and derived crops stay in memory. Inputs are limited to 1 MiB and 16 million
pixels. Recognition assumes White at the bottom and does not enforce chess
legality or add missing kings. The pretrained Fenshot ONNX model, MIT licenses
and provenance are packaged in `yacpdb/ocr_models/`. OpenCV DNN loads the model
lazily once per process and serializes inference. Importing the module itself
does not load OpenCV, NumPy or Pillow. No external service or model download is
needed. The extra leaves non-OCR consumers free of image runtime dependencies.
