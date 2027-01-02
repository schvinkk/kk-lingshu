"""本地 Web 界面（零依赖，stdlib http.server）。

用法：
    lingshu ui                 # 打开 http://127.0.0.1:8765
    lingshu ui --port 9000

设计原则：不需要装任何前端框架、不需要联网加载 JS/CSS（全部内联），
一个 HTML 文件 + 几个 JSON 接口。跑完直接在页面里看报告。
"""

from __future__ import annotations

import json
import os
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from .config import assert_not_c_drive, home, is_c_drive


def resolve_out_root(cwd: Path | None = None, env_value: str | None = None,
                     platform_name: str | None = None, fallback_home: Path | None = None) -> Path:
    """UI 运行产物目录。

    Linux/macOS 默认当前目录下 ``lingshu_ui_runs``；可用 ``LINGSHU_UI_RUNS`` 覆盖。
    Windows 禁止写 C 盘：当前目录在 C 盘时自动改用 ``home()/ui_runs``（非 C 盘数据目录）。
    """
    pf = os.name if platform_name is None else platform_name
    if env_value is None:
        env_value = os.environ.get("LINGSHU_UI_RUNS")
    if env_value:
        p = Path(env_value).expanduser()
        assert_not_c_drive(p, "LINGSHU_UI_RUNS", platform_name=pf)
        return p
    cwd = Path(cwd) if cwd is not None else Path.cwd()
    if pf == "nt" and is_c_drive(cwd):
        return (Path(fallback_home) if fallback_home is not None else home()) / "ui_runs"
    return cwd / "lingshu_ui_runs"


OUT_ROOT = resolve_out_root()
_LOCK = threading.Lock()

_PAGE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>灵素 Lingshu · 中药网络药理学与处方分析</title>
<style>
  :root{--ink:#1b1f24;--sub:#5b6672;--line:#e3e8ee;--accent:#3C5488;--bg:#f6f8fa;--ok:#2e7d32;--warn:#c62828}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
  .wrap{max-width:1080px;margin:0 auto;padding:28px 20px 60px}
  h1{font-size:26px;margin:0 0 4px}
  .sub{color:var(--sub);margin-bottom:22px}
  .tabs{display:flex;gap:8px;margin-bottom:16px}
  .tab{padding:9px 18px;border-radius:10px 10px 0 0;border:1px solid var(--line);background:#fff;color:var(--ink);cursor:pointer;font-size:14px}
  .tab.on{background:var(--accent);color:#fff;border-color:var(--accent)}
  .card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin-bottom:16px}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px}
  label{display:block;font-size:13px;color:var(--sub);margin-bottom:4px}
  input,select,textarea{width:100%;padding:9px 11px;border:1px solid var(--line);border-radius:8px;font:inherit;background:#fff}
  textarea{min-height:120px;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13px}
  .row{display:flex;gap:10px;align-items:center;margin-top:16px;flex-wrap:wrap}
  button{padding:10px 22px;border:0;border-radius:9px;background:var(--accent);color:#fff;font:inherit;cursor:pointer}
  button.ghost{background:#eef1f6;color:var(--ink)}
  button:disabled{opacity:.55;cursor:not-allowed}
  .hint{font-size:12.5px;color:var(--sub)}
  .kpis{display:flex;gap:12px;flex-wrap:wrap;margin:14px 0}
  .kpi{background:#f2f5fa;border-radius:10px;padding:10px 16px;min-width:96px}
  .kpi b{display:block;font-size:20px;color:var(--accent)}
  .kpi span{font-size:12px;color:var(--sub)}
  iframe{width:100%;height:760px;border:1px solid var(--line);border-radius:10px;background:#fff}
  .err{color:var(--warn);white-space:pre-wrap;font-size:13px}
  .spin{display:inline-block;width:14px;height:14px;border:2px solid #cfd8e3;border-top-color:var(--accent);border-radius:50%;animation:s 0.8s linear infinite;vertical-align:-2px;margin-right:6px}
  @keyframes s{to{transform:rotate(360deg)}}
  details{margin-top:10px}
  summary{cursor:pointer;color:var(--accent);font-size:13.5px}
  code{background:#eef1f6;padding:1px 5px;border-radius:4px;font-size:12.5px}
</style></head>
<body><div class="wrap">
<h1>灵素 Lingshu</h1>
<div class="sub">开源中药科研引擎 · 网络药理学 / 处方分析 / 药用植物 / 原创性自检 / 中医诊疗审计 / 民族医药 / 参考文献核验 / 投稿前总检 / 论文反向核查 / 开放获取 · 本地运行，数据不出本机</div>

<div class="tabs">
  <button class="tab on" id="tabNP" onclick="showTab('np')">① 网络药理学</button>
  <button class="tab" id="tabRX" onclick="showTab('rx')">② 处方分析</button>
  <button class="tab" id="tabDOCK" onclick="showTab('dock')">③ 对接结果解析</button>
  <button class="tab" id="tabFLORA" onclick="showTab('flora')">④ 药用植物研究</button>
  <button class="tab" id="tabORIG" onclick="showTab('orig')">⑤ 原创性自查</button>
  <button class="tab" id="tabCLINIC" onclick="showTab('clinic')">⑥ 中医诊疗审计</button>
  <button class="tab" id="tabETHNIC" onclick="showTab('ethnic')">⑦ 民族医药</button>
  <button class="tab" id="tabREFS" onclick="showTab('refs')">⑧ 参考文献核验</button>
  <button class="tab" id="tabCHECKUP" onclick="showTab('checkup')">⑨ 投稿前总检</button>
  <button class="tab" id="tabPAPERCHECK" onclick="showTab('papercheck')">⑩ 论文反向核查</button>
  <button class="tab" id="tabOA" onclick="showTab('oa')">⑪ 开放获取</button>
  <button class="tab" id="tabHERITAGE" onclick="showTab('heritage')">⑫ 文化资源保护</button>
  <button class="tab" id="tabETHMETHOD" onclick="showTab('ethmethod')">⑬ 民族药方法学</button>
  <button class="tab" id="tabMETHODS" onclick="showTab('methods')">⑭ 方法学（中医药）</button>
</div>

<!-- ============ 网络药理学 ============ -->
<div id="panelNP">
<div class="card">
  <div class="grid">
    <div>
      <label>数据包（内置或目录路径）</label>
      <input id="npPack" value="demo_huangqi_danshen">
      <div class="hint">内置：demo_huangqi_danshen；也可填 <code>lingshu data import</code> 生成的数据包目录</div>
    </div>
    <div>
      <label>药材（逗号分隔，留空=整包）</label>
      <input id="npHerbs" placeholder="黄芪,丹参">
    </div>
    <div>
      <label>疾病（Open Targets 英文名）</label>
      <input id="npDisease" value="diabetic nephropathy">
    </div>
  </div>
  <details>
    <summary>高级参数（可选）</summary>
    <div class="grid" style="margin-top:10px">
      <div><label>OB 阈值 %</label><input id="npOb" type="number" step="0.1" value="30"></div>
      <div><label>DL 阈值</label><input id="npDl" type="number" step="0.01" value="0.18"></div>
      <div><label>STRING 置信度 ×1000</label><input id="npPpi" type="number" value="400"></div>
      <div><label>枢纽基因指标</label>
        <select id="npHubMethod">
          <option value="mcc">MCC（最大团中心性）</option><option value="mnc">MNC</option>
          <option value="dmnc">DMNC</option><option value="epc">EPC</option>
          <option value="degree">Degree</option><option value="betweenness">Betweenness</option>
          <option value="closeness">Closeness</option><option value="bottleneck">Bottleneck</option>
          <option value="eccentricity">EcCentricity</option><option value="radiality">Radiality</option>
          <option value="stress">Stress</option><option value="clustering">Clustering</option>
          <option value="consensus">Consensus（多指标投票）</option>
        </select>
      </div>
      <div><label>枢纽基因数</label><input id="npHubN" type="number" value="10"></div>
      <div><label>FDR 阈值</label><input id="npFdr" type="number" step="0.01" value="0.05"></div>
      <div style="grid-column:1/-1"><label>成分复核选项</label>
        <label style="font-weight:400"><input type="checkbox" id="npDropReview"> 剔除复核标记成分（严格口径）</label>
        <label style="font-weight:400"><input type="checkbox" id="npCompareReview"> 双口径对照（全量 + 剔除复核各跑一遍）</label>
      </div>
      <div style="grid-column:1/-1"><label>富集基因集库</label>
        <label style="font-weight:400"><input type="checkbox" class="npLib" value="GO_BP" checked> GO 生物过程</label>
        <label style="font-weight:400"><input type="checkbox" class="npLib" value="GO_CC" checked> GO 细胞组分</label>
        <label style="font-weight:400"><input type="checkbox" class="npLib" value="GO_MF" checked> GO 分子功能</label>
        <label style="font-weight:400"><input type="checkbox" class="npLib" value="KEGG" checked> KEGG</label>
        <label style="font-weight:400"><input type="checkbox" class="npLib" value="Reactome"> Reactome</label>
      </div>
    </div>
  </details>
  <div class="row">
    <button id="btnNP" onclick="runNP()">开始分析</button>
    <span class="hint" id="npState"></span>
  </div>
</div>
</div>

<!-- ============ 处方分析 ============ -->
<div id="panelRX" style="display:none">
<div class="card">
  <div class="grid">
    <div>
      <label>方剂数据（CSV / XLSX）</label>
      <input type="file" id="rxFile" accept=".csv,.xlsx,.xls" onchange="loadRxFile(this)">
      <div class="hint">支持 CSV / Excel：中文契约列（处方编号、处方名称、药名、剂量、单位、炮制）、旧长表（formula_id,herb）、宽表（方名 + 药1、药2…）、组成字符串表（一行一首方：黄芪30g、当归10g）；Excel 多工作表、标题行、GBK 编码会自动处理</div>
    </div>
    <div>
      <label>或直接粘贴 CSV 文本</label>
      <textarea id="rxText" placeholder="formula_id,herb
F01,人参
F01,白术"></textarea>
    </div>
  </div>
  <div class="row">
    <button class="ghost" onclick="loadDemoRx()">填入内置 30 首安神方</button>
  </div>
  <details>
    <summary>高级参数（可选）</summary>
    <div class="grid" style="margin-top:10px">
      <div><label>最小支持度</label><input id="rxSupport" type="number" step="0.01" value="0.10"></div>
      <div><label>最小置信度</label><input id="rxConf" type="number" step="0.01" value="0.60"></div>
      <div><label>最小提升度</label><input id="rxLift" type="number" step="0.1" value="1.0"></div>
      <div><label>共现最小次数</label><input id="rxMinCount" type="number" value="3"></div>
      <div style="grid-column:1/-1">
        <label style="font-weight:400"><input type="checkbox" id="rxNorm"> 合并炮制名（炙甘草→甘草、炒白术→白术、煅牡蛎→牡蛎 等）</label>
      </div>
      <div style="grid-column:1/-1">
        <label style="font-weight:400"><input type="checkbox" id="rxNormTerms"> 术语规范化（别名/炮制归并 + 剂量换算 + 十八反十九畏/马兜铃酸核查，输出规范化审计表）</label>
      </div>
      <div><label>1 两 = 多少克（不填则不换算两/钱）</label><input id="rxLiang" type="number" step="1" placeholder="如 30"></div>
    </div>
  </details>
  <div class="row">
    <button id="btnRX" onclick="runRX()">开始分析</button>
    <span class="hint" id="rxState"></span>
  </div>
</div>
</div>

<!-- ============ 对接结果解析 ============ -->
<div id="panelDOCK" style="display:none">
<div class="card">
  <div class="grid">
    <div style="grid-column:1/-1">
      <label>对接目录（含 docking_setup.csv 的目录，或它的上级目录）</label>
      <input id="dockDir" placeholder="例如 /home/user/lingshu_dock/docking 或 D:\\lingshu_dock">
      <div class="hint">先用 <code>lingshu np dock --run-vina</code> 跑完对接；这里解析 *_out.pdbqt，出亲和力表、残基接触、2D 相互作用图和热图。</div>
    </div>
  </div>
  <div class="row">
    <button id="btnDOCK" onclick="runDock()">解析对接结果</button>
    <span class="hint" id="dockState"></span>
  </div>
</div>
</div>

<!-- ============ 参考文献核验 ============ -->
<div id="panelREFS" style="display:none">
<div class="card">
  <div class="grid">
    <div>
      <label>参考文献文件（.bib / .ris / .md / .txt / .docx / .csv / .xlsx）</label>
      <input id="rfFile" type="file" accept=".bib,.ris,.md,.txt,.docx,.csv,.xlsx" onchange="readRefsFile(this)">
      <div class="hint">不选文件时可用下方文本框直接粘贴编号式参考文献（每行一条）</div>
    </div>
    <div>
      <label>正文 / 初稿（可选，检查 [n] 引用编号；不选文件时粘贴到下方文本框）</label>
      <input id="rfTextFile" type="file" accept=".md,.txt,.docx" onchange="readRefsTextFile(this)">
      <div class="hint">支持 <code>[1]</code>、<code>[1,2]</code>、<code>[1-3]</code> 数字编号制</div>
    </div>
  </div>
  <div style="margin-top:12px">
    <label>参考文献列表（或直接粘贴；每行一条，如 <code>[1] 作者. 标题[J]. 期刊, 2020.</code>）</label>
    <textarea id="rfText" rows="5" placeholder="[1] Hopkins AL. Network pharmacology: the next paradigm in drug discovery. Nat Chem Biol. 2008. doi:10.1038/nchembio.118&#10;[2] ..."></textarea>
  </div>
  <div style="margin-top:10px">
    <label>正文文本（可选；粘贴含 [1] [2] 的段落）</label>
    <textarea id="rfBody" rows="3" placeholder="……如网络药理学强调多靶点整体调节[1-2]……"></textarea>
  </div>
  <div style="margin-top:12px">
    <label style="font-weight:400"><input type="checkbox" id="rfOffline" style="width:auto"> 离线模式（只做结构检查，不联网，--offline）</label>
  </div>
  <div style="margin-top:14px">
    <button id="btnRefs" onclick="runRefsCheck()">运行参考文献核验</button>
    <span id="rfState" class="sub"></span>
  </div>
  <div class="hint" style="margin-top:10px">只核验、不补写、不生成文献：逐条与 Crossref 公开记录比对，给出已核实 / 疑似吻合 / DOI 不符 / DOI 查无此号 / 未检索到 / 未核验；未检索到不等于不存在（中文文献请去 CNKI / 万方 / 维普核对）。</div>
</div>
</div>

<!-- ============ 投稿前总检 ============ -->
<div id="panelCHECKUP" style="display:none">
<div class="card">
  <div class="grid">
    <div>
      <label>论文素材包目录（lingshu manuscript / study 的输出目录，含 manifest.json）</label>
      <input id="ckManu" type="text" placeholder="例如 D:\\lingshu_out\\manuscript 或 /home/me/manuscript">
      <div class="hint">填本机路径：总检在本地直接读取该目录，不上传任何文件</div>
    </div>
    <div>
      <label>网络药理学结果目录（可选，填了则加做数字/基因/通路溯源）</label>
      <input id="ckNp" type="text" placeholder="可选：例如 D:\\lingshu_out\\np_xxx">
    </div>
  </div>
  <div style="margin-top:12px">
    <label>待投稿草稿文件（可选，配合上面的 np 结果目录；.docx/.md/.txt 的本机路径）</label>
    <input id="ckPaper" type="text" placeholder="可选：例如 D:\\论文\\草稿.docx">
  </div>
  <div style="margin-top:10px">
    <label style="font-weight:400"><input type="checkbox" id="ckPapercheck" style="width:auto"> 同时做论文反向核查（需填上面的草稿文件；把 17 类中文 + 9 类英文内部一致性规则纳入总检；已填草稿时默认自动开启，取消勾选可关闭）</label>
  </div>
  <div style="margin-top:14px">
    <button id="btnCheckup" onclick="runCheckup()">运行投稿前总检</button>
    <span id="ckState" class="sub"></span>
  </div>
  <div class="hint" style="margin-top:10px">总检只汇总已有核验结果（素材包完整性 / 参考文献核验 / 可选数字溯源），给出 A 通过 / B 有条件通过 / C 不通过；不修改素材包里的任何文件。</div>
</div>
</div>

<!-- ============ 结果 ============ -->
<div class="card" id="resultCard" style="display:none">
  <h3 style="margin:0 0 6px" id="resultTitle">结果</h3>
  <div class="kpis" id="kpis"></div>
  <div id="resultErr" class="err"></div>
  <iframe id="reportFrame" style="display:none"></iframe>
  <div class="row" id="resultLinks"></div>
</div>

</div>

<!-- ============ 药用植物研究 ============ -->
<div id="panelFLORA" style="display:none">
<div class="card">
  <div class="grid">
    <div>
      <label>研究类型</label>
      <select id="flType">
        <option value="cultivation">栽培与种植（处理→产量/品质）</option>
        <option value="physiology">生理与品质性状</option>
        <option value="ecology">生态与适生区（需坐标+环境图层）</option>
        <option value="metabolism">代谢与成分</option>
        <option value="microbiome">微生物组（需丰度表）</option>
        <option value="genetics">遗传多样性（需基因型表）</option>
        <option value="taxonomy">分类与鉴定（需参考序列）</option>
        <option value="breeding">育种与种质</option>
        <option value="conservation">保护与资源评估</option>
        <option value="postharvest">采收与加工</option>
        <option value="biotech">生物技术</option>
        <option value="ethnobotany">民族植物学</option>
        <option value="general">通用探索</option>
      </select>
      <div class="hint">不确定选哪个？先看 <code>lingshu flora types</code>，或先用「通用」跑描述统计</div>
    </div>
    <div>
      <label>样本表（csv / xlsx，必需）</label>
      <input id="flFile" type="file" accept=".csv,.xlsx,.xls" onchange="readFlFile(this,'samples')">
      <div class="hint">一行一个样本；示例行 <code>synthetic=1</code> 请删除后再上传</div>
    </div>
  </div>
  <details>
    <summary>可选附表（按类型）</summary>
    <div class="grid" style="margin-top:10px">
      <div><label>丰度表（微生物组/成分）</label><input id="flAb" type="file" accept=".csv,.xlsx" onchange="readFlFile(this,'abundance')"></div>
      <div><label>基因型表（遗传多样性）</label><input id="flGe" type="file" accept=".csv,.xlsx" onchange="readFlFile(this,'genotype')"></div>
      <div><label>α 水平</label><input id="flAlpha" type="number" step="0.01" value="0.05"></div>
      <div style="display:flex;align-items:center;gap:8px">
        <input id="flSyn" type="checkbox" style="width:auto"><label for="flSyn" style="margin:0">允许合成/演示数据</label>
      </div>
    </div>
  </details>
  <div style="margin-top:14px">
    <button id="btnFlora" onclick="runFlora()">运行药用植物分析</button>
    <span id="flState" class="sub"></span>
  </div>
</div>
</div>

<!-- ============ 原创性自查 ============ -->
<div id="panelORIG" style="display:none">
<div class="card">
  <div class="grid">
    <div>
      <label>待检文稿（.md / .txt / .docx，必需）</label>
      <input id="ogFile" type="file" accept=".md,.markdown,.txt,.docx" onchange="readOrigFile(this)">
      <div class="hint">论文初稿、研究报告、开题报告都可；Word 请用 .docx 格式</div>
    </div>
    <div>
      <label>比对语料（可多选：往届论文 / 参考例文 / 自己的旧稿）</label>
      <input id="ogCorpus" type="file" accept=".md,.markdown,.txt,.docx" multiple onchange="readOrigCorpus(this)">
      <div class="hint">不查重可以不选；只在本地比对，不上传任何外部数据库</div>
    </div>
  </div>
  <div style="margin-top:12px;display:flex;gap:18px;flex-wrap:wrap;align-items:flex-end">
    <div>
      <label>判重口径（连续 N 字相同即命中）</label>
      <input id="ogShingle" type="number" value="13" min="3" style="width:130px">
    </div>
    <div style="display:flex;align-items:center;gap:8px;padding-bottom:6px">
      <input id="ogRewrite" type="checkbox" style="width:auto">
      <label for="ogRewrite" style="margin:0">同时生成修订稿（只改句法，数字/英文/引文守恒校验）</label>
    </div>
  </div>
  <div style="margin-top:14px">
    <button id="btnOrig" onclick="runOrig()">开始原创性自查</button>
    <span id="ogState" class="sub"></span>
  </div>
  <div class="hint" style="margin-top:10px">说明：本工具是「可解释的风格学自检 + 本地查重自查」，不是知网 AIGC / 维普 / Turnitin 等官方检测器，分数不能对外声称为官方 AI 率或查重率。</div>
</div>
</div>

<!-- ============ 中医诊疗审计 ============ -->
<div id="panelCLINIC" style="display:none">
<div class="card">
  <div class="grid">
    <div>
      <label>病例表（.xlsx，含病例表 / 症状表 / 疗效表 / 体质得分表；.csv/.json 也可）</label>
      <input id="clFile" type="file" accept=".xlsx,.xls,.csv,.json" onchange="readClinicFile(this)">
      <div class="hint">可用 <code>lingshu clinic init --project 目录</code> 生成模板；未脱敏 / 临床无伦理号 / 证候未锚定 / 舌脉不在受控词表会被门禁拦截</div>
    </div>
    <div>
      <label>最小临床重要差异 MCID（可空）</label>
      <input id="clMcid" type="number" step="0.1" placeholder="留空 → 临床意义判为 not_assessable">
      <div class="hint">不填只做统计检验，不会判「有效 / 无效」</div>
    </div>
  </div>
  <div style="margin-top:14px">
    <button id="btnClinic" onclick="runClinic()">运行诊疗逻辑审计</button>
    <span id="clState" class="sub"></span>
  </div>
  <div class="hint" style="margin-top:10px">确定性计算、无 AI 辨证：证候只比对标准条目的匹配程度，方证只比术语，体质—证候只给统计关联，疗效只给配对检验与 MCID 分区。</div>
</div>
</div>

<!-- ============ 民族医药 ============ -->
<div id="panelETHNIC" style="display:none">
<div class="card">
  <div class="grid">
    <div>
      <label>民族医数据表（.xlsx，含记录表 / 药味表 / 映射表；.csv/.json 也可）</label>
      <input id="etFile" type="file" accept=".xlsx,.xls,.csv,.json" onchange="readEthnicFile(this)">
      <div class="hint">可用 <code>lingshu ethnic init --project 目录</code> 生成模板</div>
    </div>
    <div>
      <label>体系</label>
      <select id="etSystem">
        <option value="tibetan">藏医 tibetan</option>
        <option value="mongolian">蒙医 mongolian</option>
        <option value="uyghur">维医 uyghur</option>
        <option value="dai">傣医 dai</option>
        <option value="miao">苗医 miao</option>
        <option value="zhuang">壮医 zhuang</option>
        <option value="yao">瑶医 yao</option>
        <option value="korean">朝医 korean</option>
        <option value="kazakh">哈萨克医 kazakh</option>
        <option value="yi">彝医 yi</option>
        <option value="tujia">土家医 tujia</option>
        <option value="dong">侗医 dong</option>
        <option value="she">畲医 she</option>
        <option value="hui">回医 hui</option>
        <option value="li">黎医 li</option>
        <option value="other">其他 other</option>
      </select>
      <div class="hint">默认只返回该体系的子图谱</div>
    </div>
  </div>
  <div style="margin-top:12px;display:flex;gap:18px;flex-wrap:wrap">
    <label style="font-weight:400"><input type="checkbox" id="etCross" style="width:auto"> 显式允许跨体系查询（--cross-system）</label>
    <label style="font-weight:400"><input type="checkbox" id="etTcm" style="width:auto"> 显式做与中医的跨体系对比（--tcm-comparison）</label>
  </div>
  <div style="margin-top:14px">
    <button id="btnEthnic" onclick="runEthnic()">运行民族医药分析</button>
    <span id="etState" class="sub"></span>
  </div>
  <div class="hint" style="margin-top:10px">映射不等于等价：equivalent 缺依据阻断，analogous / 低置信度不得用于下游计算，未映射术语单列不合并；默认不做中医式方剂配伍角色。</div>
</div>
</div>

<!-- ============ 民族药方法学与伦理 ============ -->
<div id="panelETHMETHOD" style="display:none">
<div class="card">
  <div class="grid">
    <div>
      <label>体系</label>
      <select id="emSystem">
        <option value="tibetan">藏医 tibetan（四大民族药）</option>
        <option value="mongolian">蒙医 mongolian（四大民族药）</option>
        <option value="uyghur">维医 uyghur（四大民族药）</option>
        <option value="dai">傣医 dai（四大民族药）</option>
        <option value="miao">苗医 miao</option><option value="zhuang">壮医 zhuang</option>
        <option value="yao">瑶医 yao</option><option value="korean">朝医 korean</option>
        <option value="kazakh">哈萨克医 kazakh</option><option value="yi">彝医 yi</option>
        <option value="tujia">土家医 tujia</option><option value="dong">侗医 dong</option>
        <option value="she">畲医 she</option><option value="hui">回医 hui</option>
        <option value="li">黎医 li</option><option value="other">其他 other</option>
      </select>
    </div>
    <div>
      <label>研究类型</label>
      <select id="emStudyType">
        <option value="network">网络药理学 network</option>
        <option value="clinical">临床研究 clinical</option>
        <option value="ethnobotany">民族植物学调查 ethnobotany</option>
        <option value="review">综述/系统评价 review</option>
        <option value="mechanism">机制实验 mechanism</option>
      </select>
    </div>
    <div>
      <label>输出语言</label>
      <select id="emLang">
        <option value="both">中英文双语（投稿用）</option>
        <option value="zh">仅中文（学位论文）</option>
        <option value="en">仅英文（SCI）</option>
      </select>
    </div>
    <div>
      <label>研究题目</label>
      <input id="emTitle" placeholder="例：藏药 X 方治疗 Y 的网络药理学研究">
    </div>
  </div>
  <div class="grid" style="margin-top:10px">
    <div><label>数据来源（典籍/数据库/田野，注明版本）</label><input id="emSources" placeholder="《四部医典》藏文版（版本已核实）+ 藏药材标准"></div>
    <div><label>软件与版本</label><input id="emSoftware" placeholder="TCMSP 2.3；Cytoscape 3.10.2"></div>
    <div><label>理论框架 / 受控词依据</label><input id="emFramework" placeholder="rlung / mkhris_pa / bad_kan"></div>
    <div><label>转写方案</label><input id="emTranslit" placeholder="THL 简化转写 / Wylie / 拉丁转写（注明方案）"></div>
    <div><label>受控词表版本</label><input id="emVocab" placeholder="lingshu ethnic lib v0.58"></div>
    <div><label>统计方法</label><input id="emStats" placeholder="Mann-Whitney U；BH-FDR；α=0.05"></div>
  </div>
  <div class="grid" style="margin-top:10px">
    <div><label>传统知识持有人/提供者（必填，填不出即阻断）</label><input id="emTkHolders" placeholder="某藏医院藏医科知识持有人（含署名方式）"></div>
    <div><label>知识获取授权（PIC / 访谈协议 / 机构证明）</label><input id="emTkConsent" placeholder="PIC 文件 2 份"></div>
    <div><label>惠益分享安排（可选）</label><input id="emBenefit" placeholder="成果共享与联合署名"></div>
    <div><label>数据与代码可用性</label><input id="emData" placeholder="GitHub 仓库 + 附录 S1"></div>
    <div><label>伦理批件号（涉人研究必填）</label><input id="emEthics" placeholder="XZ-ETH-2027-001"></div>
    <div><label>使用的 AI 工具（披露用）</label><input id="emAi" placeholder="灵素 Lingshu v0.58"></div>
  </div>
  <div style="margin-top:12px">
    <label style="font-weight:400"><input type="checkbox" id="emHuman" style="width:auto"> 涉及人类受试者 / 人源样本（需伦理批号，缺失即阻断）</label>
  </div>
  <div style="margin-top:14px">
    <button id="btnEthMethod" onclick="runEthMethod()">生成方法与伦理章节</button>
    <span id="emState" class="sub"></span>
  </div>
  <div class="hint" style="margin-top:10px">不编造：未填项一律输出 <code>【待填：…】</code> 并在文末汇总待补清单；涉人无伦理批号、传统知识未署名 → 直接阻断（不得投稿）。</div>
</div>
</div>

<!-- ============ 方法学（中医药主流研究类型） ============ -->
<div id="panelMETHODS" style="display:none">
<div class="card">
  <div class="grid">
    <div>
      <label>研究类型</label>
      <select id="gmDomain" onchange="loadMethodsSchema()">
        <option value="np">网络药理学 np</option>
        <option value="rx">处方数据挖掘 rx</option>
        <option value="clinic">中医临床 clinic</option>
        <option value="flora">药用植物与资源 flora</option>
        <option value="dock">分子对接 dock</option>
        <option value="wet">湿实验验证 wet</option>
      </select>
    </div>
    <div>
      <label>输出语言</label>
      <select id="gmLang">
        <option value="both">中英文双语（投稿用）</option>
        <option value="zh">仅中文（学位论文）</option>
        <option value="en">仅英文（SCI）</option>
      </select>
    </div>
    <div>
      <label>研究题目</label>
      <input id="gmTitle" placeholder="例：黄芪-丹参治疗冠心病网络药理学与分子对接研究">
    </div>
    <div>
      <label>数据与代码可用性</label>
      <input id="gmData" placeholder="GitHub 仓库 + 附录 S1–S3">
    </div>
    <div>
      <label>使用的 AI 工具（披露用）</label>
      <input id="gmAi" placeholder="灵素 Lingshu v0.59">
    </div>
  </div>
  <div style="margin-top:12px;display:flex;gap:18px;flex-wrap:wrap">
    <label style="font-weight:400"><input type="checkbox" id="gmClaimDock" style="width:auto"> 声明做了分子对接验证（缺 PDB/重对接 RMSD 即阻断）</label>
    <label style="font-weight:400"><input type="checkbox" id="gmClaimWet" style="width:auto"> 声明做了湿实验验证（缺方法学验证即阻断）</label>
    <label style="font-weight:400"><input type="checkbox" id="gmHuman" style="width:auto"> 涉及人类受试者/人源样本（缺伦理批号即阻断）</label>
    <label style="font-weight:400"><input type="checkbox" id="gmAnimal" style="width:auto"> 涉及动物实验（缺动物伦理批号即阻断）</label>
  </div>
  <div id="gmFields" style="margin-top:14px"></div>
  <div style="margin-top:14px">
    <button id="btnMethods" onclick="runMethods()">生成方法与报告规范章节</button>
    <span id="gmState" class="sub"></span>
  </div>
  <div class="hint" style="margin-top:10px">不编造：数据库版本、阈值、检索词、批号、PDB ID 一律由你填写；未填输出 <code>【待填：…】</code> 并列待补清单；声明与证据不一致（如说做了对接却无 RMSD）直接阻断，不得投稿。</div>
</div>
</div>

<!-- ============ 论文反向核查 ============ -->
<div id="panelPAPERCHECK" style="display:none">
<div class="card">
  <div>
    <label>待核查论文（.docx / .pdf / .md / .txt）</label>
    <input type="file" id="pcFile" accept=".docx,.pdf,.md,.txt" onchange="readPcFile(this)">
    <div class="hint">17 类中文规则（拓扑平均度、阈值矛盾、度值等差、样本量口径、增长率/改善率、配对 t、关联规则、表格合计、频数×百分比、高频药累计下限、方差分析 F 值、时间线、中药名错别字、成分数口径、P 值方向说反、性别例数合计、缩写首现未定义）+ 9 类英文论文专项规则（average degree、threshold、growth rate、support symmetry、Total row、sample size、ANOVA F、P = 0.000、95% CI order）。表格级规则请给 .docx；全文不上传云端，只在本机处理。</div>
  </div>
  <div style="margin-top:14px">
    <button id="btnPapercheck" onclick="runPapercheck()">运行反向核查</button>
    <span id="pcState" class="sub"></span>
  </div>
</div>
</div>

<!-- ============ 开放获取（OA） ============ -->
<div id="panelOA" style="display:none">
<div class="card">
  <div class="grid">
    <div>
      <label>参考文献文件（可选，.bib/.ris/.md/.txt/.csv）</label>
      <input type="file" id="oaFile" accept=".bib,.ris,.md,.txt,.csv" onchange="readOaFile(this)">
    </div>
    <div>
      <label>或直接输入 DOI（每行一个）</label>
      <textarea id="oaDois" rows="3" placeholder="10.1038/nature12373&#10;10.1016/j.phymed.2017.08.012"></textarea>
    </div>
  </div>
  <div style="margin-top:14px">
    <button id="btnOa" onclick="runOa()">查询免费全文</button>
    <span id="oaState" class="sub"></span>
  </div>
  <div class="hint" style="margin-top:10px">只查 OpenAlex + Europe PMC 公开接口返回的合法免费全文（金色/绿色/混合 OA），不绕过付费墙、不下载盗版；查不到写「未发现免费全文」。需要联网。</div>
</div>

<!-- ============ 文化资源保护（heritage） ============ -->
<div id="panelHERITAGE" style="display:none">
<div class="card">
  <div>
    <label>文化资源登记表（.xlsx/.xls/.csv/.json；列名见 <code>lingshu heritage init</code> 模板）</label>
    <input type="file" id="htFile" accept=".xlsx,.xls,.csv,.json" onchange="readHeritageFile(this)">
    <div class="hint">审计内容：必填缺失、来源出处、授权/惠益分享状态、保护级别、濒危/失传是否登记保护措施、重复登记、示例占位行。纯本机处理，不上传云端。</div>
  </div>
  <div style="margin-top:14px">
    <button id="btnHeritage" onclick="runHeritage()">运行文化资源保护审计</button>
    <span id="htState" class="sub"></span>
  </div>
  <div class="hint" style="margin-top:10px">只做登记缺口提示，不认定非遗/地理标志/道地药材等法定身份；未授权/待确认内容不要公开发布或商用。先运行 <code>lingshu heritage init --project 目录</code> 取登记模板。</div>
</div>
</div>
</div>

<script>
let rxFileB64 = null, rxFileName = null;
function showTab(which){
  const map = {np: 'panelNP', rx: 'panelRX', dock: 'panelDOCK', flora: 'panelFLORA', orig: 'panelORIG', clinic: 'panelCLINIC', ethnic: 'panelETHNIC', refs: 'panelREFS', checkup: 'panelCHECKUP', papercheck: 'panelPAPERCHECK', oa: 'panelOA', heritage: 'panelHERITAGE', ethmethod: 'panelETHMETHOD', methods: 'panelMETHODS'};
  for(const k in map){ document.getElementById(map[k]).style.display = (k === which) ? '' : 'none'; }
  document.getElementById('tabNP').classList.toggle('on', which === 'np');
  document.getElementById('tabRX').classList.toggle('on', which === 'rx');
  document.getElementById('tabDOCK').classList.toggle('on', which === 'dock');
  document.getElementById('tabFLORA').classList.toggle('on', which === 'flora');
  document.getElementById('tabORIG').classList.toggle('on', which === 'orig');
  document.getElementById('tabCLINIC').classList.toggle('on', which === 'clinic');
  document.getElementById('tabETHNIC').classList.toggle('on', which === 'ethnic');
  document.getElementById('tabREFS').classList.toggle('on', which === 'refs');
  document.getElementById('tabCHECKUP').classList.toggle('on', which === 'checkup');
  document.getElementById('tabPAPERCHECK').classList.toggle('on', which === 'papercheck');
  document.getElementById('tabOA').classList.toggle('on', which === 'oa');
  document.getElementById('tabHERITAGE').classList.toggle('on', which === 'heritage');
  document.getElementById('tabETHMETHOD').classList.toggle('on', which === 'ethmethod');
  document.getElementById('tabMETHODS').classList.toggle('on', which === 'methods');
  if(which === 'methods' && !window.__gmLoaded){ loadMethodsSchema(); }
}
function esc(s){ return String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
function kpi(el, items){
  document.getElementById('kpis').innerHTML = items.map(([k,v]) =>
    `<div class="kpi"><b>${esc(v)}</b><span>${esc(k)}</span></div>`).join('');
}
async function postJSON(url, body){
  const r = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
  return await r.json();
}
async function runNP(){
  const btn = document.getElementById('btnNP'), st = document.getElementById('npState');
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在分析，首次运行需联网抓数据，可能要 1–3 分钟…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const res = await postJSON('/api/np', {
      pack: document.getElementById('npPack').value,
      herbs: document.getElementById('npHerbs').value,
      disease: document.getElementById('npDisease').value,
      ob: +document.getElementById('npOb').value,
      dl: +document.getElementById('npDl').value,
      ppi_score: +document.getElementById('npPpi').value,
      hub_method: document.getElementById('npHubMethod').value,
      hub_n: +document.getElementById('npHubN').value,
      fdr: +document.getElementById('npFdr').value,
      drop_review: document.getElementById('npDropReview').checked,
      compare_review: document.getElementById('npCompareReview').checked,
      libraries: Array.from(document.querySelectorAll('.npLib:checked')).map(x => x.value)
    });
    if(!res.ok){ document.getElementById('resultErr').textContent = res.error || '运行失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '网络药理学结果 · ' + res.name;
    kpi(document.getElementById('kpis'), res.kpis);
    document.getElementById('reportFrame').src = res.report_url;
    document.getElementById('reportFrame').style.display = '';
    const base = res.report_url.replace(/report\.html$/, '');
    document.getElementById('resultLinks').innerHTML =
      `<a href="${res.report_url}" target="_blank"><button class="ghost">新窗口打开报告</button></a>` +
      `<a href="${base}%E5%A4%84%E6%96%B9%E5%88%86%E6%9E%90%E6%8A%A5%E5%91%8A.docx" download><button class="ghost">下载 Word 报告</button></a>` +
      `<a href="${base}%E5%A4%84%E6%96%B9%E5%88%86%E6%9E%90%E7%BB%93%E6%9E%9C.xlsx" download><button class="ghost">下载 Excel 表格</button></a>`;
    st.textContent = '完成 ✓';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}
function loadRxFile(input){
  const f = input.files[0]; if(!f) return;
  const rd = new FileReader();
  rd.onload = () => {
    const s = String(rd.result || '');
    if(s.endsWith('.xlsx') || s.endsWith('.xls')){ rxFileB64 = null; rxFileName = null; return; }
    rxFileB64 = s; rxFileName = f.name;
    // 同时尝试显示文本（GBK 文件浏览器可能乱码，不影响解析：解析以 base64 原文上传）
    try{
      const bin = atob(s.split(',')[1]); const bytes = Uint8Array.from(bin, c => c.charCodeAt(0));
      document.getElementById('rxText').value = new TextDecoder('utf-8', {fatal:false}).decode(bytes);
    }catch(e){}
  };
  rd.readAsDataURL(f);
}
async function runDock(){
  const btn = document.getElementById('btnDOCK'), st = document.getElementById('dockState');
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在解析并出图…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const res = await postJSON('/api/dock-analyze', { dir: document.getElementById('dockDir').value });
    if(!res.ok){ document.getElementById('resultErr').textContent = res.error || '运行失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '对接解析结果';
    kpi(document.getElementById('kpis'), res.kpis);
    document.getElementById('reportFrame').src = res.report_url;
    document.getElementById('reportFrame').style.display = '';
    document.getElementById('resultLinks').innerHTML =
      `<a href="${res.report_url}" target="_blank"><button class="ghost">新窗口打开报告</button></a>`;
    st.textContent = '完成 ✓';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}

const flFiles = {};
function readFlFile(input, key){
  const f = input.files && input.files[0];
  if(!f){ delete flFiles[key]; return; }
  const r = new FileReader();
  r.onload = () => { flFiles[key] = {b64: String(r.result), name: f.name}; };
  r.readAsDataURL(f);
}
async function runFlora(){
  const btn = document.getElementById('btnFlora'), st = document.getElementById('flState');
  if(!flFiles.samples){ st.textContent = '请先选择样本表'; return; }
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在分析…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const res = await postJSON('/api/flora', {
      study_type: document.getElementById('flType').value,
      file_base64: flFiles.samples.b64, filename: flFiles.samples.name,
      abundance_base64: flFiles.abundance ? flFiles.abundance.b64 : null,
      abundance_filename: flFiles.abundance ? flFiles.abundance.name : null,
      genotype_base64: flFiles.genotype ? flFiles.genotype.b64 : null,
      genotype_filename: flFiles.genotype ? flFiles.genotype.name : null,
      alpha: +document.getElementById('flAlpha').value || 0.05,
      allow_synthetic: document.getElementById('flSyn').checked
    });
    if(!res.ok && !res.report_url){ document.getElementById('resultErr').textContent = res.error || '运行失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '药用植物研究结果 · ' + res.name;
    kpi(document.getElementById('kpis'), res.kpis);
    document.getElementById('reportFrame').src = res.report_url;
    document.getElementById('reportFrame').style.display = '';
    let links = `<a href="${res.report_url}" target="_blank"><button class="ghost">新窗口打开报告</button></a>`;
    if(res.docx_url) links += ` <a href="${res.docx_url}" target="_blank"><button class="ghost">下载 Word 报告</button></a>`;
    if(res.xlsx_url) links += ` <a href="${res.xlsx_url}" target="_blank"><button class="ghost">下载 Excel</button></a>`;
    if(res.issues && res.issues.length){
      links += `<div class="sub" style="margin-top:10px">门禁提示：${res.issues.map(i=>`<code>${esc(i.code)}</code> ${esc(i.message)}`).join('；')}</div>`;
    }
    document.getElementById('resultLinks').innerHTML = links;
    st.textContent = res.ok ? '完成 ✓' : '已生成报告，但门禁未通过';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}
const ogFiles = {text: null, corpus: []};
function readOrigFile(input){
  const f = input.files && input.files[0];
  if(!f){ ogFiles.text = null; return; }
  const r = new FileReader();
  r.onload = () => { ogFiles.text = {b64: String(r.result), name: f.name}; };
  r.readAsDataURL(f);
}
function readOrigCorpus(input){
  ogFiles.corpus = [];
  Array.from(input.files || []).forEach(f => {
    const r = new FileReader();
    r.onload = () => { ogFiles.corpus.push({b64: String(r.result), name: f.name}); };
    r.readAsDataURL(f);
  });
}
async function runOrig(){
  const btn = document.getElementById('btnOrig'), st = document.getElementById('ogState');
  if(!ogFiles.text){ st.textContent = '请先选择待检文稿'; return; }
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在检查…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const res = await postJSON('/api/orig', {
      file_base64: ogFiles.text.b64, filename: ogFiles.text.name,
      corpus: ogFiles.corpus,
      shingle: +document.getElementById('ogShingle').value || 13,
      rewrite: document.getElementById('ogRewrite').checked
    });
    if(!res.ok){ document.getElementById('resultErr').textContent = res.error || '运行失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '原创性自查报告 · ' + res.name;
    kpi(document.getElementById('kpis'), res.kpis);
    document.getElementById('reportFrame').src = res.report_url;
    document.getElementById('reportFrame').style.display = '';
    let links = `<a href="${res.report_url}" target="_blank"><button class="ghost">新窗口打开报告</button></a>`;
    if(res.docx_url) links += ` <a href="${res.docx_url}" target="_blank"><button class="ghost">下载修订稿 Word</button></a>`;
    if(res.md_url) links += ` <a href="${res.md_url}" target="_blank"><button class="ghost">下载修订稿 Markdown</button></a>`;
    links += `<div class="sub" style="margin-top:10px">${esc(res.disclaimer || '')}</div>`;
    document.getElementById('resultLinks').innerHTML = links;
    st.textContent = '完成 ✓';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}
const clState = {file: null};
function readClinicFile(input){
  const f = input.files && input.files[0];
  if(!f){ clState.file = null; return; }
  const r = new FileReader();
  r.onload = () => { clState.file = {b64: String(r.result), name: f.name}; };
  r.readAsDataURL(f);
}
async function runClinic(){
  const btn = document.getElementById('btnClinic'), st = document.getElementById('clState');
  if(!clState.file){ st.textContent = '请先选择病例表'; return; }
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在运行四条确定性链路…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const res = await postJSON('/api/clinic', {
      file_base64: clState.file.b64, filename: clState.file.name,
      mcid: document.getElementById('clMcid').value
    });
    if(!res.ok){ document.getElementById('resultErr').textContent = res.error || '运行失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '中医诊疗逻辑审计报告 · ' + res.name;
    kpi(document.getElementById('kpis'), res.kpis);
    document.getElementById('reportFrame').src = res.report_url;
    document.getElementById('reportFrame').style.display = '';
    let links = `<a href="${res.report_url}" target="_blank"><button class="ghost">新窗口打开报告</button></a>`;
    if(res.docx_url) links += ` <a href="${res.docx_url}" target="_blank"><button class="ghost">下载 Word 报告</button></a>`;
    if(res.xlsx_url) links += ` <a href="${res.xlsx_url}" target="_blank"><button class="ghost">下载结果 Excel</button></a>`;
    links += `<div class="sub" style="margin-top:10px">${esc(res.disclaimer || '')}</div>`;
    document.getElementById('resultLinks').innerHTML = links;
    st.textContent = '完成 ✓';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}
const etState = {file: null};
function readEthnicFile(input){
  const f = input.files && input.files[0];
  if(!f){ etState.file = null; return; }
  const r = new FileReader();
  r.onload = () => { etState.file = {b64: String(r.result), name: f.name}; };
  r.readAsDataURL(f);
}
const rfState = {file: null, textFile: null};
function readRefsFile(input){
  const f = input.files && input.files[0];
  if(!f){ rfState.file = null; return; }
  const r = new FileReader();
  r.onload = () => { rfState.file = {b64: String(r.result), name: f.name}; };
  r.readAsDataURL(f);
}
function readRefsTextFile(input){
  const f = input.files && input.files[0];
  if(!f){ rfState.textFile = null; return; }
  const r = new FileReader();
  r.onload = () => { rfState.textFile = {b64: String(r.result), name: f.name}; };
  r.readAsDataURL(f);
}
async function runRefsCheck(){
  const btn = document.getElementById('btnRefs'), st = document.getElementById('rfState');
  const pasted = document.getElementById('rfText').value.trim();
  const bodyTxt = document.getElementById('rfBody').value.trim();
  if(!rfState.file && !pasted){ st.textContent = '请选择参考文献文件，或粘贴参考文献列表'; return; }
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在核验参考文献…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const res = await postJSON('/api/refs', {
      file_base64: rfState.file ? rfState.file.b64 : null,
      filename: rfState.file ? rfState.file.name : null,
      refs_text: pasted,
      body_text: bodyTxt,
      offline: document.getElementById('rfOffline').checked
    });
    if(!res.ok){ document.getElementById('resultErr').textContent = res.error || '运行失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '参考文献核验报告 · ' + res.name;
    kpi(document.getElementById('kpis'), res.kpis);
    document.getElementById('reportFrame').src = res.report_url;
    document.getElementById('reportFrame').style.display = '';
    let links = `<a href="${res.report_url}" target="_blank"><button class="ghost">新窗口打开报告</button></a>`;
    if(res.docx_url) links += ` <a href="${res.docx_url}" target="_blank"><button class="ghost">下载 Word 报告</button></a>`;
    if(res.xlsx_url) links += ` <a href="${res.xlsx_url}" target="_blank"><button class="ghost">下载结果 Excel</button></a>`;
    links += `<div class="sub" style="margin-top:10px">${esc(res.disclaimer || '')}</div>`;
    document.getElementById('resultLinks').innerHTML = links;
    st.textContent = '完成 ✓';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}
const pcState = {file: null}, oaState = {file: null};
function readPcFile(input){
  const f = input.files && input.files[0]; if(!f){ pcState.file = null; return; }
  const r = new FileReader(); r.onload = () => { pcState.file = {b64: String(r.result), name: f.name}; }; r.readAsDataURL(f);
}
function readOaFile(input){
  const f = input.files && input.files[0]; if(!f){ oaState.file = null; return; }
  const r = new FileReader(); r.onload = () => { oaState.file = {b64: String(r.result), name: f.name}; }; r.readAsDataURL(f);
}
async function runPapercheck(){
  const btn = document.getElementById('btnPapercheck'), st = document.getElementById('pcState');
  if(!pcState.file){ st.textContent = '请先选择论文文件（.docx/.pdf/.md/.txt）'; return; }
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在反向核查论文…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const res = await postJSON('/api/papercheck', {file_base64: pcState.file.b64, filename: pcState.file.name});
    if(!res.ok){ document.getElementById('resultErr').textContent = res.error || '核查失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '论文反向核查 · 等级 ' + res.grade + '（' + res.score + ' 分）';
    kpi(document.getElementById('kpis'), res.kpis || []);
    document.getElementById('reportFrame').src = res.report_url;
    document.getElementById('reportFrame').style.display = '';
    let links = `<a href="${res.report_url}" target="_blank"><button class="ghost">新窗口打开报告</button></a>`;
    if(res.docx_url) links += ` <a href="${res.docx_url}" target="_blank"><button class="ghost">下载 Word 报告</button></a>`;
    if(res.csv_url) links += ` <a href="${res.csv_url}" target="_blank"><button class="ghost">下载明细 CSV</button></a>`;
    links += `<div class="sub" style="margin-top:10px">${esc(res.disclaimer || '')}</div>`;
    document.getElementById('resultLinks').innerHTML = links;
    st.textContent = '完成 ✓';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}
async function runOa(){
  const btn = document.getElementById('btnOa'), st = document.getElementById('oaState');
  const dois = document.getElementById('oaDois').value.split(/[\s,;，；]+/).map(x => x.trim()).filter(Boolean);
  if(!oaState.file && !dois.length){ st.textContent = '请选择参考文献文件，或输入至少一个 DOI'; return; }
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在查询 OpenAlex / Europe PMC…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const res = await postJSON('/api/oa', {
      file_base64: oaState.file ? oaState.file.b64 : null,
      filename: oaState.file ? oaState.file.name : null,
      dois: dois
    });
    if(!res.ok){ document.getElementById('resultErr').textContent = res.error || '查询失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '开放获取全文定位';
    kpi(document.getElementById('kpis'), res.kpis || []);
    document.getElementById('reportFrame').src = res.report_url;
    document.getElementById('reportFrame').style.display = '';
    let links = `<a href="${res.report_url}" target="_blank"><button class="ghost">新窗口打开报告</button></a>`;
    if(res.csv_url) links += ` <a href="${res.csv_url}" target="_blank"><button class="ghost">下载清单 CSV</button></a>`;
    links += `<div class="sub" style="margin-top:10px">${esc(res.disclaimer || '')}</div>`;
    document.getElementById('resultLinks').innerHTML = links;
    st.textContent = '完成 ✓';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}
const htState = {file: null};
function readHeritageFile(input){
  const f = input.files && input.files[0]; if(!f){ htState.file = null; return; }
  const r = new FileReader(); r.onload = () => { htState.file = {b64: String(r.result), name: f.name}; }; r.readAsDataURL(f);
}
async function runHeritage(){
  const btn = document.getElementById('btnHeritage'), st = document.getElementById('htState');
  if(!htState.file){ st.textContent = '请先选择文化资源登记表（.xlsx/.xls/.csv/.json）'; return; }
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在审计文化资源登记表…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const res = await postJSON('/api/heritage', {file_base64: htState.file.b64, filename: htState.file.name});
    if(!res.ok){ document.getElementById('resultErr').textContent = res.error || '审计失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '文化资源保护审计 · 等级 ' + (res.grade || '');
    kpi(document.getElementById('kpis'), res.kpis || []);
    document.getElementById('reportFrame').src = res.report_url;
    document.getElementById('reportFrame').style.display = '';
    let links = `<a href="${res.report_url}" target="_blank"><button class="ghost">新窗口打开报告</button></a>`;
    if(res.docx_url) links += ` <a href="${res.docx_url}" target="_blank"><button class="ghost">下载 Word 报告</button></a>`;
    if(res.xlsx_url) links += ` <a href="${res.xlsx_url}" target="_blank"><button class="ghost">下载结果 Excel</button></a>`;
    if(res.csv_url) links += ` <a href="${res.csv_url}" target="_blank"><button class="ghost">下载明细 CSV</button></a>`;
    links += `<div class="sub" style="margin-top:10px">${esc(res.disclaimer || '')}</div>`;
    document.getElementById('resultLinks').innerHTML = links;
    st.textContent = '完成 ✓';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}
async function runCheckup(){
  const btn = document.getElementById('btnCheckup'), st = document.getElementById('ckState');
  const manu = document.getElementById('ckManu').value.trim();
  if(!manu){ st.textContent = '请填写论文素材包目录'; return; }
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在总检…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const res = await postJSON('/api/checkup', {
      manuscript: manu,
      np_dir: document.getElementById('ckNp').value.trim() || null,
      paper: document.getElementById('ckPaper').value.trim() || null,
      papercheck: document.getElementById('ckPapercheck').checked ? true : null
    });
    if(!res.ok && !res.kpis){ document.getElementById('resultErr').textContent = res.error || '总检失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '投稿前总检 · ' + (res.verdict || '');
    kpi(document.getElementById('kpis'), res.kpis || []);
    document.getElementById('reportFrame').src = res.report_url;
    document.getElementById('reportFrame').style.display = '';
    let links = `<a href="${res.report_url}" target="_blank"><button class="ghost">新窗口打开报告</button></a>`;
    if(res.docx_url) links += ` <a href="${res.docx_url}" target="_blank"><button class="ghost">下载 Word 报告</button></a>`;
    if(res.xlsx_url) links += ` <a href="${res.xlsx_url}" target="_blank"><button class="ghost">下载终检清单 Excel</button></a>`;
    links += `<div class="sub" style="margin-top:10px">${esc(res.disclaimer || '')}</div>`;
    document.getElementById('resultLinks').innerHTML = links;
    st.textContent = res.ok ? '完成 ✓' : '存在阻断项，请按报告逐条处理';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}
async function runEthnic(){
  const btn = document.getElementById('btnEthnic'), st = document.getElementById('etState');
  if(!etState.file){ st.textContent = '请先选择民族医数据表'; return; }
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在运行民族医药分析…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const res = await postJSON('/api/ethnic', {
      file_base64: etState.file.b64, filename: etState.file.name,
      system: document.getElementById('etSystem').value,
      cross_system: document.getElementById('etCross').checked,
      tcm_comparison: document.getElementById('etTcm').checked
    });
    if(!res.ok){ document.getElementById('resultErr').textContent = res.error || '运行失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '民族医药分析报告 · ' + res.name;
    kpi(document.getElementById('kpis'), res.kpis);
    document.getElementById('reportFrame').src = res.report_url;
    document.getElementById('reportFrame').style.display = '';
    let links = `<a href="${res.report_url}" target="_blank"><button class="ghost">新窗口打开报告</button></a>`;
    if(res.docx_url) links += ` <a href="${res.docx_url}" target="_blank"><button class="ghost">下载 Word 报告</button></a>`;
    if(res.xlsx_url) links += ` <a href="${res.xlsx_url}" target="_blank"><button class="ghost">下载结果 Excel</button></a>`;
    links += `<div class="sub" style="margin-top:10px">${esc(res.disclaimer || '')}</div>`;
    document.getElementById('resultLinks').innerHTML = links;
    st.textContent = '完成 ✓';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}
async function runEthMethod(){
  const btn = document.getElementById('btnEthMethod'), st = document.getElementById('emState');
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在生成方法与伦理章节…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const res = await postJSON('/api/ethnic-methods', {
      system: document.getElementById('emSystem').value,
      study_type: document.getElementById('emStudyType').value,
      lang: document.getElementById('emLang').value,
      title: document.getElementById('emTitle').value,
      data_sources: document.getElementById('emSources').value,
      software: document.getElementById('emSoftware').value,
      framework: document.getElementById('emFramework').value,
      translit: document.getElementById('emTranslit').value,
      vocab_version: document.getElementById('emVocab').value,
      stats: document.getElementById('emStats').value,
      tk_holders: document.getElementById('emTkHolders').value,
      tk_consent: document.getElementById('emTkConsent').value,
      benefit_sharing: document.getElementById('emBenefit').value,
      data_availability: document.getElementById('emData').value,
      ethics_no: document.getElementById('emEthics').value,
      ai_tools: document.getElementById('emAi').value,
      involves_human: document.getElementById('emHuman').checked
    });
    if(!res.ok){ document.getElementById('resultErr').textContent = res.error || '生成失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '民族药方法学与伦理章节 · ' + res.name;
    kpi(document.getElementById('kpis'), res.kpis);
    document.getElementById('reportFrame').src = res.md_url;
    document.getElementById('reportFrame').style.display = '';
    let links = `<a href="${res.md_url}" target="_blank"><button class="ghost">新窗口打开 / 下载 Markdown</button></a>`;
    if(res.gaps && res.gaps.length) links += `<div class="sub" style="margin-top:10px">待补 ${res.gaps.length} 项：${esc(res.gaps.join('；'))}</div>`;
    if(res.blocks && res.blocks.length) links += `<div class="sub" style="color:#c0392b;margin-top:6px">阻断 ${res.blocks.length} 项：${esc(res.blocks.join('；'))}</div>`;
    links += `<div class="sub" style="margin-top:10px">${esc(res.disclaimer || '')}</div>`;
    document.getElementById('resultLinks').innerHTML = links;
    st.textContent = res.blocks.length ? '已生成，但存在阻断项，暂不可投稿' : '完成 ✓';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}

let gmSchema = null;
async function loadMethodsSchema(){
  window.__gmLoaded = true;
  const dom = document.getElementById('gmDomain').value;
  const box = document.getElementById('gmFields');
  box.innerHTML = '<span class="sub"><span class="spin"></span>载入字段…</span>';
  try{
    const r = await fetch('/api/methods-schema?domain=' + encodeURIComponent(dom));
    const data = await r.json();
    gmSchema = data[dom] || null;
    if(!gmSchema){ box.innerHTML = '<span class="sub">字段定义载入失败</span>'; return; }
    let html = `<div class="sub" style="margin-bottom:8px">报告规范：${esc(gmSchema.reporting_cn)}</div>`;
    let curGroup = '';
    for(const f of gmSchema.fields){
      if(f.group !== curGroup){ curGroup = f.group; html += `<div class="sub" style="margin-top:10px;font-weight:600">${esc(curGroup)}</div>`; }
      html += `<div style="margin-top:8px"><label>${esc(f.cn)}</label>` +
              `<input data-gmkey="${esc(f.key)}" placeholder="${esc(f.hint || f.en)}"></div>`;
    }
    box.innerHTML = html;
  }catch(e){ box.innerHTML = '<span class="sub">字段定义载入失败：' + esc(String(e)) + '</span>'; }
}
async function runMethods(){
  const btn = document.getElementById('btnMethods'), st = document.getElementById('gmState');
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在生成方法与报告规范章节…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const values = {};
    document.querySelectorAll('#gmFields input[data-gmkey]').forEach(el => {
      if(el.value.trim()) values[el.getAttribute('data-gmkey')] = el.value.trim();
    });
    const res = await postJSON('/api/methods', {
      domain: document.getElementById('gmDomain').value,
      lang: document.getElementById('gmLang').value,
      title: document.getElementById('gmTitle').value,
      data_availability: document.getElementById('gmData').value,
      ai_tools: document.getElementById('gmAi').value,
      claim_dock: document.getElementById('gmClaimDock').checked,
      claim_wet: document.getElementById('gmClaimWet').checked,
      involves_human: document.getElementById('gmHuman').checked,
      is_animal: document.getElementById('gmAnimal').checked,
      values: values
    });
    if(!res.ok){ document.getElementById('resultErr').textContent = res.error || '生成失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '方法学与报告规范章节 · ' + res.name;
    kpi(document.getElementById('kpis'), res.kpis);
    document.getElementById('reportFrame').src = res.md_url;
    document.getElementById('reportFrame').style.display = '';
    let links = `<a href="${res.md_url}" target="_blank"><button class="ghost">新窗口打开 / 下载 Markdown</button></a>`;
    if(res.gaps && res.gaps.length) links += `<div class="sub" style="margin-top:10px">待补 ${res.gaps.length} 项：${esc(res.gaps.join('；'))}</div>`;
    if(res.gaps_optional && res.gaps_optional.length) links += `<div class="sub" style="margin-top:6px">可选待补 ${res.gaps_optional.length} 项：${esc(res.gaps_optional.join('；'))}</div>`;
    if(res.blocks && res.blocks.length) links += `<div class="sub" style="color:#c0392b;margin-top:6px">阻断 ${res.blocks.length} 项：${esc(res.blocks.join('；'))}</div>`;
    links += `<div class="sub" style="margin-top:10px">${esc(res.disclaimer || '')}</div>`;
    document.getElementById('resultLinks').innerHTML = links;
    st.textContent = (res.blocks && res.blocks.length) ? '已生成，但存在阻断项，暂不可投稿' : '完成 ✓';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}

function loadDemoRx(){
  document.getElementById('rxText').value = `formula_id,formula_name,herb
F01,四君子汤,人参
F01,四君子汤,白术
F01,四君子汤,茯苓
F01,四君子汤,甘草
F02,四物汤,熟地黄
F02,四物汤,当归
F02,四物汤,白芍
F02,四物汤,川芎
F03,归脾汤,人参
F03,归脾汤,黄芪
F03,归脾汤,当归
F03,归脾汤,酸枣仁
F03,归脾汤,远志
F04,酸枣仁汤,酸枣仁
F04,酸枣仁汤,甘草
F04,酸枣仁汤,知母
F04,酸枣仁汤,茯苓
F04,酸枣仁汤,川芎
F05,天王补心丹,人参
F05,天王补心丹,酸枣仁
F05,天王补心丹,远志
F05,天王补心丹,麦冬`;
}
async function runRX(){
  const btn = document.getElementById('btnRX'), st = document.getElementById('rxState');
  btn.disabled = true; st.innerHTML = '<span class="spin"></span>正在分析…';
  document.getElementById('resultErr').textContent = '';
  document.getElementById('resultCard').style.display = '';
  try{
    const res = await postJSON('/api/rx', {
      csv_text: document.getElementById('rxText').value,
      file_base64: rxFileB64,
      filename: rxFileName,
      normalize_processing: document.getElementById('rxNorm').checked,
      normalize_terms: document.getElementById('rxNormTerms').checked,
      liang_grams: document.getElementById('rxLiang').value ? +document.getElementById('rxLiang').value : null,
      min_support: +document.getElementById('rxSupport').value,
      min_confidence: +document.getElementById('rxConf').value,
      min_lift: +document.getElementById('rxLift').value,
      min_count: +document.getElementById('rxMinCount').value
    });
    if(!res.ok){ document.getElementById('resultErr').textContent = res.error || '运行失败'; btn.disabled=false; st.textContent=''; return; }
    document.getElementById('resultTitle').textContent = '处方分析结果 · ' + res.name;
    kpi(document.getElementById('kpis'), res.kpis);
    document.getElementById('reportFrame').src = res.report_url;
    document.getElementById('reportFrame').style.display = '';
    document.getElementById('resultLinks').innerHTML =
      `<a href="${res.report_url}" target="_blank"><button class="ghost">新窗口打开报告</button></a>`;
    st.textContent = '完成 ✓';
  }catch(e){ document.getElementById('resultErr').textContent = String(e); st.textContent=''; }
  btn.disabled = false;
}
</script>
</body></html>
"""


def _serve_file(path: Path, base: Path):
    """返回 (bytes, content_type) 或 None。禁止越界。"""
    try:
        p = path.resolve()
        base = base.resolve()
        if base not in p.parents and p != base:
            return None
        if not p.is_file():
            return None
        data = p.read_bytes()
        ext = p.suffix.lower()
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".svg": "image/svg+xml",
            ".pdf": "application/pdf",
            ".csv": "text/csv; charset=utf-8",
            ".json": "application/json; charset=utf-8",
            ".md": "text/markdown; charset=utf-8",
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        }.get(ext, "application/octet-stream")
        return data, ctype
    except Exception:
        return None


class Handler(BaseHTTPRequestHandler):
    server_version = "LingshuUI/1.0"

    def log_message(self, fmt, *args):  # 静音访问日志，保持终端清爽
        pass

    # ---------- helpers ----------
    def _send(self, code: int, body: bytes, ctype: str = "text/plain; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _read_json(self) -> dict:
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n) if n else b"{}"
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    # ---------- routes ----------
    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        if path in ("/", "/index.html"):
            self._send(200, _PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return

        if path == "/api/methods-schema":
            from . import methods as _M
            qs = parsed.query or ""
            dom = None
            for kv in qs.split("&"):
                if kv.startswith("domain="):
                    dom = kv.split("=", 1)[1] or None
            try:
                self._json(_M.schema(dom))
            except Exception as e:
                self._json({"error": f"{type(e).__name__}: {e}"}, code=400)
            return

        if path.startswith("/files/"):
            rel = path[len("/files/"):]
            got = _serve_file(OUT_ROOT / rel, OUT_ROOT)
            if got:
                self._send(200, got[0], got[1])
            else:
                self._send(404, b"not found")
            return

        self._send(404, b"not found")

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/np":
            self._handle_np(self._read_json())
        elif parsed.path == "/api/rx":
            self._handle_rx(self._read_json())
        elif parsed.path == "/api/flora":
            self._handle_flora(self._read_json())
        elif parsed.path == "/api/orig":
            self._handle_orig(self._read_json())
        elif parsed.path == "/api/clinic":
            self._handle_clinic(self._read_json())
        elif parsed.path == "/api/ethnic":
            self._handle_ethnic(self._read_json())
        elif parsed.path == "/api/refs":
            self._handle_refs(self._read_json())
        elif parsed.path == "/api/checkup":
            self._handle_checkup(self._read_json())
        elif parsed.path == "/api/papercheck":
            self._handle_papercheck(self._read_json())
        elif parsed.path == "/api/oa":
            self._handle_oa(self._read_json())
        elif parsed.path == "/api/methods":
            self._handle_methods(self._read_json())
        elif parsed.path == "/api/ethnic-methods":
            self._handle_ethnic_methods(self._read_json())
        elif parsed.path == "/api/heritage":
            self._handle_heritage(self._read_json())
        elif parsed.path == "/api/dock-analyze":
            self._handle_dock_analyze(self._read_json())
        else:
            self._send(404, b"not found")

    # ---------- api ----------
    def _handle_np(self, body: dict):
        from .datasets import load_pack
        from .pipeline import NPOptions, run_np

        try:
            pack_name = (body.get("pack") or "demo_huangqi_danshen").strip()
            raw_herbs = str(body.get("herbs", ""))
            for sep in ("，", "、", ";", "；"):
                raw_herbs = raw_herbs.replace(sep, ",")
            herbs = [h.strip() for h in raw_herbs.split(",") if h.strip()]
            disease = (body.get("disease") or "diabetic nephropathy").strip()
            name = f"np_{time.strftime('%Y%m%d_%H%M%S')}"
            out = OUT_ROOT / name
            OUT_ROOT.mkdir(parents=True, exist_ok=True)

            with _LOCK:
                pack = load_pack(pack_name)
                opt = NPOptions(
                    pack=pack,
                    herbs=herbs,
                    disease=disease,
                    out=out,
                    ob=float(body.get("ob", 30)),
                    dl=float(body.get("dl", 0.18)),
                    ppi_score=int(body.get("ppi_score", 400)),
                    hub_n=int(body.get("hub_n", 10)),
                    hub_method=str(body.get("hub_method", "mcc")),
                    fdr=float(body.get("fdr", 0.05)),
                    libraries=tuple(body.get("libraries") or ("GO_BP", "GO_CC", "GO_MF", "KEGG")),
                    drop_review=bool(body.get("drop_review", False)),
                    compare_review=bool(body.get("compare_review", False)),
                )
                res = run_np(opt)
            c = res["ctx"]["counts"]
            self._json(
                {
                    "ok": True,
                    "name": name,
                    "report_url": f"/files/{name}/report.html",
                    "kpis": [
                        ("活性成分", c["n_compounds"]),
                        ("成分靶点", c["n_target_genes"]),
                        ("疾病靶点", c["n_disease_targets"]),
                        ("共同靶点", c["n_shared"]),
                        ("PPI 边", c["n_ppi_edges"]),
                        ("显著 KEGG", c["n_kegg_sig"]),
                    ],
                }
            )
        except Exception as exc:
            self._json({"ok": False, "error": f"{type(exc).__name__}: {exc}"})

    def _handle_rx(self, body: dict):
        import base64 as _b64
        from .pipeline import run_rx

        try:
            csv_text = str(body.get("csv_text", "") or "")
            b64 = body.get("file_base64")
            filename = str(body.get("filename") or "input.csv")
            name = f"rx_{time.strftime('%Y%m%d_%H%M%S')}"
            out = OUT_ROOT / name
            out.mkdir(parents=True, exist_ok=True)
            if b64:
                raw = _b64.b64decode(b64.split(",")[-1])
                ext = Path(filename).suffix.lower()
                if ext not in (".csv", ".txt", ".xlsx", ".xls", ".xlsm"):
                    ext = ".csv"
                f = out / f"input{ext}"
                f.write_bytes(raw)
            elif csv_text.strip():
                f = out / "input.csv"
                f.write_text(csv_text, "utf-8")
            else:
                self._json({"ok": False, "error": "请上传文件或粘贴 CSV 文本"})
                return

            with _LOCK:
                res = run_rx(
                    input_path=f,
                    out=out,
                    min_support=float(body.get("min_support", 0.10)),
                    min_confidence=float(body.get("min_confidence", 0.60)),
                    min_lift=float(body.get("min_lift", 1.0)),
                    min_count=int(body.get("min_count", 3)),
                    normalize_processing=bool(body.get("normalize_processing", False)),
                    normalize_terms=bool(body.get("normalize_terms", False)),
                    liang_grams=(float(body["liang_grams"]) if body.get("liang_grams") not in (None, "", 0) else None),
                )
            c = res["counts"]
            self._json(
                {
                    "ok": True,
                    "name": name,
                    "report_url": f"/files/{name}/report.html",
                    "kpis": [
                        ("方剂", c["n_formulas"]),
                        ("药物", c["n_herbs"]),
                        ("关联规则", c["n_rules"]),
                        ("共现边", c["n_edges"]),
                        ("性味匹配药", c.get("n_attr_herbs", 0)),
                        ("类方簇", c.get("n_formula_clusters", 0)),
                    ],
                }
            )
        except Exception as exc:
            self._json({"ok": False, "error": f"{type(exc).__name__}: {exc}"})


    def _handle_orig(self, body: dict):
        import base64 as _b64
        from .orig import analyze_style, check_similarity, internal_duplicates, rewrite_text
        from .orig import score_text, suggestions_for
        from .orig.report import write_reports
        from .orig.text import read_doc_text

        try:
            b64 = body.get("file_base64")
            fname = str(body.get("filename") or "文稿.md")
            if not b64:
                self._json({"ok": False, "error": "请先选择待检文稿（.md / .txt / .docx）"})
                return
            stamp = time.strftime("%Y%m%d_%H%M%S")
            name = f"orig_{stamp}"
            out = OUT_ROOT / name
            out.mkdir(parents=True, exist_ok=True)
            ext = Path(fname).suffix.lower() or ".md"
            if ext not in (".md", ".markdown", ".txt", ".docx"):
                self._json({"ok": False, "error": f"暂不支持的文稿类型：{ext}（支持 .md / .txt / .docx）"})
                return
            sp = out / f"原稿{ext}"
            sp.write_bytes(_b64.b64decode(str(b64).split(",")[-1]))
            text, note = read_doc_text(sp)
            if not text.strip():
                self._json({"ok": False, "error": note or "文稿内容为空"})
                return

            corpus = []
            for i, item in enumerate(body.get("corpus") or []):
                cb = str(item.get("b64") or "")
                if not cb:
                    continue
                cn = Path(str(item.get("name") or f"语料{i + 1}.md")).name
                cpath = out / "语料" / cn
                cpath.parent.mkdir(parents=True, exist_ok=True)
                cpath.write_bytes(_b64.b64decode(cb.split(",")[-1]))
                ct, _ = read_doc_text(cpath)
                if ct.strip():
                    corpus.append({"name": cn, "text": ct})

            shingle = max(3, int(body.get("shingle") or 13))
            style = analyze_style(text)
            sim = check_similarity(text, corpus, shingle=shingle)
            dup = internal_duplicates(text)
            sugg = suggestions_for(style, sim, dup)
            rw = None
            after = None
            if body.get("rewrite"):
                rw = rewrite_text(text)
                after = score_text(rw["text"])
            files = write_reports(out, doc_name=fname, text=text, style=style, sim=sim, dup=dup,
                                  suggestions=sugg, rewrite=rw, after_style=after,
                                  command="lingshu ui → orig")
            rel = f"/files/{name}"
            kpis = [["风格风险分", f"{style['score']}（{style['band']}）"],
                    ["高风险段落", str(len(style.get("risky_paragraphs", [])))]]
            if sim.get("has_corpus"):
                kpis.append(["查重自查", f"{sim['match_ratio'] * 100:.2f}%"])
            else:
                kpis.append(["查重自查", "未提供语料"])
            if rw:
                kpis.append(["改写后风险分", f"{after['score']}（{after['band']}）"])
            self._json({
                "ok": True,
                "name": name,
                "kpis": kpis,
                "report_url": f"{rel}/{Path(files['html']).name}",
                "docx_url": f"{rel}/{Path(files['rewrite_docx']).name}" if files.get("rewrite_docx") else None,
                "md_url": f"{rel}/{Path(files['rewrite_md']).name}" if files.get("rewrite_md") else None,
                "disclaimer": style["disclaimer"],
            })
        except Exception as e:
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})

    def _handle_clinic(self, body: dict):
        import base64 as _b64
        from .tcm_clinic.pipeline import run_clinic
        from .tcm_clinic.report import save_all as clinic_save_all
        try:
            b64 = body.get("file_base64")
            fname = str(body.get("filename") or "病例.xlsx")
            if not b64:
                self._json({"ok": False, "error": "请先选择病例表（.xlsx / .csv / .json）"})
                return
            ext = Path(fname).suffix.lower() or ".xlsx"
            if ext not in (".xlsx", ".xls", ".csv", ".json"):
                self._json({"ok": False, "error": f"暂不支持的病例表类型：{ext}（支持 .xlsx / .xls / .csv / .json）"})
                return
            stamp = time.strftime("%Y%m%d_%H%M%S")
            name = f"clinic_{stamp}"
            out = OUT_ROOT / name
            out.mkdir(parents=True, exist_ok=True)
            sp = out / f"病例{ext}"
            sp.write_bytes(_b64.b64decode(str(b64).split(",")[-1]))
            mcid_raw = body.get("mcid")
            mcid = None
            if mcid_raw not in (None, ""):
                try:
                    mcid = float(mcid_raw)
                except (TypeError, ValueError):
                    self._json({"ok": False, "error": "MCID 需为数字，或留空"})
                    return
            run = run_clinic(sp, mcid=mcid, command="lingshu ui → clinic")
            files = clinic_save_all(run, out, command="lingshu ui → clinic")
            rel = f"/files/{name}"
            sa = run.get("syndrome_audit") or []
            full = sum(1 for a in sa if a.get("match_level") == "full_match")
            fm = [m.get("match_score") for m in (run.get("formula_match") or [])
                  if isinstance(m.get("match_score"), (int, float)) and not m.get("blocked")]
            ms = (run.get("outcome_audit") or {}).get("measures") or []
            sig = sum(1 for m in ms if m.get("statistical_significant"))
            cs = [str(m.get("clinical_significance", "")) for m in ms]
            kpis = [["病例数", str(run["contract"]["n_usable"])],
                    ["门禁阻断", str(len(run["contract"]["blocks"]))],
                    ["证候 full_match", f"{full}/{len(sa)}" if sa else "—"],
                    ["方证均分", f"{sum(fm) / len(fm):.2f}" if fm else "—"],
                    ["疗效显著指标", f"{sig}/{len(ms)}" if ms else "—"],
                    ["临床意义", "未评（无 MCID）" if cs and all(c == "not_assessable" for c in cs)
                     else ("—" if not cs else "见报告")]]
            self._json({"ok": True, "name": name, "kpis": kpis,
                        "report_url": f"{rel}/{Path(files['html']).name}",
                        "docx_url": f"{rel}/{Path(files['docx']).name}" if files.get("docx") else None,
                        "xlsx_url": f"{rel}/{Path(files['excel']).name}" if files.get("excel") else None,
                        "disclaimer": "确定性计算、无 AI 辨证；统计检验不等于临床有效，MCID 缺失一律 not_assessable。"})
        except Exception as e:
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})

    def _handle_ethnic(self, body: dict):
        import base64 as _b64
        from .ethnic_medicine.pipeline import run_ethnic
        from .ethnic_medicine.report import save_all as ethnic_save_all
        try:
            b64 = body.get("file_base64")
            fname = str(body.get("filename") or "民族医记录.xlsx")
            if not b64:
                self._json({"ok": False, "error": "请先选择民族医数据表（.xlsx / .csv / .json）"})
                return
            ext = Path(fname).suffix.lower() or ".xlsx"
            if ext not in (".xlsx", ".xls", ".csv", ".json"):
                self._json({"ok": False, "error": f"暂不支持的数据表类型：{ext}（支持 .xlsx / .xls / .csv / .json）"})
                return
            sysname = str(body.get("system") or "tibetan").lower()
            from .ethnic_medicine.vocab import SYSTEMS as _ETH_SYS
            if sysname not in _ETH_SYS:
                self._json({"ok": False, "error": f"不支持的体系：{sysname}（可选：{'/'.join(_ETH_SYS)}）"})
                return
            stamp = time.strftime("%Y%m%d_%H%M%S")
            name = f"ethnic_{stamp}"
            out = OUT_ROOT / name
            out.mkdir(parents=True, exist_ok=True)
            sp = out / f"民族医数据{ext}"
            sp.write_bytes(_b64.b64decode(str(b64).split(",")[-1]))
            run = run_ethnic(sp, sysname, cross_system=bool(body.get("cross_system")),
                             tcm_comparison=bool(body.get("tcm_comparison")))
            files = ethnic_save_all(run, out)
            rel = f"/files/{name}"
            c, sg, cm = run["contract"], run["subgraph"], run["cross_mapping"]
            kpis = [["记录数", str(c["n_records"])],
                    ["门禁阻断", str(c["n_blocks"])],
                    ["子图谱节点 / 边", f"{sg['n_nodes']} / {sg['n_edges']}"],
                    ["可用于下游映射", f"{cm['n_usable_for_downstream']} / {cm['n_mappings']}"],
                    ["未映射术语", str(len(cm["unmapped_terms"]))]]
            n_blocked_fa = sum(1 for fa in run.get("formula_analyses", [])
                               if fa.get("blocked") or (fa.get("tcm_comparison") or {}).get("blocked"))
            kpis.append(["方剂分析", f"{len(run.get('formula_analyses', []))} 条（阻断 {n_blocked_fa}）"])
            self._json({"ok": True, "name": name, "kpis": kpis,
                        "report_url": f"{rel}/{Path(files['html']).name}",
                        "docx_url": f"{rel}/{Path(files['docx']).name}" if files.get("docx") else None,
                        "xlsx_url": f"{rel}/{Path(files['xlsx']).name}" if files.get("xlsx") else None,
                        "disclaimer": "本模块为民族医药数据的事实登记、结构化与受控对比工具；映射不等于等价，所有输出需领域专家复核，不构成诊疗建议。"})
        except Exception as e:
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})

    def _handle_refs(self, body: dict):
        import base64 as _b64
        from .refs.pipeline import run_refs
        from .refs.report import save_all as refs_save_all
        try:
            b64 = body.get("file_base64")
            pasted = str(body.get("refs_text") or "").strip()
            fname = str(body.get("filename") or "")
            if not b64 and not pasted:
                self._json({"ok": False, "error": "请选择参考文献文件，或粘贴参考文献列表"})
                return
            stamp = time.strftime("%Y%m%d_%H%M%S")
            name = f"refs_{stamp}"
            out = OUT_ROOT / name
            out.mkdir(parents=True, exist_ok=True)
            if b64 and fname:
                ext = Path(fname).suffix.lower()
                if ext not in (".bib", ".ris", ".md", ".txt", ".docx", ".csv", ".xlsx"):
                    self._json({"ok": False, "error": f"暂不支持的参考文献文件类型：{ext}（支持 .bib/.ris/.md/.txt/.docx/.csv/.xlsx）"})
                    return
                sp = out / f"参考文献{ext}"
                sp.write_bytes(_b64.b64decode(str(b64).split(",")[-1]))
            else:
                sp = out / "参考文献.md"
                sp.write_text(pasted, encoding="utf-8")
            tp = None
            body_txt = str(body.get("body_text") or "").strip()
            if body_txt:
                tp = out / "正文.txt"
                tp.write_text(body_txt, encoding="utf-8")
            run = run_refs(sp, text_path=tp, offline=bool(body.get("offline")))
            files = refs_save_all(run, out)
            rel = f"/files/{name}"
            s, c = run["summary"], run["summary"]["counts"]
            kpis = [["总条数", str(s["n_refs"])],
                    ["已核实", str(c["verified"])],
                    ["疑似吻合（需复核）", str(c["probable"])],
                    ["需作者处理", str(s["needs_attention"])],
                    ["结构问题", str(s["n_structural_issues"])]]
            cc = run.get("citation_check")
            if cc:
                kpis.append(["文内引用差集", f"引而未列 {len(cc['cited_not_listed'])} / 列而未引 {len(cc['listed_not_cited'])}"])
            self._json({"ok": True, "name": name, "kpis": kpis,
                        "report_url": f"{rel}/{Path(files['html']).name}",
                        "docx_url": f"{rel}/{Path(files['docx']).name}" if files.get("docx") else None,
                        "xlsx_url": f"{rel}/{Path(files['xlsx']).name}" if files.get("xlsx") else None,
                        "disclaimer": "只核验、不补写、不生成文献；未检索到不等于不存在（中文文献请去 CNKI/万方/维普核对）；离线/网络失败标为未核验。"})
        except Exception as e:
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})

    def _handle_checkup(self, body: dict):
        from .checkup import run_checkup
        try:
            ms = Path(str(body.get("manuscript") or "").strip())
            if not str(ms) or str(ms) == "." or not ms.exists():
                self._json({"ok": False, "error": f"论文素材包目录不存在：{ms}"})
                return
            np_dir = str(body.get("np_dir") or "").strip() or None
            if np_dir and not Path(np_dir).exists():
                self._json({"ok": False, "error": f"np 结果目录不存在：{np_dir}"})
                return
            paper = str(body.get("paper") or "").strip() or None
            if paper and not Path(paper).exists():
                self._json({"ok": False, "error": f"草稿文件不存在：{paper}"})
                return
            name = f"checkup_{time.strftime('%Y%m%d_%H%M%S')}"
            out = OUT_ROOT / name
            res = run_checkup(ms, np_dir=np_dir, paper=paper, out_dir=out, papercheck=body.get("papercheck"))
            rel = f"/files/{name}"
            c = res["counts"]
            kpis = [["总检结论", res["verdict"]], ["等级", res["grade"]],
                    ["通过 / 警告 / 不通过", f"{c['PASS']} / {c['WARN']} / {c['FAIL']}"]]
            na = res.get("numbers_audit")
            if na:
                kpis.append(["数字溯源等级", f"{na['grade']}（可溯源率 {na['rate']:.1%}）"])
            pc = res.get("papercheck")
            if pc:
                kpis.append(["反向核查", f"{pc['grade']}（{pc['score']} 分，高 {pc['counts']['高']}）"])
            files = res.get("files") or {}
            self._json({"ok": bool(res["ok"]), "name": name, "verdict": res["verdict"], "grade": res["grade"],
                        "kpis": kpis,
                        "report_url": f"{rel}/{Path(files['html']).name}" if files.get("html") else f"{rel}/{Path(files['md']).name}",
                        "docx_url": f"{rel}/{Path(files['docx']).name}" if files.get("docx") else None,
                        "xlsx_url": f"{rel}/{Path(files['xlsx']).name}" if files.get("xlsx") else None,
                        "disclaimer": "总检只汇总已有核验结果，不修改素材包、不替代导师/审稿人；有阻断项（FAIL）必须处理后重新总检。"})
        except Exception as e:
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})

    def _handle_papercheck(self, body: dict):
        import base64 as _b64
        from .papercheck import run_papercheck
        try:
            b64 = body.get("file_base64")
            fname = str(body.get("filename") or "论文.md")
            if not b64:
                self._json({"ok": False, "error": "请先选择论文文件（.docx/.pdf/.md/.txt）"})
                return
            ext = Path(fname).suffix.lower()
            if ext not in (".docx", ".pdf", ".md", ".txt"):
                self._json({"ok": False, "error": f"暂不支持的论文格式：{ext}（支持 .docx/.pdf/.md/.txt）"})
                return
            name = f"papercheck_{time.strftime('%Y%m%d_%H%M%S')}"
            out = OUT_ROOT / name
            out.mkdir(parents=True, exist_ok=True)
            sp = out / f"论文{ext}"
            sp.write_bytes(_b64.b64decode(str(b64).split(",")[-1]))
            res = run_papercheck(sp, out_dir=out, docx=True)
            rel = f"/files/{name}"
            c = res["counts"]
            files = res.get("files") or {}
            kpis = [["综合评分", f"{res['score']} / 100"], ["等级", res["grade"]],
                    ["高 / 中 / 低", f"{c['高']} / {c['中']} / {c['低']}"],
                    ["字数 / 表格", f"{res['chars']} / {res['n_tables']}"]]
            self._json({"ok": True, "name": name, "grade": res["grade"], "score": res["score"],
                        "kpis": kpis,
                        "report_url": f"{rel}/{Path(files['html']).name}",
                        "docx_url": f"{rel}/{Path(files['docx']).name}" if files.get("docx") else None,
                        "csv_url": f"{rel}/{Path(files['csv']).name}" if files.get("csv") else None,
                        "disclaimer": "只做论文内部一致性复核，不接触原始数据、不直接定性造假；每条附算式与原文证据，最终以原始记录与导师/编辑部审核为准。PDF 仅文本级规则。"})
        except Exception as e:
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})

    def _handle_oa(self, body: dict):
        import base64 as _b64
        from .oa import run_oa
        try:
            b64 = body.get("file_base64")
            fname = str(body.get("filename") or "")
            dois = body.get("dois") or []
            if isinstance(dois, str):
                dois = [x.strip() for x in dois.replace("\n", " ").replace(",", " ").split() if x.strip()]
            dois = [str(x).strip() for x in dois if str(x).strip()]
            if not b64 and not dois:
                self._json({"ok": False, "error": "请选择参考文献文件，或输入至少一个 DOI"})
                return
            name = f"oa_{time.strftime('%Y%m%d_%H%M%S')}"
            out = OUT_ROOT / name
            out.mkdir(parents=True, exist_ok=True)
            rp = None
            if b64:
                ext = Path(fname).suffix.lower()
                if ext not in (".bib", ".ris", ".md", ".txt", ".csv"):
                    self._json({"ok": False, "error": f"暂不支持的参考文献文件类型：{ext}（支持 .bib/.ris/.md/.txt/.csv）"})
                    return
                rp = out / f"参考文献{ext}"
                rp.write_bytes(_b64.b64decode(str(b64).split(",")[-1]))
            res = run_oa(rp, dois=dois, out_dir=out)
            rel = f"/files/{name}"
            s = res["summary"]
            files = res.get("files") or {}
            kpis = [["文献数", str(s["n_refs"])], ["合法免费全文", str(s["n_oa"])],
                    ["未发现免费全文", str(s["n_closed"])], ["未匹配 / 失败", f"{s['n_not_matched']} / {s['n_error']}"]]
            self._json({"ok": True, "name": name, "kpis": kpis,
                        "report_url": f"{rel}/{Path(files['html']).name}",
                        "csv_url": f"{rel}/{Path(files['csv']).name}" if files.get("csv") else None,
                        "disclaimer": "只输出 OpenAlex / Europe PMC 公开返回的合法免费全文链接；不绕过付费墙、不下载或托管论文；查不到写「未发现免费全文」并给正规获取建议。"})
        except Exception as e:
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})

    def _handle_methods(self, body: dict):
        from . import methods as M
        try:
            dom = str(body.get("domain") or "np")
            if dom not in M.DOMAINS:
                self._json({"ok": False, "error": f"不支持的研究类型：{dom}（可选：{'/'.join(M.DOMAINS)}）"})
                return
            raw_vals = body.get("values") or {}
            vals = {str(k): str(v) for k, v in raw_vals.items() if str(v).strip()}
            req = M.MethodsRequest(domain=dom, lang=str(body.get("lang") or "both"),
                                   title=str(body.get("title") or ""), values=vals,
                                   claim_dock=bool(body.get("claim_dock")), claim_wet=bool(body.get("claim_wet")),
                                   involves_human=bool(body.get("involves_human")), is_animal=bool(body.get("is_animal")),
                                   data_availability=str(body.get("data_availability") or ""),
                                   ai_tools=str(body.get("ai_tools") or ""))
            out = M.build(req)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            name = f"methods_{dom}_{stamp}"
            d = OUT_ROOT / name
            d.mkdir(parents=True, exist_ok=True)
            paths = M.save(out, str(d))
            rel = f"/files/{name}"
            kpis = [["研究类型", dom], ["必填未填", str(len(out.gaps))], ["可选未填", str(len(out.gaps_optional))],
                    ["阻断项", str(len(out.blocks))], ["已填字段", str(len(vals))]]
            self._json({"ok": True, "name": name, "kpis": kpis, "gaps": out.gaps,
                        "gaps_optional": out.gaps_optional, "blocks": out.blocks,
                        "md_url": f"{rel}/{Path(paths['md']).name}",
                        "disclaimer": "本文件为结构性模板：数据库版本、阈值、检索词、批号、PDB ID 须由作者按实际填写；声明与证据不一致会被阻断。"})
        except Exception as e:
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})


    def _handle_ethnic_methods(self, body: dict):
        from .ethnic_medicine import methods as EM
        try:
            req = EM.MethodsRequest(
                system=str(body.get("system") or "tibetan"),
                study_type=str(body.get("study_type") or "network"),
                lang=str(body.get("lang") or "both"),
                study_title=str(body.get("title") or ""),
                data_sources=str(body.get("data_sources") or ""),
                software=str(body.get("software") or ""),
                framework_note=str(body.get("framework") or ""),
                translit_note=str(body.get("translit") or ""),
                vocab_version=str(body.get("vocab_version") or ""),
                stats=str(body.get("stats") or ""),
                ethics_no=str(body.get("ethics_no") or ""),
                involves_human=bool(body.get("involves_human")),
                tk_holders=str(body.get("tk_holders") or ""),
                tk_consent=str(body.get("tk_consent") or ""),
                benefit_sharing=str(body.get("benefit_sharing") or ""),
                data_availability=str(body.get("data_availability") or ""),
                ai_tools=str(body.get("ai_tools") or ""),
            )
            doc = EM.build(req)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            name = f"ethnic_methods_{stamp}"
            out = OUT_ROOT / name
            out.mkdir(parents=True, exist_ok=True)
            paths = EM.save(doc, str(out))
            rel = f"/files/{name}"
            kpis = [["体系", req.system], ["研究类型", req.study_type],
                    ["待填项", str(len(doc.gaps))], ["阻断项", str(len(doc.blocks))],
                    ["语言", req.lang]]
            self._json({"ok": True, "name": name, "kpis": kpis, "gaps": doc.gaps, "blocks": doc.blocks,
                        "md_url": f"{rel}/{Path(paths['md']).name}",
                        "disclaimer": "本文件为结构性模板：所有标准号、批件号、典籍卷章页码须由作者核实填写；涉人研究必须有伦理批号，传统知识必须有署名。"})
        except Exception as e:
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})


    def _handle_heritage(self, body: dict):
        import base64 as _b64
        from .heritage import run_heritage
        try:
            b64 = body.get("file_base64")
            fname = str(body.get("filename") or "文化资源登记表.xlsx")
            if not b64:
                self._json({"ok": False, "error": "请先选择文化资源登记表（.xlsx/.xls/.csv/.json）"})
                return
            ext = Path(fname).suffix.lower()
            if ext not in (".xlsx", ".xls", ".csv", ".json"):
                self._json({"ok": False, "error": f"不支持的登记表类型：{ext}（支持 .xlsx/.xls/.csv/.json）"})
                return
            name = f"heritage_{time.strftime('%Y%m%d_%H%M%S')}"
            out = OUT_ROOT / name
            out.mkdir(parents=True, exist_ok=True)
            rp = out / f"文化资源登记表{ext}"
            rp.write_bytes(_b64.b64decode(str(b64).split("|")[-1].split(",")[-1]))
            res = run_heritage(rp, out_dir=out)
            rel = f"/files/{name}"
            st, c, files = res["stats"], res["counts"], res.get("files") or {}
            kpis = [["登记条目", f"{st['n_total']}（真实 {st['n_real']}）"],
                    ["等级", res["grade"]],
                    ["阻断 / 警告 / 提示", f"{c['阻断']} / {c['警告']} / {c['提示']}"],
                    ["来源出处覆盖", f"{st['pct_source']}%"],
                    ["授权状态覆盖", f"{st['pct_auth']}%"],
                    ["保护措施覆盖", f"{st['pct_measures']}%"]]
            self._json({"ok": True, "name": name, "kpis": kpis,
                        "grade": res["grade"],
                        "report_url": f"{rel}/{Path(files['html']).name}",
                        "docx_url": f"{rel}/{Path(files['docx']).name}" if files.get("docx") else None,
                        "xlsx_url": f"{rel}/{Path(files['xlsx']).name}" if files.get("xlsx") else None,
                        "csv_url": f"{rel}/{Path(files['csv']).name}" if files.get("csv") else None,
                        "disclaimer": "只做登记缺口提示，不认定非遗/地理标志/道地药材等法定身份；未授权/待确认内容不要公开发布或商用。"})
        except Exception as e:
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})

    def _handle_flora(self, body: dict):
        import base64 as _b64
        from .flora import analyses as FA
        from .flora import report as FR
        from .flora.contract import read_samples

        try:
            st_key = str(body.get("study_type") or "general")
            b64 = body.get("file_base64")
            if not b64:
                self._json({"ok": False, "error": "请先选择样本表（csv/xlsx）"})
                return
            stamp = time.strftime("%Y%m%d_%H%M%S")
            name = f"flora_{st_key}_{stamp}"
            out = OUT_ROOT / name
            out.mkdir(parents=True, exist_ok=True)
            ext = Path(str(body.get("filename") or "samples.csv")).suffix.lower() or ".csv"
            sp = out / f"样本表{ext}"
            sp.write_bytes(_b64.b64decode(str(b64).split(",")[-1]))

            extras = {}
            for key in ("abundance", "genotype"):
                raw_b = body.get(f"{key}_base64")
                if raw_b:
                    e2 = Path(str(body.get(f"{key}_filename") or f"{key}.csv")).suffix.lower() or ".csv"
                    pf = out / f"{key}{e2}"
                    pf.write_bytes(_b64.b64decode(str(raw_b).split(",")[-1]))
                    extras[key] = read_samples(pf)

            df = read_samples(sp)
            run = FA.run_analysis(df, st_key, extras=extras,
                                  alpha=float(body.get("alpha") or 0.05),
                                  allow_synthetic=bool(body.get("allow_synthetic")))
            outs = FR.save_all(run, run.contract.df, out, title=f"{run.study_type.cn}分析报告",
                               inputs={"samples": f"{sp.name} sha256:{FA.sha256(sp)[:16]}"},
                               command="lingshu ui → flora")
            rel = f"/files/{name}"
            self._json({
                "ok": run.ok,
                "name": name,
                "study_type": run.study_type.key,
                "kpis": [["研究类型", run.study_type.cn],
                         ["样本数", str(run.contract.n_samples)],
                         ["统计表", str(len(run.tables))],
                         ["阻断项", str(len(run.contract.blocks))]],
                "issues": [i.as_dict() for i in run.contract.issues],
                "report_url": f"{rel}/{Path(outs['html']).name}",
                "docx_url": f"{rel}/{Path(outs['docx']).name}" if outs.get("docx") else None,
                "xlsx_url": f"{rel}/{Path(outs['excel']).name}" if outs.get("excel") else None,
            })
        except Exception as e:
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})

    def _handle_dock_analyze(self, body: dict):
        import html as _html
        import pandas as pd
        from .np.dock_results import analyze_docking

        try:
            ddir = str(body.get("dir", "") or "").strip().strip('"')
            if not ddir:
                self._json({"ok": False, "error": "请填写对接目录路径"})
                return
            name = f"dock_{time.strftime('%Y%m%d_%H%M%S')}"
            out = OUT_ROOT / name
            out.mkdir(parents=True, exist_ok=True)
            with _LOCK:
                res = analyze_docking(ddir, out_dir=out, make_figures=True)
            df = res["results"]
            cols = [c for c in ("gene", "compound", "cid", "best_affinity_kcal_mol", "n_poses",
                                "hbond_residues", "hydrophobic_residues", "status") if c in df.columns]
            rows_html = ""
            for _, r in df.iterrows():
                tds = "".join(f"<td>{_html.escape(str(r.get(c, '')))}</td>" for c in cols)
                rows_html += f"<tr>{tds}</tr>"
            imgs = ""
            heat = out / "affinity_heatmap.png"
            if heat.exists():
                imgs += "<h3>亲和力热图</h3><img src='affinity_heatmap.png' style='max-width:680px'>"
            for png in sorted((out / "interactions").glob("*.png")):
                imgs += f"<h3>{_html.escape(png.stem)}</h3><img src='interactions/{_html.escape(png.name)}' style='max-width:680px'>"
            page = (
                "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'><title>对接解析</title>"
                "<style>body{font-family:system-ui,'Noto Sans CJK SC',sans-serif;margin:20px;color:#222}"
                "table{border-collapse:collapse;font-size:13px}td,th{border:1px solid #ddd;padding:4px 8px}"
                "img{margin:8px 0;border:1px solid #eee}</style></head><body>"
                f"<h2>分子对接结果解析</h2><p>成功解析 {res['n_ok']}/{res['n_pairs']} 对；目录：{_html.escape(ddir)}</p>"
                f"<table><thead><tr>{''.join(f'<th>{c}</th>' for c in cols)}</tr></thead><tbody>{rows_html}</tbody></table>"
                f"{imgs}</body></html>"
            )
            (out / "report.html").write_text(page, "utf-8")
            ok = df[pd.notna(df.get("best_affinity_kcal_mol"))] if "best_affinity_kcal_mol" in df.columns else df.iloc[0:0]
            best = float(ok["best_affinity_kcal_mol"].min()) if len(ok) else None
            self._json({
                "ok": True,
                "name": name,
                "report_url": f"/files/{name}/report.html",
                "kpis": [("配对数", res["n_pairs"]), ("解析成功", res["n_ok"]),
                         ("最优结合能", f"{best:.2f}" if best is not None else "—")],
            })
        except Exception as exc:
            self._json({"ok": False, "error": f"{type(exc).__name__}: {exc}"})


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}"
    print(f"灵素 Lingshu 本地界面：{url}")
    print(f"输出目录：{OUT_ROOT}")
    print("按 Ctrl+C 退出")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已关闭")
    finally:
        httpd.server_close()