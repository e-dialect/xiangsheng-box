# C-3 平话字检索与空状态求音

2026-12-26，关联 #672。此增量的直接父提交为 `b3da813502d6ae865635b7bd66cc9fae21e651c7`。[分支 CI](https://github.com/e-dialect/xiangsheng-box/actions/runs/51915885157) 只覆盖该父提交。增量尚未推送。请勿将 [父分支的测量](LOW_COMPUTE_SEARCH_ACCEPTANCE.md) 用作此版本的性能验收。

## 取舍

审计本地 `b4808b18` 后逐项融合。原提交来自不同基线，包含原检索已实现的解析与补录路径。没有整体重放，也没有替换现有词库或修改存储键。

- 采用查询时的有调分隔符归一和 BUC 逆向候选，放入 `guantou/search_profiles/buc.py`。保留既有持久化 flat_spelling、plan_search、历史调值与书证。显式 BUC 和 ASCII 次级候选受莆仙方言子树限制。原生拼写优先于有歧义的平话字，保留跨口音整键边界、版本标记和塞尾保护。沿用 8 音节上限，每类 BUC 候选最多 16 个。查询串不进入新的全局缓存。
- 单字页允许用 guan、guan3 输入鼻化，并区分末尾 ng。接口回归覆盖多种分隔符、上下两种 Unicode 组合、带调鼻化、成音节鼻音及同键兄弟分支。dṳ̂ 对应 dy3，不能混同 du3。没有迁移或新依赖。
- 空状态沿用原按钮和独立录音页。普通文本或问说法时，带入最多 80 个 Unicode 码点的可编辑大意。音近、读音、混合拼写等线索留在词条查找框。已有目标词条、恢复的草稿和已填的大意优先，地区仍需投稿人确认。登录继续任务保留大意。没有把自由文本加入切换站点的 URL 白名单。
- 接入 AppShell 到 PlatformScroll 的恢复序号，覆盖同一滚动位置二次返回。历史快捷查找重置读音模式与跨口音筛选。站点默认范围或全部地区无关键词时加载热门词，保留其他显式筛选。

## 本地验收

- 隔离 SQLite 合成库。后端 49 项通过，256.234 秒。模块为 guantou.test_entry_search_modes、guantou.test_smart_phonetics、heritage.tests、guantou.tests_smart_search_triage.SmartSearchTests、guantou.test_reading_scope 和 guantou.tests_v2_evidence_search。去除重复解析及缓存后单独复验 BUC、兄弟分支、有调分隔符和单字鼻化 4 项通过，29.031 秒。
- Vitest 的 PlatformScroll、RecordingQuickFollow、RecordingCreateDraftReuse、SearchPage、SearchSoundLookup、SearchPreferredAccent、puxianBuc 和 authJourney 共 209 项通过，151.85 秒。改动的前端文件 ESLint 通过。
- Playwright 使用本地 H5、Chrome、390×844 和合成接口。首次运行将 Vite 的 API 地址设为 127.0.0.1:18227，模拟响应仍拦截 localhost:8000，三项超时后中止。将 VISUAL_REVIEW_API_ORIGIN 与 VITE_BACKEND_URL 对齐后用原超时复跑 smart-search.spec.js，6 项通过，1.5 分钟。覆盖浅深色证据、取消地区推断、短音上传确认与候选跳转、缺模型、可编辑大意和地区未确认。
- 另用前端真实转写函数配合合成掩码生成 4,850 组拼音和 BUC，后端逆向候选全部包含输入拼音。下方脚本只测可逆性。仓内测试掩码为小样，未取得指南所称 4,450 个站点音节的授权全集，不能验证全集覆盖率、真实频次或实际收录。未做真机、真实模型或公网数据库测试。

## 合成转写复测

在 backend/guantou 下用项目 Python 环境运行 manage.py shell，输入下列代码。仅使用仓内前端函数和合成掩码，不加载站点材料。

```python
from pathlib import Path
import json,subprocess
from guantou.search_profiles.buc import parse_buc_query
js=Path('../../frontend/src/utils/puxianBuc.js').read_text().replace("import materials from 'station-materials.json';","const materials={bucToneMasks:new Proxy({},{get:()=>'v'.repeat(15)})};").replace('export default toPuxianBuc;','').replace('export function','function')
js+="""
const out=[];
for(const o of initials)
for(const r of 'a or ae e oe o i y u ai ao ou ia ieo iu ua ue ui yo ya uai uoi uei iau ang orng eng oeng ong ing ieng ung uang yng yong ng ah orh eh eih oeh oh ih iah ieh uh uah uoh yh yoh'.split(' '))
for(const suffix of r.endsWith('h')||r.endsWith('ng')?['']:['','ⁿ'])
for(const t of (r.endsWith('h')?[6,7]:[1,2,3,4,5])){
 if(r==='ng' && o)continue;
 const s=o+r+suffix+t;
 if(syllable(s))out.push([s,syllable(s)]);
}
console.log(JSON.stringify(out));
"""
rows=json.loads(subprocess.check_output(["node","-e",js]))
bad=[(s,b) for s,b in rows if s not in (parse_buc_query(b) or {}).get("toned",())]
print("checked",len(rows),"failed",len(bad),bad[:12])
```
