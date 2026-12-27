# gitee-sync

**Mirror your public GitHub projects and releases to Gitee without manually keeping two hosting sites in sync.**

[简体中文](README.zh-CN.md)

- Syncs public, non-fork repositories, branches and Git tags.
- Mirrors About descriptions, project website URLs and up to five relevant GitHub Topics as Gitee project labels; verifies changes by reading them back.
- Copies GitHub release notes and assets, skipping already-created releases and same-name attachments.
- Supports scheduled GitHub Actions and local execution.

The scripts are configured for the maintainer's GitHub and Gitee accounts. Adapt account names, skip lists and repository lists before reuse. Review the mirror behavior before using it: the mirror script may update branches, tags, descriptions and repository visibility on Gitee. Supply tokens through environment variables or repository secrets; never commit them.

Use the manual workflow's `metadata_only` option to refresh About and project labels without pushing Git or uploading releases. The metadata step skips private Gitee destinations and preserves fields when the source is empty.

See [sync_metadata.py](sync_metadata.py), [sync.sh](sync.sh), [sync_releases.py](sync_releases.py) and [workflow](.github/workflows/sync.yml).
