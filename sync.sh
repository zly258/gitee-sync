#!/usr/bin/env bash
# 将 GitHub 用户的所有公开非 fork 仓库镜像同步到 Gitee
# 用法: GITEE_TOKEN=xxx bash sync.sh
set -uo pipefail

GITHUB_USER="zly258"
GITEE_USER="zhangly258"
# 空格分隔，跳过不同步的仓库（控制器仓库自身）
SKIP_REPOS="gitee-sync"

if [ -z "${GITEE_TOKEN:-}" ]; then
  echo "错误: 请先设置 GITEE_TOKEN 环境变量" >&2
  exit 1
fi

# Actions 里可选传入 GITHUB_TOKEN，避免匿名 API 限流
GH_AUTH=()
if [ -n "${GITHUB_TOKEN:-}" ]; then
  GH_AUTH=(-H "Authorization: Bearer ${GITHUB_TOKEN}")
fi

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT
export GIT_TERMINAL_PROMPT=0

failed=""
synced=0
skipped=0
created=0

page=1
while :; do
  resp=$(curl -sf "${GH_AUTH[@]}" "https://api.github.com/users/${GITHUB_USER}/repos?per_page=100&page=${page}") || {
    echo "错误: 获取 GitHub 仓库列表失败 (page ${page})" >&2
    exit 1
  }
  # 每个仓库对象中 full_name / private / fork 各出现一次，顺序一致，可按下标配对
  mapfile -t names < <(echo "$resp" | grep '"full_name"' | sed -E 's/.*"full_name": *"([^"]+)".*/\1/')
  mapfile -t privs < <(echo "$resp" | grep '"private"' | sed -E 's/.*"private": *(true|false).*/\1/')
  mapfile -t forks < <(echo "$resp" | grep '"fork":' | sed -E 's/.*"fork": *(true|false).*/\1/')

  [ ${#names[@]} -eq 0 ] && break

  for i in "${!names[@]}"; do
    name="${names[i]#*/}"   # 去掉 "用户名/" 前缀

    case " $SKIP_REPOS " in
      *" $name "*) echo "== 跳过(排除列表): $name"; skipped=$((skipped+1)); continue ;;
    esac
    if [ "${privs[i]:-false}" = "true" ]; then
      echo "== 跳过(私有): $name"; skipped=$((skipped+1)); continue
    fi
    if [ "${forks[i]:-false}" = "true" ]; then
      echo "== 跳过(fork): $name"; skipped=$((skipped+1)); continue
    fi

    echo "== 同步: $name"

    # 0) 若仓库存在但被 Gitee 风控转为私有，自动改回公开
    repo_priv=$(curl -s "https://gitee.com/api/v5/repos/${GITEE_USER}/${name}?access_token=${GITEE_TOKEN}" \
      | grep '"private"' | sed -E 's/.*"private": *(true|false).*/\1/')
    if [ "$repo_priv" = "true" ]; then
      curl -s -o /dev/null -X PATCH "https://gitee.com/api/v5/repos/${GITEE_USER}/${name}" \
        -H "Content-Type: application/json" \
        -d "{\"access_token\":\"${GITEE_TOKEN}\",\"name\":\"${name}\",\"private\":false}"
      echo "   已将 $name 恢复为公开"
    fi

    # 0.5) 同步仓库简介（以 GitHub 为准，不一致则更新；无简介则跳过）
    gh_desc=$(curl -sf "${GH_AUTH[@]}" "https://api.github.com/repos/${GITHUB_USER}/${name}" \
      | grep '"description"' | head -1 | sed -E 's/.*"description": *"([^"]*)".*/\1/')
    if [ -n "$gh_desc" ]; then
      gt_desc=$(curl -s "https://gitee.com/api/v5/repos/${GITEE_USER}/${name}?access_token=${GITEE_TOKEN}" \
        | grep '"description"' | head -1 | sed -E 's/.*"description": *"([^"]*)".*/\1/')
      if [ "$gh_desc" != "$gt_desc" ]; then
        # JSON 转义描述中的引号
        gh_desc_esc=$(echo "$gh_desc" | sed 's/"/\\"/g')
        curl -s -o /dev/null -X PATCH "https://gitee.com/api/v5/repos/${GITEE_USER}/${name}" \
          -H "Content-Type: application/json" \
          -d "{\"access_token\":\"${GITEE_TOKEN}\",\"name\":\"${name}\",\"description\":\"${gh_desc_esc}\"}"
        echo "   已同步简介: $name"
      fi
    fi

    # 1) Gitee 上不存在则创建（带 token 查询，匿名查询会漏掉新建仓库）
    status=$(curl -s -o /dev/null -w '%{http_code}' "https://gitee.com/api/v5/repos/${GITEE_USER}/${name}?access_token=${GITEE_TOKEN}")
    if [ "$status" != "200" ]; then
      # 取 GitHub 简介用于建仓
      gh_desc_new=$(curl -sf "${GH_AUTH[@]}" "https://api.github.com/repos/${GITHUB_USER}/${name}" \
        | grep '"description"' | head -1 | sed -E 's/.*"description": *"([^"]*)".*/\1/' | sed 's/"/\\"/g')
      create_resp=$(curl -s -w '\n%{http_code}' -X POST "https://gitee.com/api/v5/user/repos" \
        -H "Content-Type: application/json" \
        -d "{\"access_token\":\"${GITEE_TOKEN}\",\"name\":\"${name}\",\"private\":false,\"auto_init\":false,\"description\":\"${gh_desc_new}\"}")
      code=$(echo "$create_resp" | tail -n1)
      # 422 且提示"已存在"时视为成功（并发/索引延迟导致重复创建）
      if [ "$code" = "422" ] && echo "$create_resp" | grep -q "已存在"; then
        echo "   仓库已存在，继续推送"
      elif [ "$code" != "201" ]; then
        echo "   创建仓库失败 (HTTP $code): $(echo "$create_resp" | head -n1)"
        failed="$failed $name"
        continue
      else
        echo "   已在 Gitee 创建仓库 $name"
        created=$((created+1))
      fi
    fi

    # 2) 裸镜像克隆 GitHub 仓库
    repo_dir="$WORK_DIR/${name}.git"
    if ! git clone --quiet --mirror "https://github.com/${GITHUB_USER}/${name}.git" "$repo_dir"; then
      echo "   克隆失败: $name"
      failed="$failed $name"
      continue
    fi

    # 3) 删除 GitHub 提供的 refs/pull/* 引用（推回会报错，Gitee 也不需要）
    (cd "$repo_dir" && git for-each-ref --format 'delete %(refname)' refs/pull | git update-ref --stdin) || true

    # 4) 镜像推送到 Gitee（输出中的 token 做脱敏）
    if (cd "$repo_dir" && git push --mirror "https://${GITEE_USER}:${GITEE_TOKEN}@gitee.com/${GITEE_USER}/${name}.git" 2>&1 \
        | sed "s/${GITEE_TOKEN}/***TOKEN***/g"); then
      echo "   推送成功: $name"
      synced=$((synced+1))
    else
      echo "   推送失败: $name"
      failed="$failed $name"
    fi
  done

  page=$((page+1))
  [ $page -gt 10 ] && break   # 安全上限：最多 1000 个仓库

done

echo
echo "========== 完成 =========="
echo "成功同步: $synced 个（其中新建 $created 个）"
echo "跳过: $skipped 个"
if [ -n "$failed" ]; then
  echo "失败:$failed"
  exit 1
fi
