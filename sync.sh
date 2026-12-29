#!/usr/bin/env bash
# A股监控数据同步：重建网页并推送 GitHub。监控任务每轮写完日志后调用。
set -e
cd "$(dirname "$0")"
python3 daban.py || true
python3 build.py
git add index.html data.json build.py sync.sh README.md picks.json daban.py daban.json daban_cache.json
if git diff --cached --quiet; then
  echo "no changes, skip push"
  exit 0
fi
git commit -q -m "盘面数据更新 $(TZ=Asia/Shanghai date '+%Y-%m-%d %H:%M')"
git push -q origin main
echo "synced $(TZ=Asia/Shanghai date '+%Y-%m-%d %H:%M')"
