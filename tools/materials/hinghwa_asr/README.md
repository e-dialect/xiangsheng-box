# 短语音识别工具

这里处理已获相应用途授权的离线语音。[数据准备](prepare.py)、[模型训练](train.py)、[导出](export.py)和[评测](evaluate.py)可分别排查。各脚本的命令参数以源码及其 `--help` 为准。运行前参照[外部输入说明](../README.md)检查材料和模型。

- **输入被排除或划分有误**　查 `prepare.py` 选择的语料类型、分组与留出设置。声学特征仍按受控资料处理，原音、特征和检查点都放在公开仓库之外。
- **开发集效果与导出后不同**　先查 `train.py` 使用的特征与选取权重的依据，再看 `export.py` 内的编码器、词元顺序和 CPU 推理核对。保留评测集独立性。
- **音素接近但没找到预期的字**　`evaluate.py` 使用无调音素目标，检索以同音组计。核对口音范围和候选读音，不能把组命中解释为唯一识字或声调正确。

站点只在相应[能力](../../../backend/guantou/lexicon/capabilities.py)和模型可用时调用[听音检索](../../../backend/guantou/heritage/phone_search.py)。发布前还要核对[模型装载与资料权限](../../../backend/guantou/PUBLIC_MATERIALS.md)。
