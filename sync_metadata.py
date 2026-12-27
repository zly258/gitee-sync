#!/usr/bin/env python3
"""Sync public GitHub repository About information and project labels to Gitee."""
import argparse
import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

GITHUB_USER = "zly258"
GITEE_USER = "zhangly258"
SKIP = {"gitee-sync"}
# Gitee's project page accepts at most five labels. Prefer project-specific
# discovery terms, not generic language/framework tags, for known repositories.
PREFERRED = {
    "3dbrowser": "3d-viewer bim ifc instancing streaming",
    "cadai": "autocad ai mcp automation engineering-drawing",
    "dxfviewer": "dxf-viewer dxf autocad engineering-drawing webgl",
    "ifc-viewer-pro": "ifc-viewer bim-viewer ifc bcf web-ifc",
    "ifc2glb": "ifc2glb ifc glb bim converter",
    "inventor-dev-skills": "autodesk-inventor agent-skills inventor addin automation",
    "inventormodel": "autodesk-inventor parametric-modeling dsl agent-skills mcp",
    "mesh2step": "mesh-to-step stl-to-step reverse-engineering opencascade brep",
    "microstation-addin-skill": "microstation microstation-connect agent-skills addin automation",
    "occad": "cad-editor cad avalonia opencascade engineering-drawing",
    "occt-examples": "occt opencascade examples tutorials 3d-viewer",
    "occtbim": "bim piping steel-structure occt hvac",
    "occtcsharpbridge": "occt csharp geometric-modeling step interop",
    "ocscript": "parametric-modeling cad opencascade mcp step",
    "offlinetranslator": "translation offline local-llm gguf engineering",
    "p3dpypad": "plant3d parametric-modeling agent-skills catalog piping",
    "paracad": "parametric-modeling visual-programming node-editor cad procedural-modeling",
    "pdf2cad": "pdf-to-dxf engineering-drawing dxf vector cad",
    "qtosg": "openscenegraph qt 3d-viewer gltf osg",
    "ribbonlib": "ribbon qt-widgets qt ui cpp",
    "steelstructuresuite": "steel-structure structural-engineering parametric-modeling autocad zwcad",
    "step2dxf": "step-to-dxf engineering-drawing hidden-line-removal dimensioning bom",
    "wpf-ui-style": "wpf agent-skills design-system xaml material-design",
}


class ApiError(RuntimeError):
    def __init__(self, status, operation):
        self.status = status
        super().__init__(f"{operation}: HTTP {status}")


def request(host, path, token="", *, method="GET", body=None, gitee=False):
    url = f"https://{host}{path}"
    headers = {"Accept": "application/json", "User-Agent": "gitee-sync/metadata"}
    if token:
        if gitee:
            url += ("&" if "?" in url else "?") + urlencode({"access_token": token})
        else:
            headers["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    try:
        with urlopen(Request(url, data=data, headers=headers, method=method), timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        # Never include credential-bearing URLs or response bodies in CI logs.
        raise ApiError(exc.code, f"{method} {path.split('?')[0]}") from None
    except (URLError, TimeoutError, ValueError) as exc:
        raise RuntimeError(f"{method} {path.split('?')[0]}: {type(exc).__name__}") from None


def eligible(repo):
    return (repo.get("private") is False and repo.get("fork") is False
            and repo.get("owner", {}).get("login", "").lower() == GITHUB_USER.lower()
            and isinstance(repo.get("name"), str) and repo["name"] not in SKIP)


def github_repositories(token):
    selected = []
    for page in range(1, 11):
        repos = request("api.github.com", f"/users/{GITHUB_USER}/repos?type=owner&per_page=100&page={page}", token)
        if not isinstance(repos, list):
            raise RuntimeError("GitHub returned an invalid repository list")
        selected.extend(r for r in repos if eligible(r))
        if len(repos) < 100:
            return selected
    raise RuntimeError("GitHub pagination exceeded safety limit")


def select_labels(name, topics):
    if not isinstance(topics, list) or not all(isinstance(x, str) for x in topics):
        raise ValueError("Invalid GitHub topics response")
    valid = {t for t in topics if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,33}", t)}
    order = PREFERRED.get(name.lower(), "").split()
    # Deterministic fallback, restricted to actual GitHub topics.
    return list(dict.fromkeys(t for t in order + sorted(valid) if t in valid))[:5]


def label_names(value):
    if not isinstance(value, list):
        raise ValueError("Invalid Gitee project labels response")
    result = []
    for label in value:
        name = label if isinstance(label, str) else label.get("name") if isinstance(label, dict) else None
        if not isinstance(name, str):
            raise ValueError("Invalid Gitee label entry")
        result.append(name.strip().casefold())
    return set(result)


def sync_one(repo, github_token, gitee_token, dry_run=False):
    if not eligible(repo):
        return "skip"
    name = repo["name"]
    gh_path = "/repos/" + quote(GITHUB_USER, safe="") + "/" + quote(name, safe="")
    # Recheck the source immediately before writing; never sync a private/fork repo.
    source = request("api.github.com", gh_path, github_token)
    if not eligible(source) or source["name"] != name:
        return "skip"
    gt_path = "/api/v5/repos/" + quote(GITEE_USER, safe="") + "/" + quote(name, safe="")
    dest = request("gitee.com", gt_path, gitee_token, gitee=True)
    if dest.get("private") is not False or dest.get("full_name", "").lower() != f"{GITEE_USER}/{name}".lower():
        print(f"{name}: skipped (destination is private or owner mismatch)")
        return "skip"
    topics = source.get("topics")
    if topics is None:
        topics = request("api.github.com", gh_path + "/topics", github_token).get("names")
    labels = select_labels(name, topics)
    actual = label_names(request("gitee.com", gt_path + "/project_labels", gitee_token, gitee=True))
    patch = {"name": dest["name"]}
    # Blank source fields are not permission to erase Gitee-specific content.
    for key in ("description", "homepage"):
        value = source.get(key)
        if isinstance(value, str) and value.strip() and value != dest.get(key):
            patch[key] = value
    expected = {label.casefold() for label in labels}
    update_labels = bool(labels) and expected != actual
    if dry_run:
        print(f"{name}: About fields={','.join(k for k in patch if k != 'name') or '-'}; labels={','.join(labels) or '-'}; label update={update_labels}")
        return "pending" if len(patch) > 1 or update_labels else "unchanged"
    if len(patch) > 1:
        request("gitee.com", gt_path, gitee_token, method="PATCH", body=patch, gitee=True)
        checked = request("gitee.com", gt_path, gitee_token, gitee=True)
        if any(checked.get(k) != v for k, v in patch.items() if k != "name"):
            raise RuntimeError("Gitee About read-back mismatch")
    if update_labels:
        request("gitee.com", gt_path + "/project_labels", gitee_token, method="PUT", body=labels, gitee=True)
        checked = label_names(request("gitee.com", gt_path + "/project_labels", gitee_token, gitee=True))
        if checked != expected:
            missing = sorted(expected - checked)
            unexpected = sorted(checked - expected)
            raise RuntimeError(f"Gitee labels read-back mismatch: missing={missing!r}, unexpected={unexpected!r}")
    print(f"{name}: About verified; labels={','.join(labels) or '(source empty, preserved)'}")
    return "updated" if len(patch) > 1 or update_labels else "unchanged"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="read public metadata without making changes")
    args = parser.parse_args()
    gt = os.environ.get("GITEE_TOKEN", "")
    gh = os.environ.get("GITHUB_TOKEN", "")
    if not args.dry_run and not gt:
        parser.error("GITEE_TOKEN is required")
    counts = {k: 0 for k in ("updated", "unchanged", "pending", "skip", "failed")}
    repos = github_repositories(gh)
    for repo in repos:
        try:
            result = sync_one(repo, gh, gt, args.dry_run)
            counts[result] += 1
        except (ApiError, RuntimeError, ValueError, KeyError) as exc:
            counts["failed"] += 1
            print(f"{repo['name']}: FAILED: {exc}", file=sys.stderr)
    print("Metadata:", json.dumps(counts, ensure_ascii=False))
    return int(counts["failed"] > 0)


if __name__ == "__main__":
    sys.exit(main())
