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
LANGUAGE_GROUPS = {
    "C/C++ 系列": ["C++", "C++ With O2", "C++ 17 With O2", "C++ 20 With O2", "C++ 20", "C++ 17", "C", "C With O2"],
    "JavaScript 系列": ["JavaScript V8", "JavaScript Node"],
    "Python 系列": ["Python3", "Python2", "PyPy3", "PyPy2"],
}


def fetch_all(endpoint, params):
    page, result = 0, []
    with requests.Session() as session:
        while True:
            page += 1
            response = session.get(
                f"{BASE_URL}/{endpoint}",
                params={**params, "currentPage": page, "limit": PAGE_SIZE},
                timeout=60,
            )
            response.raise_for_status()
            try:
                records = response.json()["data"]["records"]
            except (KeyError, TypeError, ValueError) as exc:
                raise RuntimeError(f"{endpoint} 返回数据格式异常") from exc
            if not isinstance(records, list):
                raise RuntimeError(f"{endpoint} 的 records 不是数组")
            print(f"获取 {endpoint} 第 {page} 页，本页 {len(records)} 条，累计 {len(result)+len(records)} 条")
            result.extend(records)
            if not records:
                return result


def cache_json(name, records, date_text):
    CACHE_DIR.mkdir(exist_ok=True)
    path = CACHE_DIR / f"{name} {date_text}.json"
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def js_serialize(value):
    """Serialize the embedded data compactly as valid JavaScript."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "!0" if value else "!1"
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
    counts = Counter(str(x.get("language") or "未知") for x in records)
    total = sum(counts.values())
    rows = [
        {
            "language": k,
            "count": v,
            "rate": v / total if total else 0,
            "group": False,
            "groupMember": any(k in members for members in LANGUAGE_GROUPS.values()),
        }
        for k, v in counts.items()
    ]
    for group, members in LANGUAGE_GROUPS.items():
        n = sum(counts.get(x, 0) for x in members)
        rows.append(
            {
                "language": group,
                "count": n,
                "rate": n / total if total else 0,
                "group": True,
                "groupMember": False,
            }
        )
    rows.append({"language": "总计", "count": total, "rate": 1 if total else 0, "group": False, "groupMember": False})
    return sorted(rows, key=lambda x: (-x["count"], x["language"]))


def difficulty_rows(problems):
    counts = Counter(
        ["简单", "中等", "困难"][int(x.get("difficulty") or 0)]
        for x in problems
        if int(x.get("difficulty") or 0) in range(3)
    )
    return (
        [{"dif": name, "count": counts.get(name, 0)} for name in ("简单", "中等", "困难")]
        + [{"dif": "全部题目", "count": len(problems)}]
    )


def problem_rows(problems):
    rows = []
    for x in problems:
        total = int(x.get("total") or 0)
        d = int(x.get("difficulty") or 0)
        row = {
            "p": str(x.get("problemId", "")),
            "n": str(x.get("title", "")),
            "d": ["简单", "中等", "困难"][d] if d in range(3) else "未知",
            "t": total,
        }
        for s in ("ac", "wa", "tle", "mle", "ce", "re"):
            val = int(x.get(s) or 0)
            if val:
                row[s] = val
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
        font-family: system-ui, -apple-system, 'Segoe UI', sans-serif;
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
        flex-wrap: wrap;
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
        padding: 4px 0;
      }
      table {
        border-collapse: collapse;
        width: 100%;
      }
      th, td {
        padding: 9px 11px;
        border-bottom: 1px solid #e8edf1;
        white-space: nowrap;
      }
      th {
        background: #edf2f6;
        cursor: pointer;
      }
      th:first-child, td:first-child {
        text-align: left;
      }
      th:not(:first-child), td:not(:first-child) {
        text-align: right;
      }
      .left-align {
        text-align: left !important;
      }
      .right-align {
        text-align: right !important;
      }
      .center-align {
        text-align: center !important;
      }
      tr.group td {
        background: inherit;
        font-weight: normal;
      }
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
      .progress-bar {
        display: inline-block;
        width: 100px;
        height: 8px;
        background: #e9edf2;
        border-radius: 4px;
        overflow: hidden;
        vertical-align: middle;
      }
      .progress-bar .fill {
        height: 100%;
        background: #1677a8;
        border-radius: 4px;
        transition: width 0.2s;
      }
      .progress-text {
        margin-left: 6px;
        font-size: 13px;
      }
      .modal-overlay {
        display: none;
        position: fixed;
        top: 0; left: 0; right: 0; bottom: 0;
        background: rgba(0,0,0,0.5);
        align-items: center;
        justify-content: center;
        z-index: 1000;
      }
      .modal-overlay.active {
        display: flex;
      }
      .modal-box {
        background: white;
        border-radius: 8px;
        max-width: 800px;
        width: 90%;
        max-height: 90vh;
        padding: 24px;
        overflow-y: auto;
        position: relative;
      }
      .modal-close {
        position: sticky;
        top: 0;
        float: right;
        background: none;
        border: none;
        font-size: 24px;
        cursor: pointer;
        color: #666;
      }
      .modal-title {
        margin: 0 0 16px;
        font-size: 20px;
      }
      .modal-cards {
        display: flex;
        flex-wrap: wrap;
        gap: 20px;
        margin-top: 12px;
      }
      .modal-card {
        flex: 1 1 200px;
        background: #f8f9fa;
        border-radius: 6px;
        padding: 16px;
        border: 1px solid #e0e6ed;
      }
      .modal-card h3 {
        margin: 0 0 4px;
        font-size: 14px;
        color: #2c3e50;
      }
      .modal-card .stat {
        font-size: 28px;
        font-weight: bold;
        color: #18324b;
        margin-bottom: 8px;
      }
      .stat-row {
        display: flex;
        gap: 24px;
        flex-wrap: wrap;
      }
      .stat-item {
        flex: 1;
        min-width: 80px;
      }
      .tag-list {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
        margin-top: 12px;
      }
      .tag {
        padding: 4px 12px;
        border-radius: 12px;
        font-size: 13px;
        color: #fff;
      }
      .tag .count {
        font-weight: bold;
        margin-left: 4px;
      }
      .chart-container {
        display: flex;
        justify-content: center;
        margin: 20px 0;
      }
      svg.pie-chart {
        max-width: 100%;
        height: auto;
      }
      #about-content {
        padding: 20px;
        background: white;
        border: 1px solid #d9e0e6;
        border-radius: 6px;
      }
      #about-content h2 {
        margin-top: 24px;
        font-size: 20px;
      }
      #about-content h2:first-child {
        margin-top: 0;
      }
      #about-content ul {
        padding-left: 20px;
      }
      #about-content code {
        background: #f0f2f5;
        padding: 2px 6px;
        border-radius: 4px;
        font-size: 0.9em;
      }
      #about-content .highlight {
        background: #f0f4f8;
        padding: 12px;
        border-radius: 6px;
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
        <button data-page="languages">语言使用情况</button>
        <button data-page="problems">题目情况</button>
        <button data-page="difficulty">题目难度情况</button>
        <button data-page="status">提交状态</button>
        <button data-page="about">说明</button>
      </nav>
      <div class="controls" id="controls"></div>
      <div class="meta" id="meta"></div>
      <section>
        <table>
          <thead id="thead"></thead>
          <tbody id="tbody"></tbody>
        </table>
      </section>
      <div id="chart-area" class="chart-container"></div>

      <!-- 说明内容 -->
      <div id="about-content" style="display:none;">
        <h2>操作说明</h2>
        <ul>
          <li><strong>切换标签页</strong>：点击顶部标签可在「语言使用情况」「题目情况」「题目难度情况」「提交状态」「说明」之间切换。</li>
          <li><strong>排序</strong>：点击表格列头可按该列升序/降序排列。</li>
          <li><strong>筛选与搜索</strong>：在「题目情况」页面，可使用“最低提交数”滑块过滤题目，也可在搜索框按题目 ID 或标题进行搜索。</li>
          <li><strong>语言合并</strong>：在「语言使用情况」页面，勾选“显示语言系列合并”可将 C/C++、JavaScript、Python 等系列合并显示；勾选“隐藏单独语言”可只显示系列汇总。</li>
          <li><strong>查看题目详情</strong>：在「题目情况」表格中，点击每行右侧的「查看详情」按钮，弹出模态框展示该题目的 AC/WA/TLE/MLE/CE/RE 统计及饼图。</li>
          <li><strong>提交状态汇总</strong>：「提交状态」标签页汇总所有题目的提交计数，由前端实时计算，包含各状态次数、占比及饼图。</li>
        </ul>

        <h2>统计方法</h2>
        <ul>
          <li><strong>数据来源</strong>：墨墨 OJ 公开 API（<code>get-problem-list</code> 和 <code>get-submission-list</code>）。</li>
          <li><strong>题目状态</strong>：每个题目的 AC/WA/TLE/MLE/CE/RE 计数直接取自题目列表中的对应字段。</li>
          <li><strong>提交状态汇总</strong>：由前端累加所有题目的各状态计数，<strong>未知</strong> = 提交总数 - 已知状态之和。</li>
          <li><strong>语言使用</strong>：基于所有提交记录的 <code>language</code> 字段统计，支持手动定义的系列合并（如 C/C++ 系列包含多种编译选项）。</li>
          <li><strong>题目难度</strong>：根据题目 API 中的 <code>difficulty</code> 字段（0=简单，1=中等，2=困难）分类统计。</li>
          <li><strong>数据缓存</strong>：首次运行会缓存当天数据，使用 <code>--offline</code> 参数可离线查看。</li>
        </ul>

        <h2>作者信息</h2>
        <p>本页面由 <a href="https://isbenben.github.io" target="_blank">isbenben</a> 开发维护，仅供学习参考。</p>
        <p>项目地址：<a href="https://github.com/IsBenben/momo-oj-stats" target="_blank">https://github.com/IsBenben/momo-oj-stats</a></p>
        <div class="highlight">
          <strong>反馈建议</strong>：如有问题或建议，欢迎提 Issue 或 Pull Request。
        </div>
        <p style="font-size:13px; color:#687786;">生成时间：__GENERATED__</p>
      </div>
    </main>

    <!-- Modal -->
    <div class="modal-overlay" id="modalOverlay" onclick="if(event.target===this) closeModal();">
      <div class="modal-box">
        <button class="modal-close" onclick="closeModal()">&times;</button>
        <div class="modal-title" id="modalTitle">题目详情</div>
        <div class="modal-cards" id="modalCards"></div>
      </div>
    </div>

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
        String(s).replace(/[&<>"']/g, (c) =>
          ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]
        );
      const pct = (v) => (v == null ? 'N/A' : (v * 100).toFixed(2) + '%');
      const calcRate = (count, total) => (total > 0 ? count / total : null);
      const lc = [
          ['index', '序号'],
          ['language', '语言'],
          ['count', '使用次数'],
          ['rate', '使用率'],
          ['progress', '进度条'],
        ],
        pc = [
          ['index', '序号'],
          ['p', '题目 ID'],
          ['n', '题目标题'],
          ['d', '难度'],
          ['t', '提交总数'],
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
          ['action', '操作'],
        ],
        dc = [
          ['index', '序号'],
          ['dif', '难度'],
          ['count', '题目数量'],
          ['progress', '进度条'],
        ],
        sc = [
          ['index', '序号'],
          ['status', '状态'],
          ['count', '次数'],
          ['rate', '占比'],
          ['progress', '进度条'],
        ];
      const difOrder = ['简单', '中等', '困难', '未知'];
      const colors = ['#4e79a7','#f28e2b','#e15759','#76b7b2','#59a14f','#edc948','#b07aa1','#ff9da7','#9c755f','#bab0ac'];
      const OTHER_COLOR = '#b0b0b0';
      const STATUS_COLORS = {
        ac: '#28a745',
        wa: '#dc3545',
        tle: '#ffc107',
        mle: '#6f42c1',
        ce: '#17a2b8',
        re: '#fd7e14'
      };

      function computeSubmissionStatus() {
        const totals = { ac: 0, wa: 0, tle: 0, mle: 0, ce: 0, re: 0, tot: 0 };
        DATA.problems.forEach(p => {
          totals.ac += p.ac || 0;
          totals.wa += p.wa || 0;
          totals.tle += p.tle || 0;
          totals.mle += p.mle || 0;
          totals.ce += p.ce || 0;
          totals.re += p.re || 0;
          totals.tot += p.t || 0;
        });
        const known = totals.ac + totals.wa + totals.tle + totals.mle + totals.ce + totals.re;
        const unknown = Math.max(0, totals.tot - known);
        const order = ['AC', 'WA', 'TLE', 'MLE', 'CE', 'RE', '未知'];
        const statusMap = {
          'AC': totals.ac,
          'WA': totals.wa,
          'TLE': totals.tle,
          'MLE': totals.mle,
          'CE': totals.ce,
          'RE': totals.re,
          '未知': unknown
        };
        const totalAll = totals.tot;
        const rows = order.map(s => ({
          status: s,
          count: statusMap[s],
          rate: totalAll > 0 ? statusMap[s] / totalAll : 0
        }));
        rows.push({ status: '总计', count: totalAll, rate: 1 });
        return rows;
      }

      function render() {
        document.querySelectorAll('.tabs button').forEach((b) =>
          b.classList.toggle('active', b.dataset.page === page)
        );

        const section = document.querySelector('section');
        const chartArea = document.getElementById('chart-area');
        const aboutDiv = document.getElementById('about-content');

        if (page === 'about') {
          section.style.display = 'none';
          chartArea.style.display = 'none';
          aboutDiv.style.display = 'block';
          document.getElementById('controls').innerHTML = '';
          document.getElementById('meta').textContent = '';
          document.getElementById('thead').innerHTML = '';
          document.getElementById('tbody').innerHTML = '';
          return;
        } else {
          section.style.display = '';
          chartArea.style.display = '';
          aboutDiv.style.display = 'none';
        }

        let c = document.getElementById('controls');
        if (page === 'problems') {
          c.innerHTML = '<label>最低提交数 <input id="minTotal" type="number" min="0" value="' +
            minTotal +
            '"></label><label>搜索题目 <input id="search" type="search" placeholder="题目 ID或标题" value="' +
            esc(searchText) +
            '"></label>';
        } else if (page === 'languages') {
          c.innerHTML = '<label><input id="merge" type="checkbox" ' +
            (mergeGroups ? 'checked' : '') +
            '> 显示语言系列合并</label><label><input id="hideSingles" type="checkbox" ' +
            (hideSingles ? 'checked' : '') +
            '> 隐藏单独语言</label>';
        } else {
          c.innerHTML = '';
        }

        let cols, rawRows;
        if (page === 'languages') {
          cols = lc;
          rawRows = DATA.languages.filter(
            (x) =>
              (mergeGroups || !x.group) &&
              (!hideSingles || !mergeGroups || !x.groupMember || x.group || x.language === '总计')
          );
        } else if (page === 'problems') {
          cols = pc;
          rawRows = DATA.problems.filter(
            (x) =>
              x.t >= minTotal &&
              (!searchText ||
                x.p.toLowerCase().includes(searchText.toLowerCase()) ||
                x.n.toLowerCase().includes(searchText.toLowerCase()))
          );
        } else if (page === 'difficulty') {
          cols = dc;
          rawRows = DATA.difficulties;
        } else { // status
          cols = sc;
          rawRows = computeSubmissionStatus();
        }

        let specialRows = [], normalRows = [];
        if (page === 'languages' || page === 'difficulty' || page === 'status') {
          const isSpecial = (r) => (r.language === '总计') || (r.dif === '全部题目') || (r.status === '总计');
          specialRows = rawRows.filter(isSpecial);
          normalRows = rawRows.filter(r => !isSpecial(r));
        } else {
          normalRows = rawRows;
        }

        normalRows.sort((a, b) => {
          let x = a[sortKey],
            y = b[sortKey];
          if (sortKey === 'd') {
            const xi = difOrder.indexOf(x);
            const yi = difOrder.indexOf(y);
            return (xi - yi) * (desc ? -1 : 1);
          }
          if (sortKey === 'status') {
            const order = ['AC', 'WA', 'TLE', 'MLE', 'CE', 'RE', '未知'];
            const xi = order.indexOf(x);
            const yi = order.indexOf(y);
            return (xi - yi) * (desc ? -1 : 1);
          }
          return (
            (typeof x === 'number' && typeof y === 'number'
              ? x - y
              : String(x ?? '').localeCompare(String(y ?? ''), 'zh')) *
            (desc ? -1 : 1)
          );
        });

        let rows = normalRows.concat(specialRows);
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

        let totalCount = 0, totalProblems = 0;
        if (page === 'languages') {
          const totalRow = DATA.languages.find(x => x.language === '总计');
          totalCount = totalRow ? totalRow.count : 0;
        } else if (page === 'difficulty') {
          const totalRow = DATA.difficulties.find(x => x.dif === '全部题目');
          totalProblems = totalRow ? totalRow.count : 0;
        }

        document.getElementById('meta').textContent =
          `共 ${rows.length} 行，点击表头可排序；当前按 ${cols.find((x) => x[0] === sortKey)?.[1] || '默认'} ${desc ? '降序' : '升序'}`;

        document.getElementById('thead').innerHTML =
          '<tr>' +
          cols
            .map(([k, n]) => {
              let cls = '';
              if (k === 'language' || k === 'p' || k === 'n' || k === 'status') cls = ' class="left-align"';
              else if (k === 'action' || k === 'progress') cls = ' class="center-align"';
              const sortAttr = k === 'index' || k === 'action' || k === 'progress' ? '' : ` data-sort="${k}"`;
              return `<th${sortAttr}${cls}>${n}${sortKey === k ? (desc ? ' ▼' : ' ▲') : ''}</th>`;
            })
            .join('') +
          '</tr>';

        document.getElementById('tbody').innerHTML = rows
          .map((r) => {
            if (page === 'languages') {
              if (r.language === '总计') {
                return `<tr class="total-row"><td colspan="2" style="text-align:center">总计</td><td>${r.count.toLocaleString()}</td><td>${pct(r.rate)}</td><td class="center-align">${renderProgress(1)}</td></tr>`;
              }
              const pctVal = totalCount ? r.count / totalCount : 0;
              return `<tr class="${r.group ? 'group' : ''}"><td class="right-align">${r._index}</td><td class="left-align">${esc(r.language)}</td><td>${r.count.toLocaleString()}</td><td>${pct(r.rate)}</td><td class="center-align">${renderProgress(pctVal)}</td></tr>`;
            } else if (page === 'difficulty') {
              if (r.dif === '全部题目') {
                return `<tr class="total-row"><td colspan="2" style="text-align:center">全部题目</td><td>${r.count.toLocaleString()}</td><td class="center-align">${renderProgress(1)}</td></tr>`;
              }
              const pctVal = totalProblems ? r.count / totalProblems : 0;
              return `<tr><td class="right-align">${r._index}</td><td>${esc(r.dif)}</td><td>${r.count.toLocaleString()}</td><td class="center-align">${renderProgress(pctVal)}</td></tr>`;
            } else if (page === 'status') {
              if (r.status === '总计') {
                return `<tr class="total-row"><td colspan="2" style="text-align:center">总计</td><td>${r.count.toLocaleString()}</td><td>${pct(r.rate)}</td><td class="center-align">${renderProgress(1)}</td></tr>`;
              }
              const pctVal = r.rate;
              return `<tr><td class="right-align">${r._index}</td><td class="left-align">${esc(r.status)}</td><td>${r.count.toLocaleString()}</td><td>${pct(r.rate)}</td><td class="center-align">${renderProgress(pctVal)}</td></tr>`;
            } else { // problems
              const tot = r.t || 0;
              const ac = r.ac || 0, wa = r.wa || 0, tle = r.tle || 0, mle = r.mle || 0, ce = r.ce || 0, re = r.re || 0;
              const acrt = calcRate(ac, tot), wart = calcRate(wa, tot), tlert = calcRate(tle, tot);
              const mlert = calcRate(mle, tot), cert = calcRate(ce, tot), rert = calcRate(re, tot);
              return `<tr><td class="right-align">${r._index}</td><td class="left-align"><a target="_blank" href="https://oj.codinghou.cn/problem/${encodeURIComponent(r.p)}">${esc(r.p)}</a></td><td class="title-cell left-align">${esc(r.n)}</td><td>${esc(r.d)}</td><td>${r.t}</td><td>${ac}</td><td>${pct(acrt)}</td><td>${wa}</td><td>${pct(wart)}</td><td>${tle}</td><td>${pct(tlert)}</td><td>${mle}</td><td>${pct(mlert)}</td><td>${ce}</td><td>${pct(cert)}</td><td>${re}</td><td>${pct(rert)}</td><td class="center-align"><button onclick="openModal('${esc(r.p)}')">查看详情</button></td></tr>`;
            }
          })
          .join('');

        document.querySelectorAll('[data-sort]').forEach(
          (x) =>
            (x.onclick = () => {
              if (sortKey === x.dataset.sort) desc = !desc;
              else { sortKey = x.dataset.sort; desc = true; }
              render();
            })
        );
        document.getElementById('merge')?.addEventListener('change', (e) => {
          mergeGroups = e.target.checked;
          render();
        });
        document.getElementById('hideSingles')?.addEventListener('change', (e) => {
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

        drawCharts(rows, normalRows);
      }

      function renderProgress(ratio) {
        const pct = Math.min(100, Math.round(ratio * 100));
        return `<div class="progress-bar"><div class="fill" style="width:${pct}%"></div></div><span class="progress-text">${pct}%</span>`;
      }

      function drawCharts(rows, normalRows) {
        const area = document.getElementById('chart-area');
        area.innerHTML = '';
        if (page === 'languages') {
          const data = rows.filter(r => r.language !== '总计');
          if (data.length === 0) return;
          const chartData = data.map(r => ({ label: r.language, value: r.count }));
          drawPieChart(area, chartData, '语言使用次数', true, true);
        } else if (page === 'difficulty') {
          const data = rows.filter(r => r.dif !== '全部题目');
          if (data.length === 0) return;
          const chartData = data.map(r => ({ label: r.dif, value: r.count }));
          drawPieChart(area, chartData, '题目难度分布', true, true);
        } else if (page === 'status') {
          const data = rows.filter(r => r.status !== '总计');
          if (data.length === 0) return;
          const order = ['AC', 'WA', 'TLE', 'MLE', 'CE', 'RE', '未知'];
          const sortedData = [];
          const colorList = [];
          order.forEach(s => {
            const found = data.find(r => r.status === s);
            if (found) {
              sortedData.push({ label: found.status, value: found.count });
              const lower = s.toLowerCase();
              if (lower in STATUS_COLORS) {
                colorList.push(STATUS_COLORS[lower]);
              } else {
                colorList.push(OTHER_COLOR);
              }
            }
          });
          if (sortedData.length === 0) return;
          drawPieChart(area, sortedData, '提交状态分布', true, false, colorList);
        }
      }

      function drawPieChart(container, data, title, showLegend = true, mergeSmall = true, colorList = null) {
        if (!data || data.length === 0) return;
        const total = data.reduce((s, d) => s + d.value, 0);
        if (total === 0) return;

        let drawData = data;
        if (mergeSmall) {
          const threshold = 0.005;
          let merged = [], others = [];
          data.forEach(d => {
            if (d.value / total < threshold) {
              others.push(d);
            } else {
              merged.push({ ...d });
            }
          });
          if (others.length > 0) {
            const otherSum = others.reduce((s, d) => s + d.value, 0);
            merged.push({ label: '其他', value: otherSum });
          }
          drawData = merged;
        }
        const drawTotal = drawData.reduce((s, d) => s + d.value, 0);
        if (drawTotal === 0) return;

        const hasLegend = showLegend;
        const width = hasLegend ? 660 : 500;
        const height = 400;
        const radius = hasLegend ? 150 : 180;
        const cx = hasLegend ? 200 : width / 2;
        const cy = 180;

        const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
        svg.setAttribute('class', 'pie-chart');

        let startAngle = -Math.PI / 2;
        const slices = [];
        drawData.forEach((d, i) => {
          const angle = (d.value / drawTotal) * 2 * Math.PI;
          const endAngle = startAngle + angle;
          const x1 = cx + radius * Math.cos(startAngle);
          const y1 = cy + radius * Math.sin(startAngle);
          const x2 = cx + radius * Math.cos(endAngle);
          const y2 = cy + radius * Math.sin(endAngle);
          const largeArc = angle > Math.PI ? 1 : 0;
          const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
          const dAttr = `M${cx},${cy} L${x1},${y1} A${radius},${radius} 0 ${largeArc},1 ${x2},${y2} Z`;
          path.setAttribute('d', dAttr);
          let color;
          if (colorList && colorList[i]) {
            color = colorList[i];
          } else {
            color = (d.label === '其他' || d.label === '未知') ? OTHER_COLOR : colors[i % colors.length];
          }
          path.setAttribute('fill', color);
          path.setAttribute('stroke', 'white');
          path.setAttribute('stroke-width', '1');
          svg.appendChild(path);

          if (angle > 0.2) {
            const midAngle = startAngle + angle / 2;
            const labelR = radius * 0.65;
            const lx = cx + labelR * Math.cos(midAngle);
            const ly = cy + labelR * Math.sin(midAngle);
            const text = document.createElementNS('http://www.w3.org/2000/svg', 'text');
            text.setAttribute('x', lx);
            text.setAttribute('y', ly);
            text.setAttribute('text-anchor', 'middle');
            text.setAttribute('dominant-baseline', 'central');
            text.setAttribute('font-size', '12');
            text.setAttribute('fill', '#fff');
            const pctText = ((d.value / drawTotal) * 100).toFixed(1) + '%';
            text.textContent = pctText;
            svg.appendChild(text);
          }
          slices.push({ label: d.label, value: d.value, color: color });
          startAngle = endAngle;
        });

        if (hasLegend) {
          const legendX = 420, legendY = 30;
          slices.forEach((s, i) => {
            const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
            const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
            rect.setAttribute('x', legendX);
            rect.setAttribute('y', legendY + i * 26);
            rect.setAttribute('width', 16);
            rect.setAttribute('height', 16);
            rect.setAttribute('fill', s.color);
            g.appendChild(rect);
            const txt = document.createElementNS('http://www.w3.org/2000/svg', 'text');
            txt.setAttribute('x', legendX + 22);
            txt.setAttribute('y', legendY + i * 26 + 12);
            txt.setAttribute('font-size', '13');
            txt.textContent = `${s.label} (${s.value})`;
            g.appendChild(txt);
            svg.appendChild(g);
          });
        }

        if (title) {
          const titleEl = document.createElementNS('http://www.w3.org/2000/svg', 'text');
          titleEl.setAttribute('x', width / 2);
          titleEl.setAttribute('y', 20);
          titleEl.setAttribute('text-anchor', 'middle');
          titleEl.setAttribute('font-size', '16');
          titleEl.setAttribute('font-weight', 'bold');
          titleEl.textContent = title;
          svg.prepend(titleEl);
        }
        container.appendChild(svg);
      }

      function openModal(pid) {
        const problem = DATA.problems.find(p => p.p === pid);
        if (!problem) return;
        document.getElementById('modalTitle').textContent = `题目 ${pid} - ${problem.n}`;
        const cards = document.getElementById('modalCards');
        cards.innerHTML = '';
        const valid = (problem.ac||0) + (problem.wa||0) + (problem.tle||0) + (problem.mle||0) + (problem.ce||0) + (problem.re||0);
        const other = Math.max(0, (problem.t||0) - valid);

        const statuses = ['ac', 'wa', 'tle', 'mle', 'ce', 're'];
        let tagsHtml = '';
        statuses.forEach(s => {
          const val = problem[s] || 0;
          if (val > 0) {
            const color = STATUS_COLORS[s] || '#999';
            tagsHtml += `<span class="tag" style="background:${color};">${s.toUpperCase()} <span class="count">${val}</span></span>`;
          }
        });
        if (other > 0) {
          tagsHtml += `<span class="tag" style="background:${OTHER_COLOR};">未知 <span class="count">${other}</span></span>`;
        }

        const card1 = document.createElement('div');
        card1.className = 'modal-card';
        card1.innerHTML = `
          <div class="stat-row">
            <div class="stat-item"><h3>提交总数</h3><div class="stat">${problem.t}</div></div>
            <div class="stat-item"><h3>有效提交</h3><div class="stat">${valid}</div></div>
          </div>
          ${tagsHtml ? `<div class="tag-list">${tagsHtml}</div>` : ''}
        `;
        cards.appendChild(card1);

        const card2 = document.createElement('div');
        card2.className = 'modal-card';
        card2.style.flex = '2';
        card2.innerHTML = '<h3>状态分布</h3><div id="modalPieContainer" class="chart-container"></div>';
        cards.appendChild(card2);

        let pieData = [];
        let pieColors = [];
        statuses.forEach(s => {
          const val = problem[s] || 0;
          if (val > 0) {
            pieData.push({ label: s.toUpperCase(), value: val });
            pieColors.push(STATUS_COLORS[s]);
          }
        });
        if (other > 0) {
          pieData.push({ label: '未知', value: other });
          pieColors.push(OTHER_COLOR);
        }
        if (pieData.length > 0) {
          const container = document.getElementById('modalPieContainer');
          container.innerHTML = '';
          drawPieChart(container, pieData, '', false, false, pieColors);
        }
        document.getElementById('modalOverlay').classList.add('active');
      }

      function closeModal() {
        document.getElementById('modalOverlay').classList.remove('active');
      }

      document.querySelectorAll('.tabs button').forEach(
        (b) =>
          (b.onclick = () => {
            page = b.dataset.page;
            if (page !== 'about') {
              sortKey = (page === 'languages' || page === 'difficulty' || page === 'status') ? 'count' : 't';
              desc = true;
            }
            render();
          })
      );
      render();
    </script>
  </body>
</html>
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    date = datetime.now().strftime("%y-%m-%d")
    pp, rr = CACHE_DIR / f"problems {date}.json", CACHE_DIR / f"records {date}.json"

    if args.offline:
        if not pp.exists() or not rr.exists():
            raise SystemExit("当天缓存不存在，请先联网运行")
        problems, records = load_json(pp), load_json(rr)
    else:
        problems = fetch_all("get-problem-list", {"type": 0})
        records = fetch_all("get-submission-list", {"onlyMine": "false", "completeProblemID": "false"})
        pp = cache_json("problems", problems, date)
        rr = cache_json("records", records, date)

    data = js_serialize({
        "languages": language_rows(records),
        "problems": problem_rows(problems),
        "difficulties": difficulty_rows(problems),
    }).replace("</", "<\\/")

    OUTPUT_FILE.write_text(
        HTML
        .replace("__GENERATED__", escape(datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        .replace("__DATA__", data),
        encoding="utf-8"
    )
    print(f"问题缓存：{pp}\n提交缓存：{rr}\n网页输出：{OUTPUT_FILE}\n题目 {len(problems)} 条，提交 {len(records)} 条")


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as exc:
        print(f"网络请求失败：{exc}", file=sys.stderr)
        raise SystemExit(1)