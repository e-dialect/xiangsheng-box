# 莆仙资料的离线核对

遇到旧词条、录音或标音不一致，先区分原始记录、书面标音与读者页面上的归组。这里提供核对和转换工具，正式写库另走[分站迁移流程](../../../docs/stations/pxm/migration.md)。

- [audit_legacy_entries.py](audit_legacy_entries.py) 只读打开旧库。先用 `--help` 核对输入与输出选项。报告中的重复和分义线索供复核，不能据此改动原始资料。报告可能含原文和标识，请保存在仓库外。
- [romanization.py](romanization.py) 处理声韵调、转写和模糊候选。排查一个读音时分开比对逐字音与实际连读 IPA。同音候选不证明同义，转写结果不取代经过核实的真实口音。
- [旧脚本](legacy/)依赖各自的表头和文件布局。新材料先检查[输入契约](../README.md)，用[虚构样本](../tests/test_puxian_romanization.py)复现转换，再核对授权范围。
- 需要比较方言点时看[调查样本整理](../derive_hinghwa_phonology.py)和[口音推读规则](../derive_puxian_rules.py)。读者实际看到的标签、来源和可播放条件见[读音显示](../../../docs/platform/reading.md)。
