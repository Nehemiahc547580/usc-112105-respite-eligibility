"""命令行入口：分析、试算、核准回写。

用法：
    python3 -m respite report  --data data --out outputs
    python3 -m respite approve --data data --out outputs --scope fall-east --policy lower
"""
import argparse
import datetime
import json
import sys
from pathlib import Path

from . import analysis as analysis_mod
from . import io, report, simulate


def _load(args):
    tables = io.read_tables(args.data)
    version = io.data_version(args.data)
    return tables, version


def _run_pipeline(tables):
    analysis = analysis_mod.analyze_all(tables)
    simulation = simulate.simulate_all(tables, analysis)
    return analysis, simulation


def cmd_report(args):
    tables, version = _load(args)
    analysis, simulation = _run_pipeline(tables)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    markdown = report.render_markdown(analysis, simulation, version)
    (out / "report.md").write_text(markdown, encoding="utf-8")
    payload = report.build_json(analysis, simulation, version)
    (out / "results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"已写出 {out/'report.md'} 与 {out/'results.json'}（数据版本 {version}）")
    inadmissible = [s["scope"] for s in analysis["scopes"] if not s.get("admissible")]
    if inadmissible:
        print("注意：以下范围不可记入扩容依据：" + "、".join(inadmissible))


def cmd_approve(args):
    tables, version = _load(args)
    analysis, simulation = _run_pipeline(tables)
    scope_analysis = next(
        (s for s in analysis["scopes"] if s["scope"] == args.scope), None
    )
    if scope_analysis is None:
        raise SystemExit(f"没有范围 {args.scope} 的分析结果")

    if args.policy == "reserve":
        # 保留一个季度补齐证据：维持门槛，随访对象扩展到候选政策会影响的人群
        chosen = _find_policy(simulation, args.scope, "keep")
        lower = _find_policy(simulation, args.scope, "lower")
        upper = _find_policy(simulation, args.scope, "upper")
        verify = set(scope_analysis.get("missing", {}).get("refused", []))
        verify.update(scope_analysis.get("missing", {}).get("pending", []))
        verify.update(lower["newly_added"])
        verify.update(upper["newly_removed"])
        if not scope_analysis.get("admissible"):
            verify.update(scope_analysis.get("window_carers", []))
        record = _decision_record(
            args, chosen, simulation, version,
            threshold=scope_analysis["cutoff"],
            evidence_usable=bool(scope_analysis.get("admissible")),
            evidence_note="保留一个季度补齐证据：维持门槛，"
            "对随访未核实与候选政策影响人群继续核查",
            verify=verify,
        )
    else:
        chosen = _find_policy(simulation, args.scope, args.policy)
        verify = set()
        if "missing" in scope_analysis:
            verify.update(scope_analysis["missing"]["refused"])
            verify.update(scope_analysis["missing"]["pending"])
        if not chosen["evidence"]["usable"]:
            verify.update(chosen["newly_added"])
            verify.update(chosen["newly_removed"])
        record = _decision_record(
            args, chosen, simulation, version,
            threshold=chosen["threshold"],
            evidence_usable=chosen["evidence"]["usable"],
            evidence_note=chosen["evidence"]["note"],
            verify=verify,
        )

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"decision-{args.scope}-{args.policy}.json"
    path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"已回写 {path}：可兑现时段 {len(record['realizable_slots'])} 段，"
          f"继续核查 {len(record['continue_verification'])} 人")
    if not record["evidence_usable"]:
        print("警告：该政策影响人群缺少同范围证据，相关人群已列入继续核查")


def _find_policy(simulation, scope, policy):
    matches = [
        p
        for p in simulation["policies"]
        if p["scope"] == scope and p["policy"] == policy
    ]
    if not matches:
        raise SystemExit(f"没有范围 {scope} 的 {policy} 试算，请先运行 report")
    return matches[0]


def _decision_record(args, chosen, simulation, version, *, threshold,
                     evidence_usable, evidence_note, verify):
    return {
        "decision": {
            "scope": args.scope,
            "policy": args.policy,
            "threshold": threshold,
            "decided_on": datetime.date.today().isoformat(),
            "data_version": version,
        },
        "evidence_usable": evidence_usable,
        "evidence_note": evidence_note,
        "realizable_slots": [
            {
                "carer": a["carer"],
                "slot": a["slot"],
                "time_kind": a["time_kind"],
                "start": a["start"],
                "stop": a["stop"],
                "minutes": a["minutes"],
            }
            for a in chosen["assigned"]
        ],
        "unfilled": chosen["todos"],
        "continue_verification": sorted(verify),
        "locked_commitments": simulation["locked_commitments"],
        "note": "留待下一季复盘时核对当初的判断；签收承诺未参与再分配。",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="respite", description="喘息服务门槛政策分析与下季试算"
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", default="data", help="资料目录")
    common.add_argument("--out", default="outputs", help="输出目录")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("report", parents=[common], help="生成分析报告与试算（默认）")
    approve = sub.add_parser("approve", parents=[common], help="核准一个候选政策并回写")
    approve.add_argument("--scope", required=True, help="范围，如 fall-east")
    approve.add_argument(
        "--policy",
        required=True,
        choices=("keep", "lower", "upper", "reserve"),
        help="候选政策；reserve 表示保留一个季度补齐证据",
    )
    args = parser.parse_args(argv)
    if not hasattr(args, "data"):
        args.data, args.out = "data", "outputs"
    if args.command == "approve":
        cmd_approve(args)
    else:
        cmd_report(args)


if __name__ == "__main__":
    main(sys.argv[1:])
