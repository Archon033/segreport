# 发布与 PyPI 配置

本文说明 segreport 的版本发布步骤，以及维护者一次性的 PyPI 可信发布（Trusted Publishing）配置。可信发布使用 GitHub Actions 的 OIDC 身份，不需要在仓库、GitHub Secrets 或 PyPI 账号中创建长期 token。

## 当前状态

- v0.3.0 已发布在 GitHub Releases、正式 PyPI 与 TestPyPI（发布日 2026-12-24）。GitHub tag 为附注标签 `v0.3.0`，指向最终提交 `1ec6ae14923299003b686fbdc23697b04932b43a`；main 与 tag 的 CI run（Python 3.11/3.12）均通过。
- v0.3.0 的 `.github/workflows/publish.yml` 手动执行记录：TestPyPI run [51545246491](https://github.com/Archon033/segreport/actions/runs/51545246491)（2026-12-24T08:25:45Z 触发，`target=testpypi`，上传于 08:26:36–08:26:37Z）成功；确认后正式 PyPI run [51545513920](https://github.com/Archon033/segreport/actions/runs/51545513920)（08:27:25Z 触发，`target=pypi`，上传于 08:28:21–08:28:22Z）成功。两者均为 OIDC Trusted Publishing，未使用长期 token；TestPyPI 运行时正式发布步骤按预期跳过，正式 PyPI 运行时 TestPyPI 步骤跳过。
- 索引登记的文件、大小与 SHA-256（已下载实际文件逐一核对摘要）：TestPyPI `segreport-0.3.0-py3-none-any.whl` 93,117 字节 / `e4747cd562fb099e4bb998731f71a7801f64f0ccfd1f97de32257713591a3e91`，`segreport-0.3.0.tar.gz` 1,673,238 字节 / `4eaf69d3fe16961bdf5b4c83df782c9540235239fad189223699be390885eed0`；PyPI `segreport-0.3.0-py3-none-any.whl` 93,117 字节 / `9026779b657ef7ee6cfaefc55761496932e0ed4583e68ab75d52e242d19f13d1`，`segreport-0.3.0.tar.gz` 1,673,203 字节 / `8eacdc4061065143d2549f06a37182b0b7b2c3f3987b3b24558fcc2babe30740`。两个索引及每次运行分别构建，文件字节不同属正常现象；PyPI 发行元数据列出了 `dicom`、`export`、`dev` 三个 extras，核心依赖未增加。
- GitHub Release [v0.3.0](https://github.com/Archon033/segreport/releases/tag/v0.3.0) 附件是本地最终构建（与 PyPI 文件不同）：wheel 93,165 字节 / `a11f4b5eb0becb423a07ee63df159b76f9f6dba38c2654e1ae4f5487fcb11173`，sdist 1,673,915 字节 / `00d94850936d222c310eacaee8b1f74d8c987088da1cda139a3befd3366923b5`，已通过 `twine check`。
- 安装验证：从 TestPyPI 与正式 PyPI 分别下载 wheel，以 `--no-deps` 安装到仓库与 editable 安装之外的独立目标目录（运行依赖取自项目 venv），确认导入的 `segreport.__file__` 在目标目录且版本为 0.3.0。正式 PyPI wheel 运行 `python -m segreport demo --lang zh` 成功；并分别以程序生成的 3D DICOM SEG（0.8×1.2×2.5 mm）运行 `report --lang en --export docx,pdf` 与 `compare --lang zh --export docx,pdf`，四份原生文件均生成。TestPyPI wheel 同样验证了 demo 与中文 DICOM 报告的 DOCX/PDF 导出。这是一份独立安装产物的冒烟，不是在新机器上重新求解全部依赖的测试。
- 历史：v0.2.2 是首次上传到包索引的版本，0.2.1 及更早版本只发布在 GitHub Releases。v0.2.2 的 PyPI 记录为 wheel 50,895 字节（SHA-256 `1063162701188c4c9d5e2f622e58a34839b17cc283fdeeee314d3c02e6d01cd1`）、sdist 1,527,410 字节（SHA-256 `631844bd12c8647b29f8503fb63d660bdff227faf65e4b39a506454fdebe6bb6`）。已发布的版本号与文件不可覆盖。
- 发布策略：核心 CLI、配置字段以及 CSV/JSON 契约仍是 0.x 的稳定基线；包在 1.0 前仍可能演进，不兼容改动要提升版本并写入 CHANGELOG。v0.3.0 已完成此前待需求触发的 DICOM SEG 输入与 DOCX/PDF 原生导出；GUI 仍是非目标。
- 环境说明：正式与 TestPyPI 的仓库环境仍未设置 Required reviewers（可选保护规则），可信发布依靠受保护的 OIDC 身份与环境名；发布时运行日志与索引元数据需以实际记录为准。

## 发布前在仓库内完成

1. 同步版本号：`pyproject.toml` 的 `[project].version` 与 `src/segreport/__init__.py` 的 `__version__` 必须一致。
2. 在 [`CHANGELOG.md`](../CHANGELOG.md) 顶部写对应版本的条目，更新 README 状态行、测试数与相关文档中的版本说明。
3. 运行全套测试并构建检查：

   ```bash
   pytest
   python -m build --no-isolation   # 或 python -m build；隔离构建需要联网
   python -m twine check dist/*
   ```

4. 提交、推送，确认 `.github/workflows/ci.yml` 在 Python 3.11 与 3.12 上通过；打标签并创建 GitHub Release，附上 sdist 与 wheel。
5. 已发布的版本号和文件不可覆盖；需要修正内容时发布新的补丁版本，旧版本只可 yank。

## 一次性配置：Trusted Publisher

以下操作需要 PyPI 账号所有者本人完成。任何步骤都不需要把密码、恢复码或 API token 发给其他人或写进仓库。

1. 登录 <https://pypi.org>，为账号启用双因素认证。
2. 打开账号的 Publishing 设置，选择添加 GitHub Trusted Publisher（尚未发布的新项目使用“pending publisher”）。
3. 填写：

   | 字段 | 值 |
   | --- | --- |
   | PyPI Project Name | `segreport` |
   | Owner | `Archon033` |
   | Repository name | `segreport` |
   | Workflow name | `publish.yml` |
   | Environment name | `pypi` |

4. 若计划使用 TestPyPI，在 <https://test.pypi.org> 用同一账号添加一个对应的 pending publisher，Environment name 填 `testpypi`。TestPyPI 是独立索引，需要单独配置。
5. 在 GitHub 仓库 Settings → Environments 创建名为 `pypi` 与 `testpypi` 的环境；环境名必须与上面的 Environment name 一致。Required reviewers 是可选的部署审批：若要启用，勾选后还必须在下方搜索并添加至少一名有仓库写权限的具体审核者，再保存，否则规则不会保存。当前仓库的这两个环境都未设置保护规则，不影响可信发布。

工作流文件、环境名或仓库归属任何一项改变后，都要同步更新 PyPI 端配置，否则 OIDC 交换会失败。如果 `segreport` 已被他人注册，需要改用其它发行名并同步修改 `pyproject.toml`、导入名相关文档与 PyPI 配置；这是单独的命名变更，不能靠改工作流解决。

## 手动发布

1. 在 GitHub 仓库进入 Actions → **Publish** → **Run workflow**。
2. 选择目标：`testpypi`（默认）或 `pypi`，然后运行。工作流先构建 sdist/wheel、运行 `twine check`，再通过 OIDC 上传到所选索引；它不会在 push、tag 或 Release 时自动触发。
3. 首次先选 `testpypi`。成功后可在独立虚拟环境中验证安装：

   ```bash
   python -m pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ segreport==<version>
   segreport demo --out demo_check
   ```

4. 确认包内容、版本和安装后的报告正常，再手动运行一次并选择 `pypi`。
5. 正式发布后，更新 README 的状态行、安装说明与本文的当前状态；下一次发布会读取新的仓库状态。

说明：PyPI 项目页的说明来自上传时冻结的发行元数据。README 在发布后更新的内容（例如补充 `pip install segreport`）要等下一个版本上传才会显示在 PyPI 页面；已发布版本的安装不受影响。

## 故障排查

- `trusted publishing exchange failure` 或身份被拒绝：检查 PyPI 端的 owner、repository、workflow 文件名、environment 名是否与工作流完全一致，以及运行的工作流是否位于默认分支。
- `invalid-publisher`（valid token, but no corresponding publisher）：OIDC 身份已发出，但目标索引上没有与这些 claims 匹配的可信发布者。常见原因是正式 PyPI 与 TestPyPI 只配了一边、生产端留空或填错了 Environment name。首次发布正式版时曾因此失败；把 pypi.org 生产端配置改为 repository `Archon033/segreport`、workflow `publish.yml`、environment `pypi` 后重试即成功。GitHub 报错注解会列出实际 claims，可直接逐项对照。
- `File already exists`：该版本已上传，不能覆盖；提升版本号后重新发布。
- 构建产物缺少模板：确认 `pyproject.toml` 的 package-data 包含 `report/templates/*.j2` 与 `*.css`，并检查 `MANIFEST.in` 是否收录随 sdist 发布的文件。
- 发布过程不使用长期 token：工作流不读取 PyPI 密码或 API token；如果账号里曾生成过此类 token，可在 PyPI 账号设置中撤销。
