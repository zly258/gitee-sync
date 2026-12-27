# gitee-sync

**自动将公开 GitHub 仓库和 Releases 镜像到 Gitee，减少维护两套站点的重复操作。**

[English](README.md)

- 同步公开非 fork 仓库、分支和 Git Tags。
- 同步 About 简介、项目主页和最多 5 个核心 GitHub Topics 至 Gitee 项目标签，写入后回读验证。
- 同步 Releases 说明与附件，跳过已有发行版及同名附件。
- 支持 GitHub Actions 定时运行和本地执行。

脚本按作者的 GitHub/Gitee 账号配置。复用前请调整账号名、排除列表和仓库列表，并检查镜像行为：脚本可能更新 Gitee 仓库的分支、标签、简介和可见性。凭据应通过环境变量或仓库 Secrets 提供，不要提交到仓库。

手动运行工作流时勾选 `metadata_only`，仅更新 About 与项目标签，不推送 Git、不上传 Releases。元数据步骤跳过 Gitee 私有仓库；源字段为空时保留目标值。

参见 [sync_metadata.py](sync_metadata.py)、[sync.sh](sync.sh)、[sync_releases.py](sync_releases.py) 和 [工作流](.github/workflows/sync.yml)。
