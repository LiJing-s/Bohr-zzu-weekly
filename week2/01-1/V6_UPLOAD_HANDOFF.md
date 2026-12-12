# v6 GitHub 上传交接

## 上传文件

- 压缩包：`github-upload-v6.zip`
- SHA-256：`1ff4f695c758ef9ede41a8061c8a59f605f26e724231e459b38739ced5bdcb3c`
- 压缩包大小：70,069 字节
- 内容：29 个 UTF-8 文本文件，目录为 `assets/`、`references/`、`scripts/`，根目录含 `SKILL.md` 和 `SUBMISSION.md`。
- ZIP 完整性检查通过；不包含测试输出、日志、缓存、符号链接或凭据。

## 上传步骤

1. 解压 ZIP，将其中全部 29 个文件按原目录结构上传到 GitHub 的新版本目录。不要只上传 ZIP 本身，平台需要能读取 Skill 源文件。
2. 确认仓库和该目录无需登录即可公开访问。
3. 提交后取得包含**完整 commit SHA** 的固定目录链接，例如 `https://github.com/<owner>/<repo>/tree/<full-commit>/<path>`。不要只给可随分支变化的 `main` 链接。
4. 把该固定链接发给我，并另行明确是否“确认提交”。

## 为什么 ZIP 不含 GITHUB_URL.txt

当前工作目录中的 `GITHUB_URL.txt` 仍指向首版提交所使用的固定 commit，不应冒充 v6 的公开来源，因此未放入上传 ZIP。

收到 v6 固定链接后，我会：

1. 将新链接写入提交目录的 `GITHUB_URL.txt`，使最终提交为 30 个文本文件；
2. 通过公开 GitHub 内容接口核对 29 个上传文件与本地 SHA-256；
3. 重新执行包检查和官方 CLI `--dry-run`；
4. 仅在收到你明确的提交指令后正式提交一次，并返回 Attempt ID。

在你上传并确认之前，本轮不执行 Git push、不创建 Attempt、不正式提交。
