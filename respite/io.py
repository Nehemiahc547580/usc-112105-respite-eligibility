"""读取资料表并给出数据版本号。

数据版本用于审核追溯：任何一份报告、试算或核准记录都带有它，
改动任何一行输入都会改变版本号。
"""
import hashlib
import json
from pathlib import Path

REQUIRED_TABLES = (
    "applications",
    "decisions",
    "score_reviews",
    "care_intervals",
    "visits",
    "interviews",
    "cutoffs",
    "other_changes",
    "capacity",
    "next_duties",
    "next_commitments",
)


def read_tables(directory):
    """按 manifest 登记的字段读入全部表，字段不符即报错。"""
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    missing = [name for name in REQUIRED_TABLES if name not in manifest]
    if missing:
        raise ValueError(f"manifest 缺少表：{', '.join(missing)}")
    tables = {}
    for name, columns in manifest.items():
        records = []
        with (directory / f"{name}.jsonl").open(encoding="utf-8") as stream:
            for number, line in enumerate(stream, 1):
                record = json.loads(line)
                if not isinstance(record, dict) or record.keys() != set(columns):
                    raise ValueError(f"{name} 第 {number} 行的字段与登记格式不符")
                records.append(record)
        tables[name] = records
    return tables


def data_version(directory):
    """对全部输入文件内容计算摘要，作为数据版本号。"""
    directory = Path(directory)
    digest = hashlib.sha256()
    for path in sorted(directory.glob("*.json*")):
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()[:16]
