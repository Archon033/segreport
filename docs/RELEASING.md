# 发布与 PyPI 配置

本文说明 segreport 的版本发布步骤，以及维护者一次性的 PyPI 可信发布（Trusted Publishing）配置。可信发布使用 GitHub Actions 的 OIDC 身份，不需要在仓库、GitHub Secrets 或 PyPI 账号中创建长期 token。

## 当前状态

- v0.2.2 已发布在 GitHub Releases；**没有上传到 PyPI 或 TestPyPI**。
- `.github/workflows/publish.yml` 已准备好，但真实上传取决于下面的账号配置，尚未实际执行。
- 包名 `segreport` 在编写本文时查询 PyPI 与 TestPyPI 均为未发布（HTTP 404）。名称在首次成功上传时才被占用。
- 发布策略：核心 CLI、配置字段以及 CSV/JSON 契约作为首个 0.x PyPI 版本的基线；包在 1.0 前仍可能演进，不兼容改动要提升版本并写入 CHANGELOG。DICOM 输入、DOCX/PDF 原生导出与 GUI 都不是首发的前置条件，前两者是待具体需求触发的候选，GUI 是非目标。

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
5. 在 GitHub 仓库 Settings → Environments 创建名为 `pypi` 与 `testpypi` 的环境；建议为 `pypi` 添加必需的审核者（required reviewers），这样即使误触发工作流，发布前也需要人工批准。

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
5. 正式发布后，更新 README 的状态行与安装说明，补充 `pip install segreport`；在此之前 README 只提供源码安装。

## 故障排查

- `trusted publishing exchange failure` 或身份被拒绝：检查 PyPI 端的 owner、repository、workflow 文件名、environment 名是否与工作流完全一致，以及运行的工作流是否位于默认分支。
- `File already exists`：该版本已上传，不能覆盖；提升版本号后重新发布。
- 构建产物缺少模板：确认 `pyproject.toml` 的 package-data 包含 `report/templates/*.j2` 与 `*.css`，并检查 `MANIFEST.in` 是否收录随 sdist 发布的文件。
- 发布过程不使用长期 token：工作流不读取 PyPI 密码或 API token；如果账号里曾生成过此类 token，可在 PyPI 账号设置中撤销。