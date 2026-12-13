# Model and edit-operation specification

All examples in this directory are synthetic interface examples, not official cases or expected answers.

## Pathway model

The model is UTF-8 JSON with schema identifier `bio-pathway/v1`. It separates scientific claims from rendering decisions.

### Top-level fields

| Field | Required | Meaning |
|---|---:|---|
| `schema_version` | yes | Literal `bio-pathway/v1`. |
| `case_id` | yes | Copied from the actual case; do not invent for formal runs. |
| `title` | yes | Figure title supported by the task. |
| `status` | yes | Planned status: `complete`, `partial`, or `failed`; final status is rechecked during finalization. |
| `sources` | yes | Source inventory; see below. |
| `entities` | yes | Biological entities; may be empty only for an honestly failed/partial case. |
| `relations` | yes | Directed, undirected, or unknown-direction relations. |
| `compartments` | no | Ordered compartments referenced by entities. |
| `data_encodings` | no | Numeric node color and size mappings. |
| `layout` | no | Canvas and font preferences. |
| `uncertainties` | no | Explicit unresolved judgements and material limits. |
| `change_records` | no | Creation/edit decisions with reasons and source references. |
| `notes` | no | Non-claim implementation notes. |

### Sources and source references

```json
{
  "id": "S1",
  "path": "/input/source.pdf",
  "kind": "pdf",
  "version": "version stated in the material, or null",
  "sha256": "computed hash, or null"
}
```

`kind` should describe the actual input, such as `pdf`, `text`, `data`, `svg`, or `image`. A hash is strongly recommended for primary sources. If the source version is absent, use null rather than guessing.

Entities, relations, and relevant change records use:

```json
{
  "source_id": "S1",
  "locator": "p. 4, Fig. 2A, upper-left receptor label",
  "quote": "short supporting source wording when available, otherwise null"
}
```

A locator must identify a page, figure/panel, table/row/column, data field, section/paragraph, or SVG element. `quote` is optional and must be verbatim when present. The validator checks reference structure and linkage, not whether a quotation genuinely supports the scientific claim; the Agent must perform that judgement.

### Entities

```json
{
  "id": "E1",
  "label": "Source wording",
  "canonical_label": "Supported normalized name or null",
  "entity_type": "protein",
  "aliases": [],
  "external_id": null,
  "species": "Homo sapiens",
  "compartment": "C_MEMBRANE",
  "source_refs": [{"source_id": "S1", "locator": "p. 4, Fig. 2A"}],
  "data": {"expression": 0.7, "confidence": 0.95},
  "uncertainty": null
}
```

Allowed `entity_type` values are `gene`, `protein`, `complex`, `family`, `cell_type`, `small_molecule`, `rna`, and `other`. Use stable IDs unrelated to array position. `compartment` is null or the ID of a declared compartment. `data` contains only source-backed numeric values used by encodings or labels.

### Relations

```json
{
  "id": "R1",
  "source": "E1",
  "target": "E2",
  "relation_type": "phosphorylation",
  "direction": "directed",
  "label": "p",
  "evidence_strength": "direct",
  "source_refs": [{"source_id": "S1", "locator": "p. 5, Fig. 3B"}],
  "data": {},
  "uncertainty": null
}
```

Allowed relation types:

- `activation`: solid line with filled arrow;
- `inhibition`: solid line with terminal bar;
- `binding`: undirected by default, with circular endpoints;
- `phosphorylation`, `ubiquitination`, `acetylation`, `methylation`: typed arrows with modification labels;
- `recruitment`: open arrow;
- `transport`: green transport arrow;
- `transcription`, `translation`, `degradation`: typed arrows with explicit labels;
- `other`: requires a specific label and should not be used to conceal an available standard type.

`direction` is `directed`, `undirected`, or `unknown`. Binding accepts `undirected` or `unknown`; directed regulation must use the appropriate directed relation type. Other typed regulatory relations accept `directed` or `unknown`, not undirected. Unknown direction and `evidence_strength: uncertain` each require an uncertainty record. Unknown direction is drawn as a dashed neutral line with `?` and no target marker, so it cannot imply a guessed target. Binding is normally undirected only when the source does not establish a regulatory direction; do not silently convert directed regulation into binding.

### Compartments and layout

```json
{
  "compartments": [
    {"id": "C_OUT", "label": "Extracellular", "order": 0},
    {"id": "C_MEM", "label": "Plasma membrane", "order": 1},
    {"id": "C_CYTO", "label": "Cytosol", "order": 2},
    {"id": "C_NUC", "label": "Nucleus", "order": 3}
  ],
  "layout": {
    "width": 1600,
    "height": 1000,
    "font_family": "Arial, Helvetica, sans-serif",
    "seed": 0
  }
}
```

Compartments form ordered vertical bands. Within a band, deterministic topological ranks order entities and cyclic back edges become curved feedback paths. Without compartments, topological ranks form the columns. When compartments are declared, an entity with `compartment: null` needs an uncertainty record and appears in a separate `Unspecified compartment` band; it is never placed in the last declared biological compartment. `seed` is recorded for reproducibility; the current layout does not use randomness.

Use generic font families unless the task requires otherwise. A custom font produces a warning because core validation cannot prove that the runtime has that font; inspect the actual export.

### Numeric data encodings

```json
{
  "data_encodings": {
    "node_color": {
      "field": "expression",
      "label": "Source-defined expression scale",
      "domain": [-2, 2],
      "colors": ["#2166ac", "#f7f7f7", "#b2182b"],
      "missing": "#d9d9d9"
    },
    "node_size": {
      "field": "confidence",
      "label": "Source-defined confidence",
      "domain": [0, 1],
      "range": [48, 84],
      "missing": 56
    }
  }
}
```

Color domains are numeric `[low, high]`; two colors interpolate linearly and three colors form a diverging scale centered at the domain midpoint. If the source defines a different midpoint, preprocess only as explicitly documented and retain the original values in `data`. Size range values are node heights in SVG units. Missing values use the declared missing style and remain visible in the legend.

Do not encode significance, confidence, time, and expression with the same visual channel. The core renderer supports one numeric node-color channel and one numeric node-size channel; additional requested channels require a documented extension or an honest partial result.

For legibility, encoded values are stored on each SVG entity group as `data-value-<field>` attributes and in its `<title>`, as well as in `model.json` and `entities.json`. They are not automatically printed inside nodes. If the task explicitly requires visible numeric annotations, add them selectively with source references and inspect their placement in the actual export.

### Uncertainties and change records

```json
{
  "uncertainties": [
    {
      "id": "U1",
      "category": "unresolved_judgement",
      "subject_id": "R4",
      "issue": "The source states association but does not establish direction.",
      "status": "unresolved"
    }
  ],
  "change_records": [
    {
      "id": "CH1",
      "target_id": "E2",
      "action": "created",
      "reason": "Entity explicitly shown in the source panel.",
      "source_refs": [{"source_id": "S1", "locator": "p. 4, Fig. 2A"}]
    }
  ]
}
```

Use categories such as `missing_material`, `unresolved_judgement`, `execution_failure`, or `export_limitation`. Keep scientific uncertainty separate from software failures.

## Source-preserving SVG edits

An operations file contains only requested, source-backed changes:

```json
{
  "case_id": "same-case-id",
  "operations": [
    {
      "op": "replace_text",
      "target_id": "node-E1",
      "old": "Old label",
      "new": "New label",
      "reason": "Task-requested correction",
      "source_refs": [{"source_id": "S1", "locator": "p. 4, Fig. 2A"}]
    },
    {
      "op": "update_attribute",
      "target_id": "edge-R2",
      "attribute": "stroke-dasharray",
      "value": "6 4",
      "reason": "Mark the relation as uncertain",
      "source_refs": [{"source_id": "S1", "locator": "p. 5, text paragraph 2"}]
    }
  ]
}
```

`replace_text` searches text descendants of `target_id` and requires exactly one matching text node. It does not rewrite unrelated SVG or reindent mixed text. `update_attribute` permits presentation attributes and `data-*` attributes but rejects event handlers, links, scripts, and structural replacement. The editor requires the evidence model, validates case identity and declared source references, compares parsed elements by ID before and after, reparses the serialized output, and fails if an untargeted ID changes. If a transform or another advanced feature is outside the Matplotlib export subset, that backend fails explicitly instead of omitting the feature.

The edit report stores before/after hashes, applied operations, and changed IDs. It does not prove that the requested scientific interpretation is correct; retain source references and inspect the new rendering.

## Output contract values

`contract_values.json` is a JSON object keyed by the original case's `output_contract` field names. Example:

```json
{
  "editable_source": "pathway.svg",
  "exports": {"png": "pathway.png", "pdf": "pathway.pdf"},
  "source_records": "sources.json",
  "modification_records": "change_records.json"
}
```

This is an interface illustration only. The actual contract may have different names. Never replace its keys with this example. The finalizer preserves unknown fields, treats absent/null/empty required fields and missing artifact paths as partial, and requires real validation and export reports. Model, SVG, edit-report, and exported-file SHA-256 values must match the current artifacts. If an original field name collides with a diagnostic key such as `status` or `artifacts`, the supplied value remains in `contract_results`, the computed diagnostic is explicit at top level, and the conflict prevents an unqualified `complete` status. Edit-only runs should pass `--edit-report` so actual edit operations and before/after hashes are merged into the result.
