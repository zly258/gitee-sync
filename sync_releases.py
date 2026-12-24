#!/usr/bin/env python3
# 将 GitHub 仓库的 Releases(说明文字+附件) 同步到 Gitee
# 幂等：已存在的 release 跳过创建，已上传的同名附件跳过上传
# 用法: GITEE_TOKEN=xxx GITHUB_TOKEN=xxx python -I sync_releases.py
import json
import os
import sys
import tempfile
import urllib.request
import urllib.error

GITHUB_USER = "zly258"
GITEE_USER = "zhangly258"
REPOS = [
    "3dbrowser", "CADAI", "Ifc2Glb", "InventorModel", "OCCAD",
    "OCCT-Examples", "OCCTBIM", "OCScript", "OcctCSharpBridge",
    "OfflineTranslator", "P3dPyPad", "PDF2CAD", "QtOsg", "RibbonLib",
    "SteelStructureSuite", "dxfviewer", "ifc-viewer-pro",
    "inventor-dev-skills", "mesh2step", "microstation-addin-skill",
    "paracad", "wpf-ui-style",
]

GITEE_TOKEN = os.environ.get("GITEE_TOKEN", "")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN", "")
if os.environ.get("SYNC_REPOS"):
    REPOS = os.environ["SYNC_REPOS"].split()
if not GITEE_TOKEN:
    sys.exit("错误: 缺少 GITEE_TOKEN 环境变量")

GH_HEADERS = {
    "User-Agent": "gitee-release-sync",
    "Accept": "application/vnd.github+json",
}
if GITHUB_TOKEN:
    GH_HEADERS["Authorization"] = "Bearer " + GITHUB_TOKEN


def gh_get(url):
    req = urllib.request.Request(url, headers=GH_HEADERS)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def gitee_req(method, url, data=None, headers=None):
    """返回 (status_code, body_bytes)。HTTP 错误不抛异常，方便逐项容错。"""
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def gitee_json(method, url, payload):
    body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    return gitee_req(method, url, body, headers)


def list_releases(repo):
    code, body = gitee_req(
        "GET",
        "https://gitee.com/api/v5/repos/%s/%s/releases?access_token=%s&per_page=100"
        % (GITEE_USER, repo, GITEE_TOKEN),
    )
    if code != 200:
        return None
    return json.loads(body.decode("utf-8"))


def list_assets(repo, release_id):
    """返回该 release 已有附件名集合；查询失败返回 None。"""
    code, body = gitee_req(
        "GET",
        "https://gitee.com/api/v5/repos/%s/%s/releases/%s/attach_files?access_token=%s"
        % (GITEE_USER, repo, release_id, GITEE_TOKEN),
    )
    if code != 200:
        return None
    try:
        data = json.loads(body.decode("utf-8"))
        return {a.get("name") or a.get("file_name") or "" for a in data}
    except Exception:
        return None


def build_multipart(token, filename, filedata):
    boundary = "----giteesyncboundary"
    parts = [
        ("--%s\r\nContent-Disposition: form-data; name=\"access_token\"\r\n\r\n%s\r\n"
         % (boundary, token)).encode("utf-8"),
        ("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\n"
         "Content-Type: application/octet-stream\r\n\r\n" % (boundary, filename)).encode("utf-8"),
        filedata,
        ("\r\n--%s--\r\n" % boundary).encode("utf-8"),
    ]
    return b"".join(parts), {"Content-Type": "multipart/form-data; boundary=%s" % boundary}


created = failed = assets_ok = assets_fail = 0

for repo in REPOS:
    print("== 仓库: %s" % repo, flush=True)

    # GitHub 侧 release 列表（跳过 draft：draft 没有 tag，且外部看不到）
    try:
        releases = gh_get(
            "https://api.github.com/repos/%s/%s/releases?per_page=100" % (GITHUB_USER, repo)
        )
    except Exception as e:
        print("   获取 GitHub releases 失败: %s" % e, flush=True)
        failed += 1
        continue
    releases = [r for r in releases if not r.get("draft")]
    # GitHub 返回"最新在前"；Gitee 按创建时间排序(后建在前)，从旧到新创建才能保证最新排最上
    releases.sort(key=lambda r: r.get("created_at") or "")
    if not releases:
        print("   无 release，跳过", flush=True)
        continue

    # Gitee 侧已有 release: tag -> id（可重复运行，幂等）
    gitee_releases = list_releases(repo)
    if gitee_releases is None:
        print("   获取 Gitee releases 失败，跳过", flush=True)
        failed += 1
        continue
    rel_map = {r.get("tag_name"): r.get("id") for r in gitee_releases if r.get("tag_name")}

    for rel in releases:
        tag = rel.get("tag_name") or ""
        if not tag:
            continue

        if tag in rel_map:
            release_id = rel_map[tag]
            print("   已存在，检查附件: %s (%s)" % (tag, rel.get("name")), flush=True)
        else:
            code, body = gitee_json(
                "POST",
                "https://gitee.com/api/v5/repos/%s/%s/releases" % (GITEE_USER, repo),
                {
                    "access_token": GITEE_TOKEN,
                    "tag_name": tag,
                    "target_commitish": tag,  # 标签已随镜像推送存在，指向其自身即可
                    "name": rel.get("name") or tag,
                    # Gitee 要求发行版描述不能为空
                    "body": (rel.get("body") or "").strip() or ("Synced from GitHub release %s" % tag),
                    "prerelease": bool(rel.get("prerelease")),
                },
            )
            if code not in (200, 201):
                print("   创建失败 %s: HTTP %s %s" % (tag, code, body[:200].decode("utf-8", "replace")), flush=True)
                failed += 1
                continue
            release_id = json.loads(body.decode("utf-8")).get("id")
            print("   创建成功: %s (%s)" % (tag, rel.get("name")), flush=True)
            created += 1

        if not rel.get("assets"):
            continue

        existing_assets = list_assets(repo, release_id)
        if existing_assets is None:
            print("      获取已有附件列表失败，本组附件跳过", flush=True)
            assets_fail += len(rel["assets"])
            continue

        # 附件上传
        for asset in rel["assets"]:
            name = asset["name"]
            if name in existing_assets:
                print("      附件已存在: %s" % name, flush=True)
                assets_ok += 1
                continue
            url = asset["browser_download_url"]
            tmp_path = os.path.join(tempfile.gettempdir(), "rel_asset_" + name)
            # Gitee 单个附件上限 100 MB：超出直接跳过，避免无谓下载与超时
            MAX_ATTACH = 100 * 1024 * 1024
            if asset.get("size") and asset["size"] > MAX_ATTACH:
                print("      附件跳过(超 Gitee 100MB 限制): %s" % name, flush=True)
                assets_fail += 1
                continue
            try:
                # 下载偶发超时，最多重试 3 次
                for attempt in range(3):
                    try:
                        req = urllib.request.Request(url, headers=GH_HEADERS)
                        with urllib.request.urlopen(req, timeout=120) as resp, open(tmp_path, "wb") as f:
                            while True:
                                chunk = resp.read(1 << 20)
                                if not chunk:
                                    break
                                f.write(chunk)
                        break
                    except Exception:
                        if attempt == 2:
                            raise
                if os.path.getsize(tmp_path) > MAX_ATTACH:
                    print("      附件跳过(超 Gitee 100MB 限制): %s" % name, flush=True)
                    assets_fail += 1
                    continue
                with open(tmp_path, "rb") as f:
                    filedata = f.read()
                payload, headers = build_multipart(GITEE_TOKEN, name, filedata)
                code2, body2 = gitee_req(
                    "POST",
                    "https://gitee.com/api/v5/repos/%s/%s/releases/%s/attach_files"
                    % (GITEE_USER, repo, release_id),
                    payload,
                    headers,
                )
                if code2 in (200, 201):
                    print("      附件 OK: %s" % name, flush=True)
                    assets_ok += 1
                else:
                    print("      附件失败 %s: HTTP %s %s" % (name, code2, body2[:200].decode("utf-8", "replace")), flush=True)
                    assets_fail += 1
            except Exception as e:
                print("      附件失败 %s: %s" % (name, e), flush=True)
                assets_fail += 1
            finally:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)

print(flush=True)
print("========== 完成 ==========", flush=True)
print("创建 release: %d, 创建失败: %d" % (created, failed), flush=True)
print("附件成功: %d, 附件失败: %d" % (assets_ok, assets_fail), flush=True)
