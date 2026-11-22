"""把分析与试算结果写成政策组可读的报告与机器可核对的 JSON。"""

STATE_LABEL = {
    "observed": "已回访",
    "refused": "拒访",
    "pending": "未到随访期",
    "none": "无随访记录",
}

POLICY_LABEL = {"keep": "维持门槛", "lower": "下调门槛", "upper": "上调门槛"}


def _fmt(value, digits=1):
    if value is None:
        return "—"
    return f"{value:.{digits}f}"


def _ci(row, digits=1):
    return f"[{_fmt(row['ci_low'], digits)}, {_fmt(row['ci_high'], digits)}]"


def render_markdown(analysis, simulation, version):
    lines = []
    add = lines.append
    add("# 喘息服务门槛政策分析报告")
    add("")
    add(f"数据版本：`{version}`（改动任何输入都会改变此号，审核以此追溯）")
    add("")
    integrity = analysis["integrity"]
    add("## 1. 数据范围与口径")
    add("")
    add(f"- 申请 {integrity['n_applications']} 份，去重后照护人 {integrity['n_carers']} 人；"
        "休息结果按实际照护人去重。")
    add("- 门槛归属只用申请时锁定分；复议分不进入归属。"
        f"本数据有 {integrity['n_reviews']} 条复议，其中 "
        f"{integrity['review_flip_count']} 条若误用会改变归属——本报告未使用。")
    add("- 各季区分别估计后再合并，不把不同季区的原始分直接拼接。")
    add("- 分析人群为门槛窗宽内的全部申请照护人，不以获邀子样本替代；"
        "不直接比较获邀与未获邀者（原先的负担差异会算给项目），"
        "而用门槛两侧的断点对比。")
    states = "、".join(
        f"{STATE_LABEL.get(k, k)} {v}" for k, v in sorted(integrity["interview_states"].items())
    )
    add(f"- 六周随访状态：{states}；预约未兑现合计 {integrity['visits_missed_total']} 次。")
    add("")

    add("## 2. 门槛对获得服务机会与休息结果的估计")
    add("")
    add("| 范围 | 门槛 | 窗宽 | 窗内人数 | 获邀概率跳变 | 95% CI | 完整休息跳变(分钟) | 95% CI | 可记入扩容依据 |")
    add("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for s in analysis["scopes"]:
        if "first_stage" not in s:
            add(f"| {s['scope']} | {s['cutoff']} | — | — | 样本不足 | — | — | — | 否 |")
            continue
        add(
            f"| {s['scope']} | {s['cutoff']} | ±{s['bandwidth']} | {s['n_window']} "
            f"| {_fmt(s['first_stage']['tau'], 3)} | {_ci(s['first_stage'], 3)} "
            f"| {_fmt(s['reduced_form']['tau'])} | {_ci(s['reduced_form'])} "
            f"| {'是' if s['admissible'] else '否'} |"
        )
    add("")
    pooled = analysis["pooled"]
    if pooled["first_stage"]:
        add("可归因范围合并（逆方差加权，不拼接原始分）：")
        add(f"- 获邀概率跳变 {_fmt(pooled['first_stage']['tau'], 3)}，"
            f"95% CI {_ci(pooled['first_stage'], 3)}")
        add(f"- 完整休息跳变 {_fmt(pooled['rest_total']['tau'])} 分钟，"
            f"95% CI {_ci(pooled['rest_total'])}")
        add(f"- 其中服务兑现部分 {_fmt(pooled['rest_service']['tau'])} 分钟，"
            f"95% CI {_ci(pooled['rest_service'])}")
        add("")
    add("模糊断点 Wald 比（获邀对休息的影响，按范围）：")
    add("")
    add("| 范围 | Wald 估计(分钟) | 95% CI | 可归因 |")
    add("| --- | --- | --- | --- |")
    for s in analysis["scopes"]:
        if "wald" in s:
            add(f"| {s['scope']} | {_fmt(s['wald']['tau'])} | {_ci(s['wald'])} "
                f"| {'是' if s['admissible'] else '否'} |")
    add("")

    add("## 3. 有效性核查")
    add("")
    for s in analysis["scopes"]:
        add(f"### {s['scope']}（门槛 {s['cutoff']}）")
        add("")
        if "first_stage" not in s:
            add("- " + "；".join(s["reasons"]))
            add("")
            continue
        lo, hi = s["window"]
        add(f"- 可估计范围：锁定分 [{lo}, {hi}]，每侧至少 {s['min_side_size']} 人"
            f"（实际 {s['first_stage']['n_left']}/{s['first_stage']['n_right']}）。")
        if s["concurrent"]:
            for c in s["concurrent"]:
                add(f"- ⚠ 同期政策 {c['policy']} 在分数 {c['from_score']} 跳变"
                    f"（距门槛 {c['distance']}），本范围跳变不能全归给喘息服务。")
        else:
            add("- 窗内无其他同期政策在同一门槛跳变。")
        m = s["missing"]
        add(f"- 拒访 {len(m['refused'])} 人：{_names(m['refused'])}；"
            f"未到随访期 {len(m['pending'])} 人：{_names(m['pending'])}；"
            f"窗内预约未兑现 {m['missed_visits']} 次"
            f"（涉及获邀照护人 {len(m['offered_with_missed'])} 人）。")
        add("- 稳健性：" + "；".join(
            f"{r['kind']} τ={_fmt(r['tau'])}" for r in s["robustness"]
        ))
        if s["admissible"]:
            add("- 判定：估计可记入扩容依据。")
        else:
            add("- 判定：不可记入扩容依据——" + "；".join(s["reasons"]) + "。")
        add("")

    add("## 4. 可估计范围与未覆盖人群")
    add("")
    for s in analysis["scopes"]:
        if "window" in s:
            lo, hi = s["window"]
            add(f"- {s['scope']}：结论仅解释锁定分 [{lo}, {hi}] 内、门槛 "
                f"{s['cutoff']} 附近的家庭。")
    add("")
    add("以下对象没有证据覆盖，向外推广时需标明：")
    add("")
    add("- 各范围窗宽以外的家庭（分数远离门槛者）。")
    excluded = [s for s in analysis["scopes"] if not s.get("admissible")]
    for s in excluded:
        add(f"- {s['scope']} 全部家庭：{'；'.join(s.get('reasons', []))}。")
    add("- 拒访与未到随访期的照护人，其随访证实部分无法核实，"
        "已在上表分列；结论若依赖其访谈则不得记入扩容依据。")
    add("")

    add("## 5. 下季候选政策试算")
    add("")
    add("已签收承诺锁定、不参与再分配：")
    for item in simulation["locked_commitments"]:
        add(f"- {item['commitment']}：{item['carer']} / {item['beneficiary']} / "
            f"{item['slot']} {item['start']}-{item['stop']}")
    for carer, items in sorted(simulation["locked_households"].items()):
        add(f"- {carer} 已接下 {len(items)} 段照护，维持原户，不作二次分配。")
    unmatched = simulation.get("unmatched_commitments", [])
    if unmatched:
        add("- 以下签收时段未对应到登记的下季责任（仍占容量，不抵减需求）："
            + "、".join(i["commitment"] for i in unmatched))
    locked_unmet = simulation.get("locked_unmet", {})
    if locked_unmet:
        add("- 签收家庭仍缺的照护（核对待补）：")
        for carer, blocks in sorted(locked_unmet.items()):
            for b in blocks:
                add(f"  - {carer} {b['time_kind']} {b['start']}-{b['stop']}"
                    f"（{b['minutes']} 分钟）")
    add("")
    by_scope = {}
    for p in simulation["policies"]:
        by_scope.setdefault(p["scope"], []).append(p)
    for scope, policies in sorted(by_scope.items()):
        scope_analysis = next(
            (s for s in analysis["scopes"] if s["scope"] == scope), None
        )
        for p in policies:
            add(f"### {p['scope']} {POLICY_LABEL[p['policy']]}（门槛 {p['threshold']}）")
            add("")
            add(f"- 合格照护人 {p['n_eligible']} 人；新增 {len(p['newly_added'])} 人"
                f"{_names(p['newly_added'])}；移出 {len(p['newly_removed'])} 人"
                f"{_names(p['newly_removed'])}。")
            slots = "、".join(
                f"{name} 剩 {v['remaining_after']}/{v['total']}"
                for name, v in sorted(p["slots"].items())
            )
            add(f"- 试算后容量：{slots}。")
            if p["todos"]:
                minutes = sum(t["minutes"] for t in p["todos"])
                carers_n = len({t["carer"] for t in p["todos"]})
                add(f"- 下季待补 {len(p['todos'])} 段、{minutes} 分钟、涉及 {carers_n} 名照护人"
                    "（以照护人和可实际补齐的时间计）：")
                for t in p["todos"]:
                    add(f"  - {t['carer']} {t['time_kind']} {t['start']}-{t['stop']}"
                        f"（{t['minutes']} 分钟）：{t['reason']}")
            else:
                add("- 现有可用时段可覆盖全部合格人群，无待补缺口。")
            add(f"- 证据衔接：{p['evidence']['note']}。")
            if p["expected"]:
                e = p["expected"]
                add(f"- 预期休息变化：{e['minutes']} 分钟（{e['carers']} 人，{e['note']}）。")
            else:
                add("- 预期休息变化：无同范围证据，不记入预期收益，先收集随访。")
            add("")
        add(_decision_hint(scope, policies, scope_analysis))
        add("")
    add("## 6. 审核追溯")
    add("")
    add(f"- 数据版本：`{version}`")
    add("- 排除规则：复议分不用于归属；获邀子样本不替代原人群；"
        "不同季区原始分不拼接；签收承诺不参与再分配。")
    add("- 本报告由 `python3 -m respite report` 生成，重跑即可随资料更新。")
    add("")
    return "\n".join(lines)


def _names(items, limit=6):
    if not items:
        return "（无）"
    shown = "、".join(items[:limit])
    if len(items) > limit:
        shown += f" 等 {len(items)} 人"
    return f"（{shown}）"


def _decision_hint(scope, policies, scope_analysis):
    """主管每轮在维持、调档、保留一个季度补齐证据之间作决定。"""
    keep = next(p for p in policies if p["policy"] == "keep")
    lower = next(p for p in policies if p["policy"] == "lower")
    upper = next(p for p in policies if p["policy"] == "upper")
    lines = [f"**{scope} 决策提示**（维持 / 调档 / 保留一个季度补齐证据）："]
    if scope_analysis is None or not scope_analysis.get("admissible"):
        lines.append(
            "本范围门槛效应不可归因或证据不足，调档的预期影响没有同范围证据；"
            "有依据的做法是维持门槛并保留一个季度补齐证据"
            "（对窗内与新增候选人群继续随访）。"
        )
    else:
        blocked = len(lower["newly_added"]) - len(lower["newly_covered"])
        lines.append(
            f"下调门槛新增 {len(lower['newly_added'])} 人，其中 "
            f"{len(lower['newly_covered'])} 人可被现有时段覆盖且有同范围证据，"
            f"{blocked} 人受容量或时段限制；"
            f"上调门槛将移出 {len(upper['newly_removed'])} 人"
            f"（维持方案下 {len([c for c in upper['newly_removed'] if c in keep['covered_carers']])} 人正被覆盖）。"
        )
    return "\n".join(lines)


def build_json(analysis, simulation, version):
    """机器可核对的结果汇总，供审核与下季复盘。"""
    return {
        "data_version": version,
        "scopes": [dict(s) for s in analysis["scopes"]],
        "pooled": analysis["pooled"],
        "integrity": analysis["integrity"],
        "policies": simulation["policies"],
        "locked_commitments": simulation["locked_commitments"],
        "locked_unmet": simulation["locked_unmet"],
        "unmatched_commitments": simulation["unmatched_commitments"],
    }
