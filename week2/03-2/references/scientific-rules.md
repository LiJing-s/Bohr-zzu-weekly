# Scientific interpretation rules

## Identity and typography

- Treat a gene, its transcribed state, encoded protein, protein complex and family as different
  claims unless the source explicitly identifies them. A convenience node labeled with a
  family name must not acquire an interaction demonstrated only for one member.
- Keep the source spelling in `source_name`; put the normalized display name in `name`.
  Normalize aliases/old names only with a cited naming authority or explicit case evidence.
- SVG gene labels are italic and protein labels upright. Species and authority identifiers
  remain metadata unless the work order requests them on canvas. Avoid all-capitalizing human
  and non-human symbols by convention when the source says otherwise.
- Cell types and anatomical structures are not subcellular compartments. Use a typed cell node
  and separately define membrane/cytoplasm/nucleus or another supported compartment.
- For modified, bound, cleaved or relocated states, use stable IDs linked by `state_of` and a
  concise `state` label. Distinguish state transitions from expression and causal activation.

## Relations and endpoints

| Relation | Direction | Visual convention | Guardrail |
|---|---|---|---|
| activation | directed | solid arrow | Does not mean binding or increased expression |
| inhibition | directed | terminal inhibition bar | Never substitute an ordinary arrow |
| binding/association | undirected | terminal open circles | No implied activation or catalysis |
| phosphorylation | directed | arrow with P label | Record site only when sourced |
| ubiquitination | directed | arrow with Ub label | Do not imply degradation without evidence |
| recruitment | directed | dashed arrow | Distinct from constitutive binding |
| transport/translocation | directed | routed arrow and compartment labels | Requires distinct source/target compartments |
| expression | directed | arrow with expression label | Gene/RNA/protein states must be explicit |
| modification | directed | labeled arrow | Specify modification only when evidenced |
| unknown | uncertain | dashed gray line and ? | Placeholder, not a guessed mechanism |

Direct, indirect and inferred evidence are visually distinct. Numerical confidence must not
be invented. Qualitative uncertainty and machine status are different from statistical
significance. A relation identifier is not evidence; retain exact source locators.

## Topology and compartments

- Read source→target according to the text, not left-to-right word order. Causal verbs,
  passive voice and double negatives require particular care.
- Receptors described as transmembrane straddle the membrane band. Cytosolic adaptors and
  kinases stay in the cytoplasm; nuclear transcription factors stay in the nucleus unless a
  sourced translocation relation places another state elsewhere.
- Keep every requested parallel branch. Mark cycles explicitly as feedback instead of hiding
  them in a topological sort. Feedback does not reverse the source-stated edge direction.
- A compartment band is a semantic constraint, not decoration. Custom positions must remain
  within each entity's declared compartment.

## Evidence, numbers and legend

- Source file + exact locator + source version + evidence excerpt is the default provenance
  unit. An external naming authority supports identity only.
- Every expression value, p-value, confidence value, time point or other measurement mapped
  to the canvas must have source IDs and a field/value/unit record. Omit unsourced numbers.
- Fill, size and stroke width mappings are computed only from declared measurements and a
  sourced `visual_encodings` rule. The generated legend uses the same scale function as nodes.
- Missing measurements are rendered as `no data`, never as zero or the middle of a scale.
  Default entity-type colors are categorical visual grammar, not quantitative expression.
