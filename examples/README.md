# Examples

This directory contains one PG-Schema file and BPG datasets that are structurally valid BPG data.
Only `valid` conforms to the PG-Schema. The `invalid_*` datasets are intended to exercise validator
diagnostics.

Use the directory input:

```bash
bpg-pgs-validator --schema examples/schema.pg-schema --data examples/bpg/valid
bpg-pgs-validator --schema examples/schema.pg-schema --data examples/bpg/invalid_missing_required_property
```

Use the `.bpg` container input:

```bash
bpg-pgs-validator --schema examples/schema.pg-schema --data examples/containers/valid.bpg
bpg-pgs-validator --schema examples/schema.pg-schema --data examples/containers/invalid_bad_edge_endpoint_type.bpg
```

Datasets:

- `valid`: conforms to the schema
- `invalid_missing_required_property`: `Person` node without required `name`
- `invalid_bad_node_property_type`: `age` is not an integer
- `invalid_unknown_node_label`: node has label not allowed by any node type
- `invalid_unknown_edge_label`: edge uses `likes` instead of `knows`
- `invalid_bad_edge_endpoint_type`: `knows` targets a `Company` node instead of `Person`
- `invalid_bad_edge_property_type`: edge property `since` is not an integer
- `invalid_missing_edge_property`: edge is missing required property `since`
