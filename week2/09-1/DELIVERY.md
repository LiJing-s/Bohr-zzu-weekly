# 交付说明（阶段 A）

本目录就是提交包根目录，`SKILL.md`、`SUBMISSION.md` 和 `GITHUB_URL.txt` 均位于根层。包内只允许 UTF-8 文本；运行自测生成的 PPTX/PDF/PNG 位于临时目录，不应上传进本包。

## 用户只需做的操作

1. 将本目录内容上传到**公开 GitHub 仓库**。可直接把本目录内容作为仓库根；若放在子目录，保留相对路径。
2. 回传公开仓库链接；若使用子目录，同时回传该相对路径。
3. 收到链接后再进入阶段 B：更新 `GITHUB_URL.txt` 第一行，第二行可选写仓库内相对路径；匿名访问检查通过后，才执行赛事 dry-run 和正式提交。

当前 `https://github.com/REPLACE_ME/REPLACE_ME` 是阶段 A 的显式占位符，**不能用于正式提交**。不要把它误认为已配置 GitHub。

## 阶段 B 检查命令（拿到真实链接后）

```bash
python3 scripts/check_submission.py . --phase B --check-url
```

此命令会以无认证请求检查公开链接。赛事提交还需按题面提供真实 trace，并先运行官方 `playground submit ... --dry-run`；本文件不自动执行提交、不记录任何凭证。
