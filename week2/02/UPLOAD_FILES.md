# GitHub 待上传主体文件清单

作品目录：`source-bound-scientific-figures/`

上传时保留下列目录结构。仅上传这 6 个文本文件；不要上传开发 trace、自测输出、渲染缓存、bundle 或本交接目录。

```text
source-bound-scientific-figures/
├── SKILL.md
├── assets/
│   └── default_style.json
├── references/
│   ├── method.md
│   └── specification.md
└── scripts/
    ├── scientific_figure.py
    └── selftest.py
```

## SHA-256

```text
77e24cff34510446f2105d47d47b31083c5444f670f7083ac48c0920f9ff5963  SKILL.md
0d7dbd490f92b33716e7f4361670a384306ccbac0e65a81c469113d814e5afc3  assets/default_style.json
970374a5d1eef50ec8077f50a18edc241f68927d27ac3c66f7cccb24595819f2  references/method.md
a3c77d30b248f69a5803b5a44e8d3b7d5b137869394576cab214804a32c4ec61  references/specification.md
67b13a31ec2baf971b5020263ae3e8ab4fcffdbc37cd6aad710aa639abfd932c  scripts/scientific_figure.py
42c03d2ff4dce6aab407a79cd1131a4f00ff34a9eacc9e88c8260cc8be2419a9  scripts/selftest.py
```

## 冻结状态

- 文件数：6
- 总字节：157,237
- 单文件最大字节：98,856
- 编码：全部为 UTF-8 文本
- 符号链接：无
- `GITHUB_URL.txt`：本轮按约定尚未补入
- 主体压缩包 SHA-256：`b52b6814668c2343f811057d8962c617ad3cdbc27ea0a0054078578bd39868bf`

官方主体包 dry-run 前后，上述 6 个文件的 SHA-256 完全一致。任何后续改动都会解除冻结状态，必须重新运行相关检查和 dry-run。
