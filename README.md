# gitee-sync

**Mirror your public GitHub projects and releases to Gitee without manually keeping two hosting sites in sync.**

[简体中文](README.zh-CN.md)

- Syncs public, non-fork repositories, branches, tags and descriptions.
- Copies GitHub release notes and assets, skipping already-created releases and same-name attachments.
- Supports scheduled GitHub Actions and local execution.

The scripts are configured for the maintainer's GitHub and Gitee accounts. Adapt account names, skip lists and repository lists before reuse. Review the mirror behavior before using it: the mirror script may update branches, tags, descriptions and repository visibility on Gitee. Supply tokens through environment variables or repository secrets; never commit them.

See [sync.sh](sync.sh), [sync_releases.py](sync_releases.py) and [workflow](.github/workflows/sync.yml).
