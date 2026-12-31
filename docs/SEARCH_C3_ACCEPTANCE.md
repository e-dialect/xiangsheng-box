# C-3 平话字检索与空状态求音

2026-12-27，关联 #672。直接父分支为 [检索 Draft #883](https://github.com/e-dialect/xiangsheng-box/pull/883)，基于 1fb9f7a2。原本地提交 3bf4f98d 平移为 d6a031c8，range-diff 等价。只审查相对父分支的增量。父分支的性能与 CI 不代表 C-3。

## 取舍

审计本地 `b4808b18` 后逐项融合。原提交来自不同基线，包含原检索已实现的解析与补录路径。没有整体重放，也没有替换现有词库或修改存储键。

- 采用查询时的有调分隔符归一和 BUC 逆向候选，放入 `guantou/search_profiles/buc.py`。保留既有持久化 flat_spelling、plan_search、历史调值与书证。显式 BUC 和 ASCII 次级候选受莆仙方言子树限制。原生拼写优先于有歧义的平话字，保留跨口音整键边界、版本标记和塞尾保护。沿用 8 音节上限，每类 BUC 候选最多 16 个。查询串不进入新的全局缓存。
- 单字页允许用 guan、guan3 输入鼻化，并区分末尾 ng。接口回归覆盖多种分隔符、上下两种 Unicode 组合、带调鼻化、成音节鼻音及同键兄弟分支。dṳ̂ 对应 dy3，不能混同 du3。没有迁移或新依赖。
- 空状态沿用原按钮和独立录音页。普通文本或问说法时，带入最多 80 个 Unicode 码点的可编辑大意。音近、读音、混合拼写等线索留在词条查找框。已有目标词条、恢复的草稿和已填的大意优先，地区仍需投稿人确认。登录继续任务保留大意。没有把自由文本加入切换站点的 URL 白名单。
- 接入 AppShell 到 PlatformScroll 的恢复序号，覆盖同一滚动位置二次返回。历史快捷查找重置读音模式与跨口音筛选。站点默认范围或全部地区无关键词时加载热门词，保留其他显式筛选。

## 12 月 26 日原增量本地验收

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

## 12 月 27 日界面与回归复核

- 在读音模式查不到结果，可先去掉声调，或主动改用综合搜索。沿用当前输入和已选地区，清除只适用于读音模式的跨口音条件。不自动扩大地区，不改变求音草稿及地区确认。
- 确认输入时读取控件随事件传来的文本，避免快速回车仍沿用上一个词。兼容普通字符串和 TDesign 的 value。模拟 stale v-model 的单测和 390×844 的 Chrome 专项均通过。
- 在[父分支的回环测试](SEARCH_LATENCY_1227.md)基础上，另复制合成库，把唯一 dy1 对应的 plan_romanization、base_romanization 改为 dy3，plan_version 设为 pxm-plan-test。通过 H5 综合框键入 dṳ̂ 回车，真实 Django 返回并展示合成词“甲乙”。随后去掉 170 ms 输入间隔，10 个问题循环 10 次，100 次关键词与条数均匹配。总计 101 次查询。快速组页面 P95 526.8 ms，未与常规组混算。
- 前端 9 个单测文件 212 项通过，含草稿恢复、登录继续、地区偏好与跟录。使用 smart-search.spec.js 跑过 7 项模拟接口旅程，含新加的读音失配后切换、已选地区保持和去除跨口音条件。后端合成 SQLite 库 122 项、ESLint、build:h5:checked 和 build:mp-weixin:checked 通过，小程序检查 265 个 WXML 文件，未新增构建告警。合成转写再测 4,850 组，失败 0。
- 短音 0.4 秒合成 WAV，模拟推理 100 次 200，P95 440.41 ms，未过 350 ms。无模型 100 次 503，P95 87.53 ms。未运行真实 ONNX、真机或正式语料。

## C-3 时延与内存

**保持 Draft。** 以下单位均为 ms，条件同父分支 12 月 27 日脚本。每轮 100 次，结果条数 1、1、1、1、1、1、16、2、1、0。负载剧烈变化，不用不同轮次推断性能改变量。先预热普通列表的独立进程包含完整的首次索引构建耗时。

| 版本 | 一分钟负载 | 首查 | 第二查 | 100 次 P95 | CPU P95 | 后 90 次 P95 | 有结果 P95 | 零结果 P95 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| C-3 | 156.95 → 193.33 | 1097.021 | 7768.005 | 709.722 | 166.225 | 143.174 | 749.579 | 680.977 |

Chrome 真页面加本机 Django，使用未修改读音的标准夹具。负载 94 → 198，HTTP P95 594.15。回车到可见首查 525.7，第二查 5833.7，整体 P50 75.3、P95 674.4，90 次重复 P95 141.3，有结果 P95 791.6，零结果 P95 303.6。后端门槛仍按服务端原口径核验。

### 原 benchmark 顺序，未预热普通页面

一分钟负载 193.33 → 182.56。文字与读音索引 RSS 增量 13,619,200 字节，含语音投影 16,510,976 字节，HTTP 完成后 37,138,432 字节。

| 100 次混合输入 | P50 | P95 | CPU P95 | 重复部分 P95 |
|---|---:|---:|---:|---:|
| core | 0.322 | 14.806 | 6.235 | 19.425 |
| entries | 8.555 | 282.895 | 127.421 | 39.885 |
| suggestions | 6.896 | 25.877 | 8.702 | 20.737 |
| entries_repeat | 7.897 | 33.942 | 8.585 | 34.436 |
| suggestions_repeat | 7.101 | 15.864 | 8.457 | 16.51 |
| h5_params | 9.416 | 181.334 | 139.756 | 38.842 |

### 独立进程，先预热三次普通列表再跑 benchmark

一分钟负载 182.56 → 164.48。文字与读音索引 RSS 增量 7,118,848 字节，含语音投影 9,805,824 字节，HTTP 完成后 15,179,776 字节。

| 100 次混合输入 | P50 | P95 | CPU P95 | 重复部分 P95 |
|---|---:|---:|---:|---:|
| core | 0.279 | 22.802 | 7.043 | 18.889 |
| entries | 7.126 | 233.861 | 123.331 | 31.853 |
| suggestions | 8.064 | 132.189 | 10.767 | 71.229 |
| entries_repeat | 7.479 | 64.794 | 8.262 | 64.794 |
| suggestions_repeat | 7.761 | 74.094 | 8.181 | 74.094 |
| h5_params | 7.89 | 315.221 | 142.84 | 17.367 |

预热后完整请求进程增量低于 16 MB，未预热时包含首次加载的依赖并超过预算。仅在合成库测量，无法认定全站 worker 已过线。纯召回不能替代接口耗时。下一步需在固定主机负载下复查非空例句及概念关联、ORM 编译和卡片序列化成本，不能删减公开范围检查或用预热命中时间替代完整的混合查询。

### 12 月 31 日平话字多候选与叠加回归

以 259d9598 和父分支检索优化合成的代码树为对照。对每个有调候选执行同一组 6 层分隔符替换，会把相同计算重复最多 16 次。按原生和次级候选分别使用 IN，保留音调回退、优先级、莆仙子树和整键限制。未改存储拼音、索引或访问策略。

沿用父分支 10,000 条 SQLite 合成库。另取新副本，依次将前 5 条读音的方案和 flat_spelling 设为 dy3 o1 o1 o1 o1、dy3 ou1 ou1 ou1 ou1、dy3、du3、ou1 o1 ou1 o1。Django Client 访问 /entries/，pxm 站点，mode=sound，其余参数同 benchmark_search.measure_h5。每次清空本进程的匿名页缓存。先通过 connection.execute_wrapper 统计一次请求全部 SQL 中的 REPLACE 调用表达式数，再串行 10 次取中位数。下表时间单位为毫秒，一分钟负载 13.73 → 9.57。

| 输入 | 表达式数 | 墙钟中位数 | 进程 CPU 中位数 | 命中 ID 顺序 |
|---|---:|---:|---:|---|
| dṳ̂ o o o o | 576 → 36 | 634.06 → 223.01 | 626.22 → 215.24 | 2、1 |
| o o o o | 576 → 72 | 571.35 → 181.28 | 562.53 → 178.06 | 5 |
| dṳ̂ | 36 → 36 | 130.71 → 124.14 | 130.10 → 123.27 | 3 |

命中 ID 和 plan 标记逐次一致。另测 16 个候选中首末两个、不同分隔符、错调回退、异地方言同键不混入和 ASCII 次级命中。以上为合成样本，不能推断真实音节覆盖或真机速度。

用未改写的万条库另跑 benchmark(Client())，每项 100 次，未预热普通列表。原 head 和叠加修改后负载 60.44 → 8.66，不能将时差全归因于改动。H5 参数墙钟 / CPU P95 从 219.905 / 128.032 降至 82.595 / 82.187 ms，10 个命中数不变。修改后普通词条 69.248 / 68.864 ms，联想 7.610 / 6.937 ms，H5 重复部分墙钟 P95 为 6.297 ms。路由与文字冷建 1048.91 ms，音系 249.93 ms，含语音投影增量 16,277,504 字节，HTTP 后 36,417,536 字节。文字、冷建和内存门槛仍未满足。保持 Draft，等待父分支、性能及真实端验收。

### 多候选异腔整键复测

在父分支 df79a29d 代码树的叠加版上，固定其余代码和数据，交替运行原异腔条件与新条件，键生成和排序不变。多个候选共用一次整键 IN，只有包含竖线的记录需要逐一判断首、中、尾边界。单候选保留原比较。首次试验将单键也改成 IN 和分隔符检查，dṳ̂ 中位墙钟一度达到 153.13 ms，已舍弃该路径。

每组同一 Django 进程，每个实现清空页缓存后各跑 10 次。原万条合成库前 5 行沿用上节，分三种异腔字段分布。混合组另外把第 5 至 9 条分别设成单独整键、首键、中键、尾键和仅有局部重叠的字符串，随后 5,000 行设单键、2,500 行设多键。密集组从第 10 行起全部多键。每次都将完整响应的 SHA-256 与原条件对照，180 次一致。

| 异腔字段 | dṳ̂ o o o o 墙钟中位 ms | 进程 CPU 中位 ms | o o o o 墙钟中位 ms | dṳ̂ 墙钟中位 ms |
|---|---:|---:|---:|---:|
| 空 | 191.71 → 163.30 | 190.71 → 162.45 | 172.13 → 172.23 | 120.41 → 120.57 |
| 混合 | 202.61 → 179.00 | 201.68 → 175.06 | 169.62 → 168.79 | 123.86 → 127.88 |
| 密集 | 204.59 → 195.87 | 203.93 → 195.33 | 168.89 → 170.59 | 129.85 → 129.74 |

显式多候选收益随多键比例上升而缩小。ASCII 和单键没有稳定收益。另有回归覆盖非莆仙同键、仅部分重叠与空值。

同步父分支 6fa1de89 后按上节新进程协议复测，三个输入中位墙钟依次为 161.06、157.83 和 111.67 ms，CPU 为 160.21、157.00 和 111.00 ms。显式多候选请求 SQL 次数由 30 增至 32。使用未修改的万条库另跑各 100 次，H5 参数 P95 墙钟 / CPU 为 74.208 / 72.226 ms，词条为 58.393 / 58.112 ms，联想为 9.418 / 7.914 ms。路由与文字冷建 1038.24 ms，音系 214.90 ms。含语音投影 RSS 增量 16,830,464 字节，HTTP 后 35,074,048 字节。没有达到整体门槛，也未实测真机和授权全量样本。

叠加后定向后端回归 123 项通过，含平话字、异腔整键、写法与书证、读音范围、语音候选与撤回。
