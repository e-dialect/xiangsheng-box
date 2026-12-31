# 2026-12-27 检索延迟复核

**保留 Draft。** 原 [验收报告](LOW_COMPUTE_SEARCH_ACCEPTANCE.md) 的 290.502 ms 是带页面字段的 Django Client 请求，未包括浏览器。本次文本接口仍超过 25 ms，联想超过 10 ms。所有时间为毫秒，P95 取升序第 ⌈0.95n⌉ 项。保留慢请求，未按负载折算。使用相同的本机合成 SQLite 库副本、10,000 条词条及读音，不涉及真实语料。

## 分层定位

- 旧版 b3da8135 首次查“郎罢”时即使直接命中也会分词并构建全部倒排表，只为取得相邻概念。现在先读相同的公开一跳关系，第一次需要释义排名再建完整索引。首次“吃早饭”仍有建表停顿。不会在后台上传或预取。原版首次单独诊断中第一项 CPU 1453.367，混合墙钟 P95 217.401。
- 预建索引后用 execute_wrapper 测执行阶段，旧版“吃早饭”28 条 SQL 占 22.87 ms 进程 CPU，整次 CPU 181.6 ms。cProfile 指向 ORM 条件构造和嵌套 SQL 编译。时间不包含在 execute 中的取行、序列化等仍计入总时长。空例句、用字示例、义项概念关联表可跳过相应编译。只探测表是否为空，表有数据时仍做原有范围及发布复核。此合成库缺少这三类关联，不能外推到资料齐备的站点。
- ABBA 中 B 是先行试验，按关键词预探测示例。提交前改为只探测空表，防止通过耗时推断非公开词句并避免有命中时扫描两遍。保留两者数据。机器负载变化大，CPU 降低未稳定转为墙钟改善。

## 独立进程逐轮测量

每一行均用新进程先访问三次无关键词列表，再循环十个问题十次，未预建倒排表。用 H5 参数，返回条数每轮为 1、1、1、1、1、1、16、2、1、0。“有结果”和“零结果”按条数分组，含首次。重复输入可命中匿名缓存，未把重复次数直接认作缓存命中次数。

| 版本 | 一分钟负载 | 首查 | 第二查 | 100 次 P95 | CPU P95 | 后 90 次 P95 | 有结果 P95 | 零结果 P95 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 原版 A | 108.49 → 109.62 | 4596.193 | 484.166 | 485.223 | 215.277 | 25.372 | 485.223 | 631.175 |
| 试验 B | 109.62 → 134.49 | 915.287 | 6730.532 | 640.516 | 164.044 | 148.188 | 692.394 | 640.516 |
| 试验 B | 134.49 → 186.00 | 989.342 | 6916.5 | 438.722 | 156.009 | 27.782 | 536.869 | 281.114 |
| 原版 A | 186.00 → 181.04 | 3474.723 | 479.74 | 418.655 | 217.161 | 23.205 | 475.907 | 231.811 |
| 提交版 | 155.58 → 149.93 | 611.327 | 4013.348 | 404.929 | 141.014 | 13.337 | 456.775 | 258.257 |

## 原有 benchmark 口径

先构建索引，按原顺序测纯召回、标准请求、联想、重复组、H5 参数。首次接入 Django 依赖会计入进程 RSS。16 MB 按 16,000,000 字节保守比较，尚不能确认所有工况达标。

一分钟负载 149.93 → 127.21。文字与读音索引 RSS 增量 13,713,408 字节，含语音投影 16,592,896 字节，HTTP 完成后 37,298,176 字节。

| 100 次混合输入 | P50 | P95 | CPU P95 | 重复部分 P95 |
|---|---:|---:|---:|---:|
| core | 0.257 | 10.323 | 6.402 | 10.33 |
| entries | 7.765 | 168.272 | 124.427 | 14.22 |
| suggestions | 8.087 | 121.21 | 9.11 | 58.713 |
| entries_repeat | 6.631 | 41.731 | 8.94 | 41.731 |
| suggestions_repeat | 7.452 | 48.382 | 8.503 | 55.838 |
| h5_params | 7.745 | 426.624 | 149.972 | 19.452 |

相同脚本另用新进程，先预热三次普通列表再测。该组更接近日常 worker，不能替代冷进程。

一分钟负载 127.63 → 123.10。文字与读音索引 RSS 增量 6,361,088 字节，含语音投影 9,183,232 字节，HTTP 完成后 14,430,208 字节。

| 100 次混合输入 | P50 | P95 | CPU P95 | 重复部分 P95 |
|---|---:|---:|---:|---:|
| core | 0.218 | 11.487 | 6.023 | 10.676 |
| entries | 6.923 | 236.178 | 124.418 | 25.344 |
| suggestions | 6.799 | 92.101 | 8.626 | 18.831 |
| entries_repeat | 7.614 | 55.154 | 8.454 | 89.296 |
| suggestions_repeat | 7.489 | 109.896 | 8.237 | 119.194 |
| h5_params | 7.519 | 277.114 | 142.655 | 36.197 |

## Chrome 390×844

H5 开发构建，真实搜索页，Playwright 转发搜索请求至回环地址上的独立 Django，其余服务使用合成夹具。输入后留 170 ms 再按回车，该间隔不计入耗时。记录 keydown 至匹配关键词的 HTTP 响应结束、结果区不忙或空态出现后下一帧。包含测试桥接和帧调度开销，不能当作纯绘制耗时。HTTP 列为转发器另计的耗时。每组均验证 100 次条数。原先两次无停顿试跑在第 20、15 次遇到前一词结果或等不到当前词响应，未用作性能样本。该问题需要在 C-3 继续核查。

| 版本 | 一分钟负载 | HTTP P95 | 首查页面 | 页面 P50 | 页面 P95 | 后 90 次 P95 | 有结果 P95 | 零结果 P95 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 原版 | 131 → 133 | 375.95 | 3428.9 | 74.4 | 489 | 143 | 540.1 | 326.4 |
| 试验 B | 118 → 180 | 228.30 | 357.7 | 74.4 | 289.2 | 141.9 | 300.3 | 148.6 |

试验 B 的第二项页面 2825 ms。未声称提交版逐帧结果与试验版相同。后端 103 项通过，含隔离矩阵及模拟短音（100 次 200，P95 440，超出 350 ms）和无模型（100 次 503，P95 66.97）。提交版的例句、用字示例、分流与搜索模式另复核 41 项通过。原 H5 旅程 5 项通过。未测物理设备、真实模型或线上数据库。

## 复现

按原报告准备 Python 环境。在 backend/guantou 中使用全新临时 SQLite 路径，运行 migrate 后用 manage.py shell 调用 guantou.benchmark_search.seed(Dialect.objects.get(code="莆田", parent__code="莆仙"))。每次复制独立副本，设置 SQLITE_PATH 后使用 manage.py shell。仅可在合成库执行。示例如下，两行末尾的测量函数每个新进程只选一个，冷进程组去掉普通列表预热。

```python
from django.test.utils import setup_test_environment
from django.test import Client
from guantou.benchmark_search import benchmark, measure_h5
setup_test_environment()
client = Client()
for _ in range(3):
    assert client.get('/entries/', {'page_size':20}).status_code == 200
print(measure_h5(client))
# print(benchmark(client))
```

本机用 manage.py runserver 127.0.0.1:18226 --noreload --nothreading。前端 VITE_BACKEND_URL 与 VISUAL_REVIEW_API_ORIGIN 均设为 http://127.0.0.1:18226，E2E_BASE_URL 指向本地 H5。以下临时测量文件放入 frontend/tests/e2e/search-measure-local.spec.js，使用 Playwright 单 worker 运行。仅测量脚本设 360 秒上限，常规测试沿用原配置。

```js
import { test, expect } from '@playwright/test';
import { installVisualFixture, openVisualRoute } from './helpers/visualReviewFixture';

test('synthetic search timings', async ({page,request}) => {
  test.setTimeout(360000);
  await installVisualFixture(page, { persona: 'guest' });
  const times=new Map();
  await page.route(/\/entries\/\?/, async route => {
    const query = new URL(route.request().url()).search;
    const start = performance.now();
    const reply = await request.get('http://127.0.0.1:18226/entries/' + query, {timeout:60000});
    const ms = performance.now() - start;
    expect(reply.status()).toBe(200);
    times.set(query, {query,ms,count:(await reply.json()).count});
    await route.fulfill({response:reply});
  });
  await openVisualRoute(page,'/pages/search',{persona:'guest'});
  const input=page.getByRole('searchbox',{name:'写法、意思或读音'});
  const qs=['郎罢','吃早饭','害怕用莆田话怎么说？','读起来像阿巴的是什么字','骂人话 diao','锅底焦了粘住','a la','lorngba','郎罢什么意思','不存在的空查询'];
  await page.evaluate(()=>document.addEventListener('keydown',e=>{if(e.key==='Enter') window.enterTime=performance.now();},true));
  for(let i=0;i<100;i++) {
    await input.fill(qs[i%10]);
    await page.waitForTimeout(170);
    const response=page.waitForResponse(r=>{
      const url=new URL(r.url());
      return url.pathname.endsWith('/entries/') && (url.searchParams.get('raw_q')||url.searchParams.get('search'))===qs[i%10];
    },{timeout:15000});
    await input.press('Enter');
    const reply=await response;
    const api=times.get(new URL(reply.url()).search);
    await reply.finished();
    const wall=await page.evaluate(count=>new Promise(resolve=>{
      function frame(){
        if(document.querySelector(count?'[data-search-state="results"][aria-busy="false"]':'[data-search-state="empty"]')){
          requestAnimationFrame(()=>resolve(performance.now()-window.enterTime));
        } else requestAnimationFrame(frame);
      }
      requestAnimationFrame(frame);
    }),api.count);
    expect(api.count).toBe([1,1,1,1,1,1,16,2,1,0][i%10]);
    console.log('TIMING',JSON.stringify({...api,i,wall}));
  }
});
```

## 12 月 27 日晚，非空概念卡的单进程诊断

在 #883 的 1fb9f7a2 上定位到重复构造的相关子查询。原来先要求存在公开表达，再要求存在同时公开且符合本次筛选的表达。后一个条件已经包含前一个。把本次筛选关联到同一条公开表达后，其他调用方未传筛选时仍使用原有公开范围。另一个用于按写法匹配概念的子查询仍然独立。未新增缓存。

用合成 SQLite 副本和 Django Client，在事务内按 H5 参数请求莆仙站点的 `/entries/`，不复用匿名页面缓存。夹具见 `lexicon.test_source_examples.SourceExampleTests.test_search_card_requires_one_public_expression_matching_the_filters`。有实际索引例句、本地与异站书证及同概念草稿。一次进程内以旧、新、新、旧顺序测命中，负例各测旧、新。旧路径在同一进程按原代码对 `public_concepts(scope)` 再加 `Exists(links)`，新路径传 `eligible_entries`。各组完整 JSON 相等。正例一张卡，三个反例均为零张。

一分钟负载 5.54 → 5.42。通过 `connection.execute_wrapper` 观察含 exact_rank 的概念卡 SQL，命中时模板从 10,762 缩至 7,979 字节，表达关联表的 FROM 从 3 处变为 2 处，嵌套 EXISTS 从 17 处变为 12 处。这里统计 SQL 内部结构，不代表少发了五条数据库请求。

| 输入 | 路径 | 构造条件 CPU / 墙钟 ms | 完整请求 CPU / 墙钟 ms | 请求后进程 RSS 字节 |
|---|---|---:|---:|---:|
| 再试甲乙 | 旧 | 12.749 / 12.777 | 234.330 / 234.718 | 97,107,968 |
| 同上 | 新 | 7.275 / 7.293 | 218.047 / 218.660 | 98,799,616 |
| 同上 | 新 | 8.086 / 8.145 | 229.910 / 231.692 | 99,201,024 |
| 同上 | 旧 | 12.962 / 12.978 | 270.707 / 272.583 | 99,889,152 |
| 仅异站写法 | 旧 | 14.054 / 14.211 | 219.122 / 219.733 | 100,016,128 |
| 同上 | 新 | 6.953 / 6.966 | 206.202 / 206.703 | 100,253,696 |
| 仅无公开依据的草稿写法 | 旧 | 12.128 / 12.151 | 215.436 / 215.677 | 100,384,768 |
| 同上 | 新 | 6.890 / 6.899 | 202.369 / 202.582 | 100,777,984 |
| 撤回本地书源 | 旧 | 11.720 / 11.761 | 177.544 / 177.702 | 101,109,760 |
| 同上 | 新 | 6.946 / 6.964 | 133.913 / 134.018 | 101,216,256 |

构造条件只计从创建公开概念查询到附加筛选结束，执行与序列化计入完整请求。RSS 是同一进程的连续读数，不能推断新增常驻内存。6 项定向回归通过。此次没有重跑 100 次混合查询、联想、语音、浏览器或跨进程内存基准。不能从少量样本推断整体提速或通过门槛，仍保留 Draft。

## 12 月 27 日夜，字面命中后的首次释义召回

**保留 Draft。** 父分支基线 `ebaa6628d098a3121744ba52b7f043dc935de4c4`。只改变同一公开快照下的建图路径。第一次按写法命中已构建公开概念和近邻。随后第一次需要 BM25F 时，若仍是同一站点范围、同一 SQLite 修订，就在新索引里引用这四张只读映射。沿用原查询重新读取概念名和全部公开别名，保留归一化后重名的出现次数。未向旧图填充词项，也未保留第二份图或标签列表。事务、未知修订、修订变化均不复用。建索引中途若修订变化，丢弃混合结果再按完整路径重建。

### 两个请求的实测

独立进程使用同一份合成库的副本。仅先取一次普通列表初始化路由，确认两种索引均空。通过 Django Client 以 `X-Box-Station=pxm` 请求 `/entries/`，带 `search`、`include_concepts=1`、`include_writing_index=1`、`dialect_scope=subtree`、`page=1` 和 `page_size=20`。依次输入“郎罢”和“吃早饭”。一次直接命中 1 条，随后释义命中 9 条。无重复关键词或浏览器计时。

下表为进程 CPU / 墙钟毫秒。Intel Mac，Python 3.12.7，SQLite，PYTHONHASHSEED=0。一分钟负载原版 4.08 → 4.08，提交版 3.65 → 3.52。分项有包含关系，不相加。计时器包围原方法、两次有序分组推进和 reviewed 迭代，分词计数含 Counter 构造，add 含分词和倒排写入。计时钩子有额外开销。

| 阶段 | 原版 | 提交版 |
|---|---:|---:|
| 字面查询完整请求 | 234.271 / 234.754 | 247.557 / 247.987 |
| 其中首次 graph | 84.513 / 84.557 | 89.981 / 90.071 |
| 释义查询完整请求 | 555.730 / 556.480 | 478.874 / 480.045 |
| 其中 meanings 的 build | 403.354 / 403.716 | 327.725 / 328.119 |
| build 中再次调用 graph | 83.215 / 83.282 | 未调用，仍读取原标签 |
| reviewed 条目迭代 | 11.953 / 12.180 | 12.324 / 12.535 |
| 写法分组推进 | 27.062 / 27.552 | 26.009 / 26.371 |
| 义项分组推进 | 23.038 / 23.372 | 22.451 / 22.703 |
| add | 210.621 / 211.538 | 209.790 / 210.632 |
| 其中分词计数 | 55.226 / 56.382 | 53.407 / 54.377 |
| 释义请求 SQL execute，不含取行 | 30.834 / 30.947 | 28.593 / 28.812 |

原版第二次建图仅构造主题与关系查询就用去 13.737 和 31.826 ms 墙钟。写法与义项仍分别遍历 10,002 和 10,001 行，涵盖异站数据，只有 2,004 条文档进入索引。两项扫描合计耗时低于重复建图，只处理后者。释义请求因复核修订等因素，实际 SQL 执行次数从 44 增至 46。初步试验版释义墙钟 485.976 ms，补足事务保护后再测得表中值。

原版普通列表后 RSS 95,432,704 字节，两个请求后相对增加 3,465,216 和 6,447,104 字节。提交版起点 95,096,832，增量 2,924,544 和 6,729,728 字节。最终增量高出 282,624 字节，单次进程观测不能判定长期常驻差异。没有以此替代 100 次混合 P95、联想、语音、全站内存或真机验收。

### 合成数据与等价性

使用 guantou.benchmark_search.seed 的万条 SQLite 副本。保留前六条，其余 ID 非 5 倍数归闽南，10 的倍数归仙游，其他归莆田，读音同步。隐藏 10，15 改草稿，20 的义项改争议。加入 SourceExampleTests.setUp 的书证与转录和一条索引后撤回书源的记录。共 10,003 条，含 7,995 条异站词条，5 条索引例句。60 个概念各有一个公开别名，另有一个私有别名。按 ID 2、25 起每隔 20、26 起每隔 20 的顺序循环绑定概念，另绑定一条带书证的义项，共 1,000 条关联和一条公开语义近邻。合成输入库 SHA-256 为 `72113ecfeffd0b4508fc5b7c5c34de59acf64393ff2147e4a2d0d1848da60658`，重新生成时随机修订号和时间戳会变化。

新旧两次响应完整 JSON、文档 ID 顺序、四个字段长度、8,176 个词项的总数及 10 个查询的完整分数排序和一跳近邻序列逐字节相同。比对文件 SHA-256 为 `33680620ce2fc7120ddf117eccbc09a0671a133f6a2863799f3ced9ffd734390`。查询为“早点”“合成别称1”“隐匿别称”“早饭”“吃早饭”“再试甲乙”“待定孤证”“撤回孤义”“郎罢”“不在词库”。

首次诊断错误地断言“撤回孤义”应零命中。实际命中公开的 5285，释义含“撤”和“义”。保留该结果，另核实撤回记录 10003 不在索引，二元词项“撤回”未入表。复核 9 项定向测试通过，含 GraphReuseTests 的重名权重、回滚、跨站和建表前后撤回。中途撤回通过标签读完后注入数据库更新模拟，未进行多进程竞态压力测试。

### 12 月 31 日复测，录音关联与语音投影

在 9898bcfd 及本次修改上分别启动新进程。Intel Mac，Python 3.12.7、Django 6.1、SQLite，PYTHONHASHSEED=0。按 guantou.benchmark_search.seed 生成莆田 10,000 条合成记录，每次用同一文件的新副本。用 manage.py shell 调用 setup_test_environment() 后运行 benchmark(Client())，各组 100 次，未先访问普通列表。H5 参数通过 Django 测试客户端访问 /entries/，不计浏览器、网络和设备开销。一分钟负载分别为 6.44 和 19.14，不能把全部差异归因于补丁。

| 项目 | 原墙钟 / CPU P95 ms | 修改后墙钟 / CPU P95 ms |
|---|---:|---:|
| 核心匹配 | 3.938 / 3.939 | 4.321 / 4.277 |
| 词条 | 79.120 / 78.779 | 73.020 / 72.356 |
| 联想 | 6.909 / 6.259 | 6.347 / 6.145 |
| 词条重复 | 5.992 / 5.777 | 5.437 / 5.281 |
| 联想重复 | 5.715 / 5.433 | 7.035 / 6.411 |
| H5 参数 | 92.080 / 91.709 | 83.388 / 82.953 |

10 个 H5 查询命中数保持 1、1、1、1、1、1、16、2、1、0。空录音页先按用户可见的关联探测，省去两个复杂预取，保留问答和写法票数所需的空列表。有关联的页多一次探测，沿用原公开音频和写法核验。测试覆盖非本页关联、撤回、跨语言、问答及有证据结果。原型一度因缺少空列表导致问答返回 500，修正后完成整轮基准。

冷建路由与文字耗时 988.00 → 1196.99 ms，音系 197.79 → 249.03 ms。含语音投影 RSS 增量 18,124,800 → 15,167,488 字节，HTTP 完成后 38,424,576 → 34,283,520 字节。不能据单次索引增量推断常驻 worker 达标。

heritage.benchmark_voice 在 9,971 组、10,000 行夹具上用 tracemalloc 测得投影常驻 2,536,109 → 1,491,766 字节。保留有符号 64 位 ID，按范围筛选后仅保留前 256 组和组内前 256 项，维持原排序和返回前复核。模拟推理 POST P95 153.47 → 86.43 ms，均 100 次 200。无模型 P95 8.53 → 13.22 ms，均 100 次 503。未测真实模型、录音或手机。

定向测试 95 项通过。文字 25 ms、冷建 120 ms 仍超限，完整 HTTP 后进程增量超过 16 MB。保持 Draft，后续需继续分析非空页面 ORM、索引冷建和固定负载下的内存，另做真实设备验收。
