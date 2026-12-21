# 合成词库离线检索实验

使用 Node.js 22 或更新版本，在仓库根目录执行以下命令。生成的 `demo.html` 可直接从本地磁盘打开，支持键盘查词、沿直接关联切换词条和返回上一个词。

```sh
demo_dir=$(mktemp -d)
node offline_foundry/lexicon.mjs build "$demo_dir/bundle" --features
node offline_foundry/lexicon.mjs query "$demo_dir/bundle" '夜间照明'
node offline_foundry/lexicon.mjs query "$demo_dir/bundle" '星灯盏'
node offline_foundry/lexicon.mjs demo "$demo_dir/demo.html"
node --test offline_foundry/lexicon.test.mjs
```

- 词面完全相同时优先返回该词面的条目。其他查询按 BM25F 排序。词面权重 3，释义权重 1，两字段分别按平均长度归一化。汉字支持单字查询和无空格双字组，其他文字按字母或数字词项检索。
- 每个关联包含一跳来源词条 ID 和合成关系类型。查询「星灯盏」直接关联「托灯盘」，切换到「托灯盘」后才会看到「拢物盒」。夹具边不表示同义关系。
- 省略 `--features` 可生成纯词项检索包。可选的 INT8 文件按词条保存八个固定关键词是否出现，点积只调整词项分数相同的直接结果。页面中的开关可以切换这一步。该实验使用手工关键词特征。
- 包含清单、gzip 词条关系和可选 INT8 文件。构建器只导出仓库自带夹具中合成、已审核、允许公开的行及其关系。CLI 和浏览器检查本地文件长度与摘要，并限制解压尺寸。生成目录和演示文件必须尚未存在。

支持 Web Crypto 与 DecompressionStream 的浏览器可以离线打开演示。页面仅呈现临时检索建议，禁用网络连接，无应用写入功能。验证范围限于合成夹具与本机浏览器。真实语料的授权与撤回、检索评测、语义或声学模型，以及 H5 和微信产品接入均待验证。
