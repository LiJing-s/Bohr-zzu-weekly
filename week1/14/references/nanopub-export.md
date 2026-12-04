# JSONL 与 Nanopublication 风格 TriG 导出

`export_nanopub.py` 从同一规范结果生成：

- `nanopubs.jsonl`：每行一条完整断言，附加 `case_id` 和确定的 `nanopub_id`。
- `nanopubs.trig`：每条断言四个命名图——Head、Assertion、Provenance、PublicationInfo。

## 映射

| 内容 | TriG 位置 |
|-|-|
| Nanopublication 类型及三图指针 | Head，使用 `np:Nanopublication`、`np:hasAssertion/hasProvenance/hasPublicationInfo` |
| text、subject/object label、relation type、scope、polarity、quantities | Assertion 图，使用本 Skill 的 `npx:` 词汇 |
| quote、locator、match、method、confidence | Provenance 图；证据通过 `prov:wasDerivedFrom` 关联 |
| case_id、source path/SHA-256、题名、年份、真实 DOI | PublicationInfo 图 |

URI 由 `source_sha256 + case_id + assertion_id` 经 UUIDv5 确定，重复运行稳定。subject/object 在未知外部标识时仅保留标签；脚本不把实体名称伪造成权威 URI。DOI 只有实际存在时才转换为 `https://doi.org/...`。

## 使用边界

该导出便于下游 RDF 工具读取与复核，但不执行 nanopub 签名、可信时间戳、服务器发布或可靠 URI 注册，因此不能把它描述为已经完成这些操作的正式发布。关系类型是本 Skill 的受控词汇，不自动声称等价于某个外部本体属性。

建议先用 `validate_result.py` 通过校验，再导出。当前导出器面向单一主来源；多来源结果须先按来源拆分或扩展导出逻辑，不能把多个来源的断言都标成主论文来源。若下游有指定本体/SHACL/ShEx 约束，应另做映射与验证；本 Skill 不假定这些约束。
