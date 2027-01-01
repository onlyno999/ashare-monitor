#!/usr/bin/env python3
"""打板统计：从监控记录抽梯队代表股，算买入涨停次日溢价。
口径：信号日涨停收盘买入，次一交易日收盘卖出；溢价=次日涨跌幅，
成功=次日收红，连板=次日涨幅≥9.8%，大面=次日跌幅≤-5%。
代码经东方财富联想接口核实，日K经腾讯行情接口，带本地缓存。"""
import json, re, os, glob, urllib.request, urllib.parse, time

OUT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(OUT, "daban_cache.json")
MEM = os.path.expanduser("~/memory")
LINE = re.compile(r"^-?\s*\[(\d{2}:\d{2})\]\s*(.+)$")
PAT = re.compile(r"(?:最高\s*)?(\d+)\s*(?:连板|板)\s*([一-龥A-Za-z]{2,6})")
BAD = set("断层晋级梯队代表个股题材方向主线领涨最高连板涨停跌停炸板封板情绪退潮修复主升观望谨慎积极强弱")

def http_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))

cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {"codes": {}, "klines": {}}

def resolve_code(name):
    if name in cache["codes"]:
        return cache["codes"][name]
    code = None
    try:
        u = "https://searchapi.eastmoney.com/api/suggest/get?input=" + urllib.parse.quote(name) + "&type=14&count=5"
        data = http_json(u).get("QuotationCodeTable", {}).get("Data") or []
        for d in data:
            if d.get("Name") == name and d.get("Classify") == "AStock":
                code = d["Code"]; break
    except Exception:
        pass
    cache["codes"][name] = code
    return code

def kline(code):
    from datetime import datetime, timezone, timedelta
    today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    if code in cache["klines"] and cache["klines"][code].get("fetched") == today:
        return cache["klines"][code]["rows"]
    mkt = "sh" if code[0] in "69" else ("bj" if code[0] in "48" else "sz")
    rows = []
    try:
        u = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={mkt}{code},day,2026-09-01,2027-01-31,320,qfq"
        d = http_json(u)["data"][f"{mkt}{code}"]
        raw = d.get("qfqday") or d.get("day") or []
        rows = [[r[0], float(r[2])] for r in raw]  # 日期, 收盘
    except Exception:
        pass
    if not rows:
        # 抓取失败不写缓存，避免空数据被当成今日已抓、整天不再重试
        return cache["klines"].get(code, {}).get("rows", [])
    from datetime import datetime, timezone, timedelta
    cache["klines"][code] = {"until": rows[-1][0], "rows": rows,
                             "fetched": datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")}
    return rows

# 抽样本：每个交易日取盘后/最晚一条记录里的梯队股（同日同股去重，保留最高板数）
samples = {}
for path in sorted(glob.glob(os.path.join(MEM, "20*.md"))):
    date = os.path.basename(path)[:-3]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        continue
    for raw in open(path, encoding="utf-8", errors="ignore"):
        m = LINE.match(raw.strip())
        if not m:
            continue
        text = m.group(2)
        if "上证" not in text and "沪指" not in text:
            continue
        for boards, name in PAT.findall(text):
            name = re.split(r"[、，。；：/（(]", name)[0]
            if len(name) < 2 or any(c in BAD for c in name):
                continue
            key = (date, name)
            if key not in samples or int(boards) > samples[key]:
                samples[key] = int(boards)

# 只统计当月（用户2027-01-01亲令）：买入日在当月的样本才进统计，跨月自动清零重算
from datetime import datetime, timezone, timedelta
CUR_MONTH = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m")
samples = {k: v for k, v in samples.items() if k[0][:7] == CUR_MONTH}

rows = []
for (date, name), boards in sorted(samples.items()):
    code = resolve_code(name)
    if not code:
        continue
    kl = kline(code)
    idx = next((i for i, r in enumerate(kl) if r[0] == date), None)
    buy_price = round(kl[idx][1], 2) if idx is not None else None
    if idx is None or idx + 1 >= len(kl):
        rows.append({"date": date, "name": name, "code": code, "boards": boards,
                     "buy_price": buy_price, "next": None})
        continue
    chg = (kl[idx + 1][1] / kl[idx][1] - 1) * 100
    rows.append({"date": date, "name": name, "code": code, "boards": boards,
                 "buy_price": buy_price, "sell_price": round(kl[idx + 1][1], 2),
                 "next_date": kl[idx + 1][0], "next": round(chg, 2)})

json.dump(cache, open(CACHE, "w"), ensure_ascii=False)
done = [r for r in rows if r["next"] is not None]
stat = {
    "samples": len(done),
    "avg": round(sum(r["next"] for r in done) / len(done), 2) if done else None,
    "win_rate": round(sum(1 for r in done if r["next"] > 0) / len(done) * 100) if done else None,
    "lianban_rate": round(sum(1 for r in done if r["next"] >= 9.8) / len(done) * 100) if done else None,
    "damian_rate": round(sum(1 for r in done if r["next"] <= -5) / len(done) * 100) if done else None,
    "rows": rows[-30:],
}
json.dump(stat, open(os.path.join(OUT, "daban.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: stat[k] for k in ("samples", "avg", "win_rate", "lianban_rate", "damian_rate")}, ensure_ascii=False))
for r in rows[-12:]:
    print(r)
