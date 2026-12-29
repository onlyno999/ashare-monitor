#!/usr/bin/env python3
"""从 ~/memory/YYYY-MM-DD.md 抽取 A股监控记录，生成 index.html + data.json。
只抽带时间戳的盘中/盘后记录行，排除记忆抽取噪音与非交易时段跳过行。"""
import json, re, glob, os, html
from datetime import datetime, timezone, timedelta

MEM = os.path.expanduser("~/memory")
OUT = os.path.dirname(os.path.abspath(__file__))
CST = timezone(timedelta(hours=8))

LINE = re.compile(r"^-?\s*\[(\d{2}:\d{2})\]\s*(.+)$")
SKIP = re.compile(r"非交易|跳过|休市|未到交易|不在交易|记忆归档|flush|未完成|结果未返回|浏览器任务")
KEY = re.compile(r"A股|大盘风险预警|盘后|盘中")

def classify(t):
    m = re.search(r"【([^】]{2,8})】", t)
    if m and any(k in m.group(1) for k in ("预警", "中性", "空仓", "买入", "机会")):
        return "预警" if "预警" in m.group(1) else m.group(1)
    if "大盘风险预警" in t and not re.search(r"(不发|未触发|不触发|解除|撤销|未达)[^，。；]{0,6}大盘风险预警", t):
        return "预警"
    if "买入" in t and ("信号" in t or "提示" in t or "买入 买入" in t) and "不喊买入" not in t: return "买入"
    if "机会提示" in t and "撤销" not in t: return "机会"
    if "提示空仓" in t: return "提示空仓"
    if "空仓" in t: return "空仓"
    if "中性偏谨慎" in t: return "中性偏谨慎"
    if "中性偏积极" in t or "中性偏强" in t or "中性偏多" in t: return "中性偏强"
    if "中性" in t: return "中性"
    return "记录"

def kind(t):
    if "盘后" in t or "收盘" in t: return "盘后"
    if "周" in t[:12] and "总结" in t: return "周度"
    return "盘中"

entries = []
for path in sorted(glob.glob(os.path.join(MEM, "20*.md"))):
    date = os.path.basename(path)[:-3]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        continue
    for raw in open(path, encoding="utf-8", errors="ignore"):
        m = LINE.match(raw.strip())
        if not m:
            continue
        tm, text = m.group(1), m.group(2).strip()
        if not KEY.search(text) or SKIP.search(text):
            continue
        if "上证" not in text and "沪指" not in text and "指数" not in text:
            continue
        entries.append({"date": date, "time": tm, "kind": kind(text),
                        "signal": classify(text), "text": text})

# 去重（同日同时同文）
seen, uniq = set(), []
for e in entries:
    k = (e["date"], e["time"], e["text"][:80])
    if k not in seen:
        seen.add(k); uniq.append(e)
entries = sorted(uniq, key=lambda e: (e["date"], e["time"]), reverse=True)

latest = entries[0] if entries else None
now = datetime.now(CST).strftime("%Y-%m-%d %H:%M")
data = {"updated": now, "count": len(entries), "latest": latest, "entries": entries}
with open(os.path.join(OUT, "data.json"), "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=1)

COLORS = {"预警": "#f6465d", "空仓": "#f0b90b", "提示空仓": "#f0b90b",
          "买入": "#2ebd85", "机会": "#2ebd85"}
def color(sig):
    for k, v in COLORS.items():
        if sig.startswith(k): return v
    return "#7d8aa5"

# 最新一条关键数字（尽力解析，解析不到就不显示）
def nums(t):
    out = []
    for name, pat in [("上证", r"(?:上证|沪指)\s*([\d.]+)[（/ ]*([+-][\d.]+%)"),
                      ("深成", r"深成(?:指)?\s*([\d.]+)[（/ ]*([+-][\d.]+%)"),
                      ("创业板", r"创业板\s*([\d.]+)[（/ ]*([+-][\d.]+%)")]:
        m = re.search(pat, t)
        if m: out.append((name, m.group(1), m.group(2)))
    m = re.search(r"成交(?:额)?约?\s*([\d.]+)\s*(万亿|亿)", t)
    if m: out.append(("成交额", m.group(1) + m.group(2), ""))
    m = re.search(r"上涨\s*(\d+)\s*(?:家|只)?\s*/\s*下跌\s*(\d+)", t)
    if m: out.append(("上涨/下跌", f"{m.group(1)} / {m.group(2)}", ""))
    m = re.search(r"涨停\s*(\d+)", t)
    if m: out.append(("涨停", m.group(1) + " 家", ""))
    m = re.search(r"跌停\s*(\d+)", t)
    if m: out.append(("跌停", m.group(1) + " 家", ""))
    return out

cards = ""
if latest:
    for name, val, pct in nums(latest["text"]):
        cls = "up" if pct.startswith("+") else ("down" if pct.startswith("-") else "")
        cards += f'<div class="card"><div class="k">{name}</div><div class="v {cls}">{val}</div><div class="p {cls}">{pct}</div></div>'

days = {}
for e in entries:
    days.setdefault(e["date"], []).append(e)

sections = ""
for date in sorted(days, reverse=True):
    rows = ""
    for e in days[date]:
        c = color(e["signal"])
        rows += (f'<div class="row" data-sig="{html.escape(e["signal"])}">'
                 f'<span class="tm">{e["time"]}</span>'
                 f'<span class="badge" style="--c:{c}">{html.escape(e["signal"])}</span>'
                 f'<span class="kind">{e["kind"]}</span>'
                 f'<p>{html.escape(e["text"])}</p></div>')
    sections += f'<section class="day"><h2>{date}</h2>{rows}</section>'

sig = latest["signal"] if latest else "—"
lc = color(sig)
page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>A股盘面监控 · 纪律信号台</title>
<style>
*{{box-sizing:border-box;margin:0}}body{{background:#0b0e14;color:#e6e9f0;font:15px/1.65 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;padding:20px 14px 60px}}
.wrap{{max-width:880px;margin:auto}}
header{{text-align:center;padding:26px 0 8px}}h1{{font-size:26px;letter-spacing:2px}}
.sub{{color:#7d8aa5;font-size:13px;margin-top:6px}}
.banner{{margin:20px 0;padding:22px;border-radius:16px;text-align:center;background:linear-gradient(135deg,{lc}26,#121826);border:1px solid {lc}66}}
.banner .sig{{font-size:40px;font-weight:800;color:{lc};letter-spacing:4px}}
.banner .when{{color:#9aa7bf;font-size:13px;margin-top:4px}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(118px,1fr));gap:10px;margin:14px 0 6px}}
.card{{background:#121826;border:1px solid #1e2739;border-radius:12px;padding:12px;text-align:center}}
.card .k{{color:#7d8aa5;font-size:12px}}.card .v{{font-size:19px;font-weight:700;margin:2px 0}}
.card .p{{font-size:13px}}.up{{color:#f6465d}}.down{{color:#2ebd85}}
.tools{{display:flex;gap:8px;flex-wrap:wrap;margin:20px 0 4px}}
.chip{{background:#121826;border:1px solid #26314a;color:#c6cede;border-radius:999px;padding:5px 14px;cursor:pointer;font-size:13px}}
.chip.on{{background:#2b3a5c;color:#fff;border-color:#3d5484}}
input{{flex:1;min-width:160px;background:#121826;border:1px solid #26314a;border-radius:999px;color:#e6e9f0;padding:6px 16px;font-size:14px;outline:none}}
.day h2{{font-size:16px;color:#9aa7bf;margin:26px 0 10px;padding-bottom:6px;border-bottom:1px solid #1e2739}}
.row{{display:grid;grid-template-columns:52px 86px 44px 1fr;gap:10px;align-items:start;background:#101623;border:1px solid #1a2336;border-radius:12px;padding:12px 14px;margin-bottom:8px}}
.tm{{color:#7d8aa5;font-variant-numeric:tabular-nums;padding-top:1px}}
.badge{{color:var(--c);border:1px solid var(--c);border-radius:999px;text-align:center;font-size:12px;padding:1px 4px;white-space:nowrap}}
.kind{{color:#5f6d88;font-size:12px;padding-top:2px}}
.row p{{color:#cdd5e4;font-size:14px;word-break:break-all}}
footer{{text-align:center;color:#5f6d88;font-size:12px;margin-top:36px}}
@media(max-width:600px){{.row{{grid-template-columns:48px 80px 1fr}}.kind{{display:none}}.banner .sig{{font-size:32px}}}}
</style></head><body><div class="wrap">
<header><h1>A股盘面监控</h1><div class="sub">纪律信号台 · 共 {len(entries)} 条记录 · 更新于 {now}（北京时间）</div></header>
<div class="banner"><div class="sig">{html.escape(sig)}</div>
<div class="when">最新结论 · {latest["date"]} {latest["time"]} {latest["kind"]} · 信号我叫，决定你做</div></div>
<div class="cards">{cards}</div>
<div class="tools">
<button class="chip on" data-f="">全部</button><button class="chip" data-f="预警">预警</button>
<button class="chip" data-f="空仓">空仓</button><button class="chip" data-f="中性">中性</button>
<button class="chip" data-f="买入">买入/机会</button>
<input id="q" placeholder="搜索题材、个股、数字…"></div>
{sections}
<footer>公开数据或有延迟，仅供复盘参考，不构成投资建议</footer>
</div><script>
const chips=document.querySelectorAll('.chip'),q=document.getElementById('q');let f='';
function apply(){{const s=q.value.trim();document.querySelectorAll('.row').forEach(r=>{{
const okF=!f||r.dataset.sig.includes(f)||(f==='买入'&&r.dataset.sig.includes('机会'));
const okQ=!s||r.textContent.includes(s);r.style.display=okF&&okQ?'':'none'}});
document.querySelectorAll('.day').forEach(d=>{{d.style.display=[...d.querySelectorAll('.row')].some(r=>r.style.display!=='none')?'':'none'}})}}
chips.forEach(c=>c.onclick=()=>{{chips.forEach(x=>x.classList.remove('on'));c.classList.add('on');f=c.dataset.f;apply()}});
q.oninput=apply;
</script></body></html>"""

with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
    f.write(page)
print(f"entries={len(entries)} latest={latest['date']} {latest['time']} {sig} updated={now}")
