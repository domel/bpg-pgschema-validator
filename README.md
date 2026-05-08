# BPG PG-Schema Validator

## Overview

`bpg-pgs-validator` validates Binary Property Graph (BPG) data against a
PG-Schema schema. It accepts either a BPG directory containing `nodes.parquet`
and `edges.parquet`, or a `.bpg` container with those payloads.

The project follows the structure and validation strategy of
`yars-pg-pgs-validator`, but the input layer is BPG-specific. PG-Schema parsing
uses the grammar shape from `specs_and_grammars/pg-schema.g4`. BPG Parquet and
container handling follows the local tooling in `projects`, especially
`bpg-container` and the column/profile conventions used by `bpg-layout-validator`.

## Installation

For local development:

```bash
python -m pip install -e ".[dev]"
```

The package exposes this console command:

```bash
bpg-pgs-validator --help
```

Without installing, run it from the repository with:

```bash
PYTHONPATH=src python -m bpg_pgs_validator --help
```

## Usage

### Validate BPG directory

```bash
bpg-pgs-validator --schema schema.pg-schema --data ./example-bpg/
```

The directory must contain:

```text
example-bpg/
├── nodes.parquet
└── edges.parquet
```

### Validate .bpg container

```bash
bpg-pgs-validator --schema schema.pg-schema --data graph.bpg
```

The validator reads the container header, verifies its CRC32, and loads the
embedded `nodes` and `edges` Parquet payloads.

### JSON output

```bash
bpg-pgs-validator --schema schema.pg-schema --data graph.bpg --format json
```

## Input Format

The BPG tables are normalized to an internal graph model:

- nodes: `id`, `label`, `properties`
- edges: `id`, `source_node_id`, `target_node_id`, `label`, `properties`
- labels are read as lists of strings
- properties are read as BPG key/value-list entries

For scalar PG-Schema properties, the validator expects exactly one BPG value.
For `LIST<T>` properties, all BPG values for that key are checked as list items.

## PG-Schema

Supported PG-Schema constructs include:

- `CREATE NODE TYPE`
- `CREATE EDGE TYPE`
- `CREATE GRAPH TYPE ... STRICT|LOOSE`
- label expressions with `&`, `|`, `?`, parentheses, and `OPEN`
- required and `OPTIONAL` properties
- open and closed property records
- scalar types `STRING`, `INT`, `FLOAT`, `BOOLEAN`, `DATE`, and `DATETIME`
- `LIST<T>` for supported scalar types
- edge source and target endpoint constraints

## Validation Scope

The validator checks:

- node labels
- node required, optional, and unknown properties
- node property types
- edge labels
- edge source and target node constraints
- edge required, optional, and unknown properties
- edge property types
- missing edge endpoints

Reports are deterministic: issues are sorted by element type, element id, kind,
property, and label.

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | Data is valid with respect to the schema |
| 1 | Validation completed and found schema violations |
| 2 | CLI usage, file access, BPG input, or PG-Schema parse error |

## Examples

Text output:

```text
Validation result: valid
Nodes checked: 2
Edges checked: 1
Errors: 0
Warnings: 0
```

JSON output:

```json
{
  "valid": false,
  "summary": {
    "nodes_checked": 2,
    "edges_checked": 0,
    "errors": 1,
    "warnings": 0
  },
  "errors": [
    {
      "severity": "error",
      "kind": "node_property_missing",
      "element_type": "node",
      "element_id": "1",
      "property": "name",
      "schema_element": "PersonType",
      "message": "Missing required property: name"
    }
  ],
  "warnings": []
}
```

Example BPG data can be prepared with existing tools in `projects`, including:

- `projects/bpg-container` for creating `.bpg` containers from Parquet files
- `projects/bpg-import` for importing graph formats into BPG-style Parquet
- `projects/bpg-graphfaker` for generated graph examples when its external
  dependencies are available
- `projects/bpg-query/examples/supply_small` for a small existing BPG directory

Ready-to-run fixtures are included in `examples`:

```bash
bpg-pgs-validator --schema examples/schema.pg-schema --data examples/bpg/valid
bpg-pgs-validator --schema examples/schema.pg-schema --data examples/bpg/invalid_bad_node_property_type
bpg-pgs-validator --schema examples/schema.pg-schema --data examples/containers/valid.bpg
```

Regenerate them with:

```bash
python scripts/generate_examples.py
```

## Development

Run tests:

```bash
pytest
```

Run linter and format checks:

```bash
ruff check .
ruff format --check .
```

Format code:

```bash
ruff format .
```
