# 照护喘息名额政策

分数、需求、服务、随访与现有承诺均为合成，门槛只用于分析服务机会。

项目使用 Python 3.11.2 标准库。资料按来源表以 UTF-8 JSON Lines 保存，每行是一条记录。缺失值写作 `null`，其业务含义见资料约定。列名见 `data/manifest.json`，编号由各资料表原样保留。

[资料约定](docs/materials.md)说明各表的来源、时间及关联语义。从项目根目录可检查资料能否读取  

```sh
python3 inspect_inputs.py
python3 -m unittest discover -s tests -v
```

## 政策分析工具

`respite` 包把锁定评估、分区季门槛、例外裁决、预约兑现与六周随访
组织成可重复更新的断点分析与下季名额试算，方法约定见
[分析方法](docs/analysis.md)。

```sh
# 生成报告与机器可核对结果（outputs/report.md、outputs/results.json）
python3 -m respite report --data data --out outputs

# 核准一个候选政策并回写可兑现时段与继续核查人群
python3 -m respite approve --data data --out outputs --scope fall-east --policy lower
# --policy 可选 keep / lower / upper / reserve（保留一个季度补齐证据）
```

每份输出都带数据版本号；改动任何输入都会改变版本号，审核以此追溯。
