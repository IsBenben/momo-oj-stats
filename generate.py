"""Fetch, cache, summarize, and publish interactive MoMo OJ statistics."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import quote

import requests

BASE_URL = "https://oj.codinghou.cn/api"
PAGE_SIZE = 750
CACHE_DIR = Path(__file__).with_name(".cache")
OUTPUT_FILE = Path(__file__).with_name("output.html")
LANGUAGE_GROUPS = {"C/C++ 系列": ["C++", "C++ With O2", "C++ 17 With O2", "C++ 20 With O2", "C++ 20", "C++ 17", "C", "C With O2"], "JavaScript 系列": ["JavaScript V8", "JavaScript Node"], "Python 系列": ["Python3", "Python2", "PyPy3", "PyPy2"]}

def fetch_all(endpoint, params):
    page, result = 0, []
    with requests.Session() as session:
        while True:
            page += 1
            response = session.get(f"{BASE_URL}/{endpoint}", params={**params, "currentPage": page, "limit": PAGE_SIZE}, timeout=60)
            response.raise_for_status()
            try: records = response.json()["data"]["records"]
            except (KeyError, TypeError, ValueError) as exc: raise RuntimeError(f"{endpoint} 返回数据格式异常") from exc
            if not isinstance(records, list): raise RuntimeError(f"{endpoint} 的 records 不是数组")
            print(f"获取 {endpoint} 第 {page} 页，本页 {len(records)} 条，累计 {len(result)+len(records)} 条")
            result.extend(records)
            if not records: return result

def cache_json(name, records, date_text):
    CACHE_DIR.mkdir(exist_ok=True)
    path = CACHE_DIR / f"{name} {date_text}.json"
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    return path

def load_json(path): return json.loads(path.read_text(encoding="utf-8"))

def js_serialize(value):
    """Serialize the embedded data compactly as valid JavaScript."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return "null" if value != value else format(value, ".4f").rstrip("0").rstrip(".").lstrip("0") or "0"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, list):
        return "[" + ",".join(js_serialize(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(f"{key}:{js_serialize(item)}" for key, item in value.items()) + "}"
    raise TypeError(f"不支持的数据类型：{type(value).__name__}")

def language_rows(records):
    counts = Counter(str(x.get("language") or "未知") for x in records); total = sum(counts.values())
    rows = [{"language": k, "count": v, "rate": v/total if total else 0, "group": False, "groupMember": any(k in members for members in LANGUAGE_GROUPS.values())} for k,v in counts.items()]
    for group, members in LANGUAGE_GROUPS.items():
        n = sum(counts.get(x, 0) for x in members); rows.append({"language": group, "count": n, "rate": n/total if total else 0, "group": True})
    rows.append({"language":"总计", "count":total, "rate":1 if total else 0, "group":False})
    return sorted(rows, key=lambda x:(-x["count"], x["language"]))

def difficulty_rows(problems):
    counts = Counter(["简单", "中等", "困难"][int(x.get("difficulty") or 0)] for x in problems if int(x.get("difficulty") or 0) in range(3))
    return [{"dif": name, "count": counts.get(name, 0)} for name in ("简单", "中等", "困难")] + [{"dif": "全部题目", "count": len(problems)}]

def problem_rows(problems):
    rows=[]
    for x in problems:
        total=int(x.get("total") or 0); d=int(x.get("difficulty") or 0)
        row={
            "pid": str(x.get("problemId", "")),
            "title": str(x.get("title", "")),
            "dif": ["简单","中等","困难"][d] if d in range(3) else "未知",
            "tot": total
        }
        for s in ("ac","wa","tle","mle","ce","re"):
            n=int(x.get(s) or 0); row[s]=n; row[s+"rt"] = n/total if total else None
        rows.append(row)
    return rows


HTML = r'''<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width,initial-scale=1" />
    <title>墨墨 OJ 统计</title>
    <style>
      :root {
        font-family:
          system-ui,
          -apple-system,
          'Segoe UI',
          sans-serif;
        color: #17202a;
        background: #f5f7fa;
      }
      body {
        margin: 0;
      }
      header {
        background: #18324b;
        color: white;
        padding: 22px max(20px, calc((100% - 1440px) / 2));
      }
      h1 {
        margin: 0 0 6px;
        font-size: 24px;
      }
      main {
        max-width: 1440px;
        margin: 24px auto;
        padding: 0 20px;
      }
      .tabs {
        display: flex;
        gap: 8px;
        margin-bottom: 16px;
      }
      .tabs button {
        border: 1px solid #b9c5d0;
        background: white;
        padding: 9px 16px;
        border-radius: 6px;
        cursor: pointer;
      }
      .tabs button.active {
        background: #1677a8;
        color: #fff;
      }
      .controls {
        display: flex;
        gap: 16px;
        align-items: center;
        flex-wrap: wrap;
        margin-bottom: 12px;
      }
      .controls label {
        display: flex;
        gap: 8px;
        align-items: center;
      }
      .controls input:not([type='checkbox']) {
        padding: 7px;
        border: 1px solid #b9c5d0;
        border-radius: 4px;
      }
      .controls input[type='checkbox'] {
        margin-left: 8px;
      }
      .controls input[type='search'] {
        width: 320px;
      }
      section {
        width: fit-content;
        max-width: 100%;
        background: white;
        border: 1px solid #d9e0e6;
        border-radius: 6px;
        overflow: auto;
      }
      table {
        border-collapse: collapse;
      }
      th,
      td {
        padding: 9px 11px;
        border-bottom: 1px solid #e8edf1;
        text-align: right;
        white-space: nowrap;
      }
      th {
        background: #edf2f6;
        cursor: pointer;
      }
      th:first-child,
      td:first-child {
        text-align: left;      /* 序号列左对齐，但我们将序号列设为右对齐通过单独样式覆盖 */
      }
      th:not(:first-child),
      td:not(:first-child) {
        text-align: right;     /* 非首列默认右对齐，但语言列和题目ID列需左对齐，单独处理 */
      }
      .left-align {
        text-align: left !important;
      }
      .right-align {
        text-align: right !important;
      }
      th[data-sort='title'],
      td.title-cell {
        text-align: left;
      }
      /* 系列语言行不再特殊强调 */
      tr.group td {
        background: inherit;
        font-weight: normal;
      }
      /* 总计/全部题目行强调 */
      .total-row td {
        background: #e6f0fa;
        font-weight: bold;
      }
      a {
        color: #126b98;
        text-decoration: none;
      }
      .meta {
        color: #687786;
        font-size: 13px;
        margin: 8px 0 14px;
      }
    </style>
  </head>
  <body>
    <header>
      <h1>墨墨 OJ 统计</h1>
      <div>生成时间：__GENERATED__</div>
    </header>
    <main>
      <nav class="tabs">
        <button data-page="languages">语言使用情况</button
        ><button data-page="problems">题目情况</button
        ><button data-page="difficulty">题目难度情况</button>
      </nav>
      <div class="controls" id="controls"></div>
      <div class="meta" id="meta"></div>
      <section>
        <table>
          <thead id="thead"></thead>
          <tbody id="tbody"></tbody>
        </table>
      </section>
    </main>
    <script>
      const DATA = __DATA__;
      let page = 'languages',
        sortKey = 'count',
        desc = true,
        mergeGroups = false,
        hideSingles = false,
        minTotal = 10,
        searchText = '',
        searchTimer;
      const esc = (s) =>
        String(s).replace(
          /[&<>"']/g,
          (c) =>
            ({
              '&': '&amp;',
              '<': '&lt;',
              '>': '&gt;',
              '"': '&quot;',
              "'": '&#39;',
            })[c],
        );
      const pct = (v) => (v == null ? 'N/A' : (v * 100).toFixed(2) + '%');
      const lc = [
          ['index', '序号'],
          ['language', '语言'],
          ['count', '使用次数'],
          ['rate', '使用率'],
        ],
        pc = [
          ['index', '序号'],
          ['pid', '题目 ID'],
          ['title', '题目标题'],
          ['dif', '难度'],
          ['tot', '提交总数'],
          ['ac', 'AC'],
          ['acrt', 'AC 率'],
          ['wa', 'WA'],
          ['wart', 'WA 率'],
          ['tle', 'TLE'],
          ['tlert', 'TLE 率'],
          ['mle', 'MLE'],
          ['mlert', 'MLE 率'],
          ['ce', 'CE'],
          ['cert', 'CE 率'],
          ['re', 'RE'],
          ['rert', 'RE 率'],
        ];
      const dc = [
        ['index', '序号'],
        ['dif', '难度'],
        ['count', '题目数量'],
      ];
      const difOrder = ['简单', '中等', '困难', '未知'];
      function render() {
        document
          .querySelectorAll('.tabs button')
          .forEach((b) =>
            b.classList.toggle('active', b.dataset.page === page),
          );
        let c = document.getElementById('controls');
        c.innerHTML =
          page === 'problems'
            ? '<label>最低提交数 <input id="minTotal" type="number" min="0" value="' +
              minTotal +
              '"></label><label>搜索题目 <input id="search" type="search" placeholder="题目 ID或标题" value="' +
              esc(searchText) +
              '"></label>'
            : page === 'languages'
              ? '<label><input id="merge" type="checkbox" ' +
                (mergeGroups ? 'checked' : '') +
                '> 显示语言系列合并</label><label><input id="hideSingles" type="checkbox" ' +
                (hideSingles ? 'checked' : '') +
                '> 隐藏单独语言</label>'
              : '';
        let cols = page === 'languages' ? lc : page === 'problems' ? pc : dc,
          rawRows;
        // 获取过滤后的行（未排序）
        if (page === 'languages') {
          rawRows = DATA.languages.filter(
            (x) =>
              (mergeGroups || !x.group) &&
              (!hideSingles ||
                !mergeGroups ||
                !x.groupMember ||
                x.group ||
                x.language === '总计'),
          );
        } else if (page === 'problems') {
          rawRows = DATA.problems.filter(
            (x) =>
              x.tot >= minTotal &&
              (!searchText ||
                x.pid.toLowerCase().includes(searchText.toLowerCase()) ||
                x.title.toLowerCase().includes(searchText.toLowerCase())),
          );
        } else { // difficulty
          rawRows = DATA.difficulties;
        }

        // 分离特殊行（总计/全部题目）
        let specialRows = [], normalRows = [];
        if (page === 'languages' || page === 'difficulty') {
          const isSpecial = (r) => (r.language === '总计') || (r.dif === '全部题目');
          specialRows = rawRows.filter(isSpecial);
          normalRows = rawRows.filter(r => !isSpecial(r));
        } else {
          normalRows = rawRows;
        }

        // 对普通行排序
        normalRows.sort((a, b) => {
          let x = a[sortKey],
            y = b[sortKey];
          if (sortKey === 'dif') {
            const xi = difOrder.indexOf(x);
            const yi = difOrder.indexOf(y);
            return (xi - yi) * (desc ? -1 : 1);
          }
          return (
            (typeof x === 'number' && typeof y === 'number'
              ? x - y
              : String(x ?? '').localeCompare(String(y ?? ''), 'zh')) *
            (desc ? -1 : 1)
          );
        });

        // 组合：普通行在前，特殊行在后
        let rows = normalRows.concat(specialRows);
        // 添加序号：普通行按顺序编号，特殊行留空
        const specialSet = new Set(specialRows);
        let idx = 0;
        rows.forEach(r => {
          if (specialSet.has(r)) {
            r._index = '';
          } else {
            idx++;
            r._index = idx;
          }
        });

        document.getElementById('meta').textContent =
          `共 ${rows.length} 行，点击表头可排序；当前按 ${cols.find((x) => x[0] === sortKey)?.[1] || '默认'} ${desc ? '降序' : '升序'}`;

        // 生成表头，为 language、pid、title 列添加左对齐类
        document.getElementById('thead').innerHTML =
          '<tr>' +
          cols
            .map(([k, n]) => {
              let cls = '';
              if (k === 'language' || k === 'pid' || k === 'title') cls = ' class="left-align"';
              const sortAttr = k === 'index' ? '' : ` data-sort="${k}"`;
              return `<th${sortAttr}${cls}>${n}${sortKey === k ? (desc ? ' ▼' : ' ▲') : ''}</th>`;
            })
            .join('') +
          '</tr>';

        // 生成表体
        document.getElementById('tbody').innerHTML = rows
          .map((r) => {
            if (page === 'languages') {
              if (r.language === '总计') {
                return `<tr class="total-row"><td colspan="2" style="text-align:center">总计</td><td>${r.count.toLocaleString()}</td><td>${pct(r.rate)}</td></tr>`;
              }
              return `<tr class="${r.group ? 'group' : ''}"><td class="right-align">${r._index}</td><td class="left-align">${esc(r.language)}</td><td>${r.count.toLocaleString()}</td><td>${pct(r.rate)}</td></tr>`;
            } else if (page === 'difficulty') {
              if (r.dif === '全部题目') {
                return `<tr class="total-row"><td colspan="2" style="text-align:center">全部题目</td><td>${r.count.toLocaleString()}</td></tr>`;
              }
              return `<tr><td class="right-align">${r._index}</td><td>${esc(r.dif)}</td><td>${r.count.toLocaleString()}</td></tr>`;
            } else { // problems
              return `<tr><td class="right-align">${r._index}</td><td class="left-align"><a target="_blank" href="https://oj.codinghou.cn/problem/${encodeURIComponent(r.pid)}">${esc(r.pid)}</a></td><td class="title-cell">${esc(r.title)}</td><td>${esc(r.dif)}</td><td>${r.tot}</td><td>${r.ac}</td><td>${pct(r.acrt)}</td><td>${r.wa}</td><td>${pct(r.wart)}</td><td>${r.tle}</td><td>${pct(r.tlert)}</td><td>${r.mle}</td><td>${pct(r.mlert)}</td><td>${r.ce}</td><td>${pct(r.cert)}</td><td>${r.re}</td><td>${pct(r.rert)}</td></tr>`;
            }
          })
          .join('');

        document.querySelectorAll('[data-sort]').forEach(
          (x) =>
            (x.onclick = () => {
              if (sortKey === x.dataset.sort) desc = !desc;
              else {
                sortKey = x.dataset.sort;
                desc = true;
              }
              render();
            }),
        );
        document.getElementById('merge')?.addEventListener('change', (e) => {
          mergeGroups = e.target.checked;
          render();
        });
        document
          .getElementById('hideSingles')
          ?.addEventListener('change', (e) => {
            hideSingles = e.target.checked;
            render();
          });
        document.getElementById('minTotal')?.addEventListener('input', (e) => {
          minTotal = Math.max(0, Number(e.target.value) || 0);
          render();
        });
        document.getElementById('search')?.addEventListener('input', (e) => {
          clearTimeout(searchTimer);
          searchTimer = setTimeout(() => {
            searchText = e.target.value;
            render();
          }, 1000);
        });
      }
      document.querySelectorAll('.tabs button').forEach(
        (b) =>
          (b.onclick = () => {
            page = b.dataset.page;
            sortKey = page === 'languages' || page === 'difficulty' ? 'count' : 'tot';
            desc = true;
            render();
          }),
      );
      render();
    </script>
  </body>
</html>'''

def main():
    parser=argparse.ArgumentParser(); parser.add_argument("--offline",action="store_true"); args=parser.parse_args(); date=datetime.now().strftime("%y-%m-%d")
    pp,rr=CACHE_DIR/f"problems {date}.json",CACHE_DIR/f"records {date}.json"
    if args.offline:
        if not pp.exists() or not rr.exists(): raise SystemExit("当天缓存不存在，请先联网运行")
        problems,records=load_json(pp),load_json(rr)
    else:
        problems=fetch_all("get-problem-list",{"type":0}); records=fetch_all("get-submission-list",{"onlyMine":"false","completeProblemID":"false"}); pp=cache_json("problems",problems,date); rr=cache_json("records",records,date)
    data=js_serialize({"languages":language_rows(records),"problems":problem_rows(problems),"difficulties":difficulty_rows(problems)}).replace("</","<\\/")
    OUTPUT_FILE.write_text(HTML.replace("__GENERATED__",escape(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))).replace("__DATA__",data),encoding="utf-8")
    print(f"问题缓存：{pp}\n提交缓存：{rr}\n网页输出：{OUTPUT_FILE}\n题目 {len(problems)} 条，提交 {len(records)} 条")

if __name__=="__main__":
    try: main()
    except requests.RequestException as exc: print(f"网络请求失败：{exc}",file=sys.stderr); raise SystemExit(1)