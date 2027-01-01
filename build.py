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

cur_month = entries[0]["date"][:7] if entries else ""
month_entries = [e for e in entries if e["date"].startswith(cur_month)]
days = {}
for e in month_entries:
    days.setdefault(e["date"], []).append(e)



# 信号统计：买入/卖出信号触发时点与成功率（口径：触发后3个自然日上证涨跌，买入涨为成功、卖出跌为成功）
def sh_index(t):
    m = re.search(r"(?:上证|沪指)\s*(\d{4}\.\d+)", t)
    return float(m.group(1)) if m else None

chrono = sorted(entries, key=lambda e: (e["date"], e["time"]))
for e in chrono:
    e["_sh"] = sh_index(e["text"])
BUY_SIG = ("买入", "机会")
SELL_SIG = ("预警", "提示空仓", "空仓")
def events(sigs):
    out, prev = [], False
    for e in chrono:
        cur = any(e["signal"].startswith(s) for s in sigs)
        if cur and not prev and e["_sh"]:
            out.append(e)
        prev = cur
    return out

buy_events = events(BUY_SIG)
sell_events = events(SELL_SIG)

def rounds_of(starts, ends, want_up):
    out = []
    for b in starts:
        s = next((x for x in ends if (x["date"], x["time"]) > (b["date"], b["time"])), None)
        if s:
            chg = (s["_sh"] / b["_sh"] - 1) * 100
            out.append((b, s, chg, chg > 0 if want_up else chg < 0))
        else:
            out.append((b, None, None, None))
    return out

buy_rounds = rounds_of(buy_events, sell_events, True)    # 买入→卖出，涨为成功
sell_rounds = rounds_of(sell_events, buy_events, False)  # 卖出→下次买入，跌为成功（躲开下跌/低位接回）

def summ(rows):
    done = [r for r in rows if r[3] is not None]
    ok = sum(1 for r in done if r[3])
    rate = f"{ok / len(done) * 100:.0f}%" if done else "—"
    avg = f"{sum(r[2] for r in done) / len(done):+.2f}%" if done else "—"
    return done, ok, rate, avg

b_done, b_ok, b_rate, b_avg = summ(buy_rounds)
s_done, s_ok, s_rate, s_avg = summ(sell_rounds)

# 信号价格：左边=喊买入那一刻的上证点位，右边=下一次预警/卖出那一刻的上证点位
sig_left, sig_right = "", ""
for b, s, chg, ok in reversed(buy_rounds[-10:]):
    sig_left += (f'<li><b>{b["date"][5:]} {b["time"]}</b> 喊买入<br>'
                 f'上证 <b>{b["_sh"]:.2f}点</b></li>')
    if s:
        cls = "u" if chg > 0 else "d"
        mark = '<span class="u">✓ 成功</span>' if ok else '<span class="d">✗ 失败</span>'
        sig_right += (f'<li><b>{s["date"][5:]} {s["time"]}</b> {html.escape(s["signal"])}<br>'
                      f'上证 <b>{s["_sh"]:.2f}点</b> <span class="{cls}">{chg:+.2f}%</span> {mark}</li>')
    else:
        sig_right += '<li><b>还没喊卖出</b><br>持仓中，等预警/卖出信号</li>'

stats_html = f"""<section class="picks stats">
<div class="ph"><h2>信号价格统计</h2><span class="pdate">喊买入那一刻的价格 → 下一次预警/卖出那一刻的价格</span></div>
<div class="statgrid">
<div class="stat buy"><div class="sk">喊买入</div><div class="sv">{len(buy_rounds)} 次</div>
<div class="sr">成功率 <b>{b_rate}</b>（到下一次预警/卖出时上证收涨）</div></div>
<div class="stat sell"><div class="sk">预警/卖出（对应）</div><div class="sv">{b_avg}</div>
<div class="sr">平均涨跌 · 成功 {b_ok}/{len(b_done)} 次</div></div></div>
<div class="evcols"><div><b class="u">买入（喊买入那一刻 · 上证点位）</b><ul>{sig_left or "<li>暂无</li>"}</ul></div>
<div><b class="d">卖出（预警/卖出那一刻 · 上证点位）</b><ul>{sig_right or "<li>暂无</li>"}</ul></div></div>
<p class="pnote" style="margin:10px 0 0">左边是我喊买入信号那一刻的上证点位，右边是下一次喊预警/卖出那一刻的上证点位，一行对一行；右边比左边高算这次买入成功。这是大盘信号的价格，不是某只个股的股价。</p></section>"""


# 打板次日溢价统计（daban.py 生成 daban.json）
daban_html = ""
try:
    db = json.load(open(os.path.join(OUT, "daban.json"), encoding="utf-8"))
    left, right = "", ""
    for r in reversed(db.get("rows", [])[-10:]):
        bp = f' · <b>买入价 {r["buy_price"]:.2f}元</b>' if r.get("buy_price") is not None else ""
        left += (f'<li><b>{r["date"][5:]}</b> 买入 {html.escape(r["name"])} {r["code"]} · {r["boards"]}板涨停{bp}</li>')
        if r["next"] is None:
            right += f'<li><b>次日</b> 未到期，明天出结果</li>'
        else:
            cls = "u" if r["next"] > 0 else "d"
            mark = '<span class="u">✓ 成功</span>' if r["next"] > 0 else '<span class="d">✗ 失败</span>'
            tag = "连板" if r["next"] >= 9.8 else ("大面" if r["next"] <= -5 else "")
            sp = f'<b>卖出价 {r["sell_price"]:.2f}元</b> ' if r.get("sell_price") is not None else ""
            right += (f'<li><b>{r["next_date"][5:]}</b> 卖出 {sp}<span class="{cls}">{r["next"]:+.2f}%</span> {tag} {mark}</li>')
    win = f'{db["win_rate"]}%' if db.get("win_rate") is not None else "暂无"
    avg = f'{db["avg"]:+.2f}%' if db.get("avg") is not None else "暂无"
    lb = f'{db["lianban_rate"]}%' if db.get("lianban_rate") is not None else "暂无"
    dm = f'{db["damian_rate"]}%' if db.get("damian_rate") is not None else "暂无"
    daban_html = f"""<section class="picks stats">
<div class="ph"><h2>打板统计（当月）</h2><span class="pdate">统计只算当月 · 列表滚动显示最后10次</span></div>
<div class="statgrid">
<div class="stat buy"><div class="sk">买入（当月）</div><div class="sv">{db["samples"]} 次</div>
<div class="sr">成功率 <b>{win}</b>（次日收红）</div></div>
<div class="stat sell"><div class="sk">卖出（次日）</div><div class="sv">{avg}</div>
<div class="sr">平均溢价 · 连板 {lb} · 大面 {dm}</div></div></div>
<div class="evcols"><div><b class="u">买入（涨停板 · 买入价）</b><ul>{left}</ul></div>
<div><b class="d">卖出（次日 · 卖出价）</b><ul>{right}</ul></div></div>
<p class="pnote" style="margin:10px 0 0">左边是买入那天和买入价，右边是第二天卖出价和结果，一行对一行。样本为监控记录里的连板梯队代表股，涨停收盘买入、次日收盘卖出。</p></section>"""
except Exception:
    daban_html = ""

# 推荐/观察面板（picks.json 由监控任务每轮维护）
picks_html = ""
try:
    pk = json.load(open(os.path.join(OUT, "picks.json"), encoding="utf-8"))
    pc = "#2ebd85" if pk.get("buy") else "#f0b90b"
    state = "买入信号已触发" if pk.get("buy") else "暂无买入信号 · 观察池"
    dirs = "".join(f'<span class="dir">{html.escape(d)}</span>' for d in pk.get("direction", []))
    stocks = ""
    for s in pk.get("stocks", []):
        warn = f'<i>{html.escape(s["warn"])}</i>' if s.get("warn") else ""
        stocks += (f'<div class="stock"><div class="sn">{html.escape(s["name"])}'
                   f'<span class="code">{html.escape(s["code"])}</span></div>'
                   f'<div class="sb">{html.escape(s.get("boards",""))}</div>'
                   f'<div class="st">{html.escape(s.get("theme",""))}{warn}</div></div>')
    trig = "".join(f"<li>{html.escape(t)}</li>" for t in pk.get("triggers", []))
    sell = pk.get("sell", False)
    sc = "#f6465d" if sell else "#8494b3"
    sstate = "卖出信号已触发 · 卖出 卖出 卖出" if sell else "卖出信号未触发"
    strig = "".join(f"<li>{html.escape(t)}</li>" for t in pk.get("sell_triggers", []))
    sstocks = "".join(
        f'<div class="stock"><div class="sn">{html.escape(s["name"])}<span class="code">{html.escape(s["code"])}</span></div>'
        f'<div class="st">{html.escape(s.get("reason",""))}</div></div>'
        for s in pk.get("sell_stocks", []))
    sstocks_html = f'<div class="stocks" style="margin:10px 0 4px">{sstocks}</div>' if sstocks else ""
    sell_html = f"""<div class="sellbox" style="--sc:{sc}">
<div class="sh"><b>卖出信号 · 卖出机会</b><span class="sstate">{sstate}</span></div>
<p class="pnote">{html.escape(pk.get("sell_note",""))}</p>{sstocks_html}
<div class="trig"><b>卖出触发条件（触发任意一条我当场喊）</b><ul>{strig}</ul></div></div>"""
    picks_html = f"""<section class="picks" style="--pc:{pc}">
<div class="ph"><h2>推荐方向 · 观察池</h2><span class="pstate">{state}</span><span class="pdate">{pk.get("date","")}</span></div>
<div class="dirs">{dirs}</div>
<p class="pnote">{html.escape(pk.get("note",""))}</p>
<div class="stocks">{stocks}</div>
<div class="trig"><b>买入触发条件（齐了我当场喊）</b><ul>{trig}</ul></div>{sell_html}</section>"""
except Exception:
    picks_html = ""

sections = ""
for date in sorted(days, reverse=True):
    rows = ""
    for e in days[date]:
        c = color(e["signal"])
        rows += (f'<article class="row" data-sig="{html.escape(e["signal"])}" style="--c:{c}">'
                 f'<span class="dot"></span>'
                 f'<div class="meta"><span class="tm">{e["time"]}</span>'
                 f'<span class="badge">{html.escape(e["signal"])}</span>'
                 f'<span class="kind">{e["kind"]}</span></div>'
                 f'<p>{html.escape(e["text"])}</p></article>')
    sections += f'<section class="day"><h2><span>{date}</span><i>{len(days[date])} 条</i></h2><div class="rail">{rows}</div></section>'

sig = latest["signal"] if latest else "—"
lc = color(sig)
from collections import Counter
cnt = Counter(e["signal"] for e in entries)
warn = cnt.get("预警", 0)
buy = cnt.get("买入", 0) + cnt.get("机会", 0)
recent = "".join(
    f'<span class="rdot" title="{e["date"]} {e["time"]} {e["signal"]}" style="--c:{color(e["signal"])}"></span>'
    for e in entries[:30])
page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>A股盘面监控 · 纪律信号台</title>
<style>
*{{box-sizing:border-box;margin:0}}
:root{{--bg:#080b11;--panel:#0e1420;--panel2:#111a2b;--line:#1c2740;--txt:#e8ecf5;--mut:#8494b3;--dim:#55637f}}
body{{overflow-x:hidden;background:radial-gradient(1100px 520px at 50% -160px,{lc}30,transparent 65%),var(--bg);color:var(--txt);
font:15px/1.7 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;padding:0 16px 70px}}
.wrap{{max-width:920px;margin:auto}}
nav{{position:sticky;top:0;z-index:9;display:flex;justify-content:space-between;align-items:center;
padding:14px 2px;background:linear-gradient(#080b11ee,#080b11cc);backdrop-filter:blur(10px);border-bottom:1px solid #ffffff10}}
nav b{{font-size:17px;letter-spacing:3px}}nav span{{color:var(--mut);font-size:12px}}
.hero{{text-align:center;padding:44px 10px 8px}}
.hero .lab{{color:var(--mut);font-size:13px;letter-spacing:6px}}
.hero .sig{{font-size:clamp(44px,9vw,72px);font-weight:900;letter-spacing:10px;color:{lc};
text-shadow:0 0 42px {lc}70;margin:6px 0 2px}}
.hero .when{{color:var(--mut);font-size:13px}}
.hero .motto{{margin-top:14px;color:#aebad2;font-size:13px;letter-spacing:2px}}
.hero .motto b{{color:var(--txt)}}
.strip{{display:flex;justify-content:center;align-items:center;gap:14px;flex-wrap:wrap;margin:22px 0 4px;color:var(--mut);font-size:13px}}
.strip b{{color:var(--txt);font-size:16px}}
.rdots{{display:flex;gap:4px;align-items:center}}
.rdot{{width:8px;height:8px;border-radius:50%;background:var(--c);box-shadow:0 0 6px var(--c)}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(102px,1fr));gap:12px;margin:26px 0 8px}}
.card{{background:linear-gradient(160deg,var(--panel2),var(--panel));border:1px solid var(--line);
border-radius:16px;padding:16px 10px 13px;text-align:center;box-shadow:0 10px 26px #00000055}}
.card .k{{color:var(--mut);font-size:12px;letter-spacing:2px}}
.card .v{{font-size:21px;font-weight:800;margin:3px 0 0;font-variant-numeric:tabular-nums}}
.card .p{{font-size:13px;font-weight:700;min-height:20px}}
.up{{color:#ff5c72}}.down{{color:#2ebd85}}
.tools{{position:sticky;top:53px;z-index:8;display:flex;gap:8px;flex-wrap:wrap;align-items:center;
padding:14px 0 10px;background:linear-gradient(#080b11f2,#080b11d9);backdrop-filter:blur(10px)}}
.chip{{background:var(--panel);border:1px solid var(--line);color:#c6cede;border-radius:999px;
padding:6px 16px;cursor:pointer;font-size:13px;transition:.15s}}
.chip:hover{{border-color:#3d5484;color:#fff}}
.chip.on{{background:#2b3a5c;color:#fff;border-color:#4a6db3;box-shadow:0 0 14px #2b3a5c}}
input{{flex:1;min-width:170px;background:var(--panel);border:1px solid var(--line);border-radius:999px;
color:var(--txt);padding:8px 18px;font-size:14px;outline:none}}
input:focus{{border-color:#4a6db3}}
.day h2{{display:flex;align-items:baseline;gap:10px;margin:34px 0 14px;font-size:17px;letter-spacing:1px}}
.day h2 i{{font-style:normal;color:var(--dim);font-size:12px}}
.day h2:after{{content:"";flex:1;height:1px;background:linear-gradient(90deg,var(--line),transparent)}}
.rail{{position:relative;padding-left:26px}}
.rail:before{{content:"";position:absolute;left:7px;top:8px;bottom:8px;width:2px;
background:linear-gradient(#2b3a5c,#1c274055);border-radius:2px}}
.row{{position:relative;background:linear-gradient(160deg,var(--panel2),var(--panel));
border:1px solid var(--line);border-left:3px solid var(--c);border-radius:14px;
padding:14px 18px 13px;margin-bottom:12px;box-shadow:0 8px 22px #00000044;transition:.15s}}
.row:hover{{transform:translateY(-1px);border-color:#2c3c61;border-left-color:var(--c)}}
.dot{{position:absolute;left:-25px;top:20px;width:12px;height:12px;border-radius:50%;
background:var(--c);box-shadow:0 0 10px var(--c);border:2px solid var(--bg)}}
.meta{{display:flex;align-items:center;gap:10px;margin-bottom:5px}}
.tm{{color:var(--mut);font-weight:700;font-variant-numeric:tabular-nums;letter-spacing:1px}}
.badge{{color:var(--c);background:color-mix(in srgb,var(--c) 14%,transparent);
border:1px solid color-mix(in srgb,var(--c) 55%,transparent);border-radius:999px;
font-size:12px;font-weight:700;padding:1px 11px;letter-spacing:1px}}
.kind{{color:var(--dim);font-size:12px;letter-spacing:2px}}
.row p{{color:#c9d3e6;font-size:14px;word-break:break-all}}
.row p .u{{color:#ff7285;font-weight:700}}.row p .d{{color:#3dd598;font-weight:700}}


.sellbox{{margin-top:16px;border:1px solid color-mix(in srgb,var(--sc) 50%,transparent);border-radius:14px;padding:14px 16px 10px;background:color-mix(in srgb,var(--sc) 7%,transparent)}}
.sh{{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:6px}}
.sh b{{font-size:16px;letter-spacing:2px}}
.sstate{{color:var(--sc);border:1px solid var(--sc);border-radius:999px;font-size:12px;font-weight:800;padding:2px 12px;letter-spacing:1px}}


.hist{{margin-top:26px}}
.hist summary{{cursor:pointer;list-style:none;text-align:center;color:#c6cede;background:var(--panel);
border:1px solid var(--line);border-radius:999px;padding:10px 18px;font-size:14px;letter-spacing:2px}}
.hist summary::-webkit-details-marker{{display:none}}
.hist summary:hover{{border-color:#3d5484;color:#fff}}
.hist[open] summary{{margin-bottom:6px}}


.stats{{--pc:#4a6db3}}
.statgrid{{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:14px 0}}
.stat{{background:#0b111e;border:1px solid var(--line);border-radius:14px;padding:14px;text-align:center}}
.stat.buy{{border-color:#2ebd8566}}.stat.sell{{border-color:#f6465d66}}
.sk{{color:var(--mut);font-size:13px;letter-spacing:2px}}
.sv{{font-size:26px;font-weight:900;margin:2px 0}}
.stat.buy .sv{{color:#2ebd85}}.stat.sell .sv{{color:#ff5c72}}
.sr{{color:#aebad2;font-size:13px}}.sr b{{color:#fff;font-size:16px}}
.evcols{{display:grid;grid-template-columns:1fr 1fr;gap:16px;font-size:13px;color:#c9d3e6}}
.evcols ul{{list-style:none;margin-top:6px}}.evcols li{{padding:4px 0;border-bottom:1px dashed #1c2740}}
.evcols .u{{color:#ff7285}}.evcols .d{{color:#3dd598}}
@media(max-width:600px){{.evcols{{gap:10px;font-size:12px}}}}

.picks{{background:linear-gradient(160deg,#141c2e,#0e1420);border:1px solid color-mix(in srgb,var(--pc) 45%,transparent);
border-radius:18px;padding:20px 20px 16px;margin:22px 0 6px;box-shadow:0 12px 30px #00000055}}
.ph{{display:flex;align-items:center;gap:12px;flex-wrap:wrap}}
.ph h2{{font-size:19px;letter-spacing:2px}}
.pstate{{color:var(--pc);border:1px solid var(--pc);border-radius:999px;font-size:12px;font-weight:700;padding:2px 12px;letter-spacing:1px}}
.pdate{{color:var(--dim);font-size:12px;margin-left:auto}}
.dirs{{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0 8px}}
.dir{{background:#2b3a5c;color:#dbe6ff;border-radius:999px;padding:4px 14px;font-size:13px;font-weight:700}}
.pnote{{color:#aebad2;font-size:13px;margin-bottom:14px;word-break:break-all}}
.stocks{{display:grid;grid-template-columns:repeat(auto-fill,minmax(146px,1fr));gap:10px}}
.stock{{background:#0b111e;border:1px solid var(--line);border-radius:12px;padding:12px 14px}}
.sn{{font-size:16px;font-weight:800}}.code{{color:var(--mut);font-size:12px;font-weight:400;margin-left:8px;font-variant-numeric:tabular-nums}}
.sb{{color:var(--pc);font-weight:800;font-size:13px;margin:2px 0}}
.st{{color:var(--mut);font-size:12px}}.st i{{display:block;font-style:normal;color:#f0b90b;margin-top:2px}}
.trig{{margin-top:16px;border-top:1px dashed var(--line);padding-top:12px;color:#aebad2;font-size:13px}}
.trig b{{color:var(--txt)}}.trig ul{{margin:6px 0 0 18px}}.trig li{{margin:2px 0}}
footer{{text-align:center;color:var(--dim);font-size:12px;margin-top:44px;letter-spacing:1px}}
@media(max-width:600px){{.hero{{padding-top:30px}}.rail{{padding-left:20px}}.dot{{left:-19px}}
.row{{padding:12px 14px}}nav span{{display:none}}}}
</style></head><body><div class="wrap">
<nav><b>A股盘面监控</b><span>纪律信号台 · 更新于 {now} 北京时间 · 自动刷新</span></nav>
<div class="hero"><div class="lab">当 前 纪 律 结 论</div><div class="sig">{html.escape(sig)}</div>
<div class="when">{latest["date"]} {latest["time"]} · {latest["kind"]}监控</div>
<div class="motto">信号<b>我叫</b>，决定<b>你做</b></div></div>
<div class="strip"><span>本月 <b>{len(month_entries)}</b> 条 · 历史共 {len(entries)} 条</span><span>历史预警 <b>{warn}</b> 次</span>
<span>买入/机会 <b>{buy}</b> 次</span><span class="rdots" title="最近30条结论">{recent}</span></div>
{picks_html}
<div class="cards">{cards}</div>
{daban_html}
<details class="hist"><summary>历史记录（本月 {len(month_entries)} 条）· 点开看</summary>
<div class="tools">
<button class="chip on" data-f="">全部</button><button class="chip" data-f="预警">预警</button>
<button class="chip" data-f="空仓">空仓</button><button class="chip" data-f="中性">中性</button>
<button class="chip" data-f="买入">买入/机会</button>
<input id="q" placeholder="搜索题材、个股、数字…"></div>
{sections}
</details>
<footer>公开数据或有延迟，仅供复盘参考，不构成投资建议</footer>
</div><script>
document.querySelectorAll('.row p').forEach(p=>{{p.innerHTML=p.innerHTML
.replace(/\+(\d+\.\d+)%/g,'<span class="u">+$1%</span>')
.replace(/-(\d+\.\d+)%/g,'<span class="d">-$1%</span>')}});
const chips=document.querySelectorAll('.chip'),q=document.getElementById('q');let f='';
function apply(){{const s=q.value.trim();document.querySelectorAll('.row').forEach(r=>{{
const okF=!f||r.dataset.sig.includes(f)||(f==='买入'&&r.dataset.sig.includes('机会'));
const okQ=!s||r.textContent.includes(s);r.style.display=okF&&okQ?'':'none'}});
document.querySelectorAll('.day').forEach(d=>{{d.style.display=[...d.querySelectorAll('.row')].some(r=>r.style.display!=='none')?'':'none'}})}}
chips.forEach(c=>c.onclick=()=>{{chips.forEach(x=>x.classList.remove('on'));c.classList.add('on');f=c.dataset.f;document.querySelectorAll('details.hist').forEach(d=>d.open=true);apply()}});
q.oninput=()=>{{document.querySelectorAll('details.hist').forEach(d=>d.open=true);apply()}};
const CUR="{now}";
setInterval(async()=>{{try{{const r=await fetch('data.json?t='+Date.now(),{{cache:'no-store'}});
const d=await r.json();if(d.updated&&d.updated!==CUR&&!q.value.trim())location.reload()}}catch(e){{}}}},60000);

</script></body></html>"""

with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
    f.write(page)
print(f"entries={len(entries)} latest={latest['date']} {latest['time']} {sig} updated={now}")
