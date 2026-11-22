"""下季名额试算：候选门槛、容量、旧承诺与证据衔接。

规则：

- 已签收承诺（next_commitments）锁定：占住容量、不参与再分配；
  任何候选政策都不得把已接下的时段二次分配。
- 签收记录用于核对家庭还缺哪项照护：只有与下季责任同照护人、
  同受照料人、同时段类型且连续重叠达到期望分钟的承诺，才抵减需求。
- 替代时间要落在家庭可接受时段内，并覆盖全部同期责任才算兑现：
  同一照护人同一时段类型内相交的责任合并为一块，一块需一个名额。
- 名额分配按负担分从高到低（同分按编号），模拟不挪动已有预约。
"""
from .rest import merge_blocks


def carer_scores(tables):
    """每个照护人的锁定分（取各申请最大值）与可接受时段。"""
    scores, availability = {}, {}
    for app in tables["applications"]:
        scores[app["carer"]] = max(
            app["locked_score"], scores.get(app["carer"], app["locked_score"])
        )
        availability.setdefault(app["carer"], set()).add(app["availability"])
    return scores, availability


def _commitment_coverage(tables):
    """已签收承诺按 (carer, beneficiary, time_kind) 归组，附带时间区间。"""
    slots = {s["slot"]: s for s in tables["capacity"]}
    coverage = {}
    locked = []
    for c in tables["next_commitments"]:
        if c["state"] != "signed":
            continue
        slot = slots[c["slot"]]
        key = (c["carer"], c["beneficiary"], slot["time_kind"])
        coverage.setdefault(key, []).append((c["start"], c["stop"]))
        locked.append(
            {
                "commitment": c["commitment"],
                "carer": c["carer"],
                "beneficiary": c["beneficiary"],
                "slot": c["slot"],
                "time_kind": slot["time_kind"],
                "start": c["start"],
                "stop": c["stop"],
            }
        )
    return coverage, locked


def remaining_blocks(tables):
    """每个照护人尚未被旧承诺覆盖的责任块，按时段类型分组。

    同时返回签收承诺清单及每条承诺是否对应到登记责任（核对用）。
    """
    coverage, locked = _commitment_coverage(tables)
    duties = tables["next_duties"]
    by_carer = {}
    for duty in duties:
        by_carer.setdefault(duty["carer"], []).append(duty)
    result = {}
    for carer, carer_duties in by_carer.items():
        kinds = {}
        for duty in carer_duties:
            key = (carer, duty["beneficiary"], duty["time_kind"])
            if _duty_covered(duty, coverage.get(key, [])):
                continue
            kinds.setdefault((duty["district"], duty["time_kind"]), []).append(
                (duty["start"], duty["stop"], duty["beneficiary"])
            )
        blocks = []
        for (district, time_kind), items in kinds.items():
            for start, stop, beneficiaries in merge_blocks(items):
                blocks.append(
                    {
                        "carer": carer,
                        "district": district,
                        "time_kind": time_kind,
                        "start": start,
                        "stop": stop,
                        "minutes": stop - start,
                        "beneficiaries": sorted(beneficiaries),
                    }
                )
        result[carer] = blocks
    return result, locked


def _duty_covered(duty, intervals):
    """承诺区间与责任连续重叠达到期望分钟即抵减该项责任。"""
    return any(
        min(stop, duty["stop"]) - max(start, duty["start"]) >= duty["desired_minutes"]
        for start, stop in intervals
    )


def _mark_matched_commitments(tables, locked):
    """核对每条签收承诺是否对应到登记责任（用于找出家庭还缺哪项）。"""
    slots = {s["slot"]: s for s in tables["capacity"]}
    for item in locked:
        item["matches_duty"] = False
        for duty in tables["next_duties"]:
            if duty["carer"] != item["carer"]:
                continue
            slot = slots[item["slot"]]
            if duty["beneficiary"] != item["beneficiary"]:
                continue
            if duty["time_kind"] != slot["time_kind"]:
                continue
            overlap = min(item["stop"], duty["stop"]) - max(item["start"], duty["start"])
            if overlap >= duty["desired_minutes"]:
                item["matches_duty"] = True
                break
    return locked


def simulate_scope(scope_row, policy, tables, blocks_by_carer, analysis_scope, keep_cover):
    """对一个范围试算一个候选门槛。policy ∈ keep/lower/upper。"""
    scores, availability = carer_scores(tables)
    threshold = {
        "keep": scope_row["original"],
        "lower": scope_row["lower"],
        "upper": scope_row["upper"],
    }[policy]
    original = scope_row["original"]

    scoped_carers = sorted(
        c for c in blocks_by_carer if _carer_scope(c, tables) == scope_row["scope"]
    )
    eligible = {
        c for c in scoped_carers if scores.get(c, float("-inf")) >= threshold
    }
    eligible_original = {
        c for c in scoped_carers if scores.get(c, float("-inf")) >= original
    }
    newly_added = sorted(eligible - eligible_original)
    newly_removed = sorted(eligible_original - eligible)

    slots = {
        s["slot"]: dict(s, remaining=s["total"] - s["already_promised"])
        for s in tables["capacity"]
    }
    district_slot = {}
    for s in slots.values():
        district_slot[(s["district"], s["time_kind"])] = s

    assigned, todos = [], []
    order = sorted(eligible, key=lambda c: (-scores.get(c, 0), c))
    for carer in order:
        for block in blocks_by_carer.get(carer, []):
            slot = district_slot.get((block["district"], block["time_kind"]))
            if block["time_kind"] not in availability.get(carer, set()):
                todos.append({**block, "reason": "不在家庭可接受时段"})
                continue
            if slot is None or slot["remaining"] <= 0:
                todos.append({**block, "reason": "容量不足"})
                continue
            slot["remaining"] -= 1
            assigned.append({**block, "slot": slot["slot"], "score": scores[carer]})

    covered_carers = _fully_covered(eligible, blocks_by_carer, assigned, todos)

    # 证据衔接：受影响分数段是否落在可估计范围内且该范围证据可用
    if policy == "lower":
        affected = (scope_row["lower"], original - 1)
    elif policy == "upper":
        affected = (original, scope_row["upper"] - 1)
    else:
        affected = None
    evidence = _evidence_link(analysis_scope, affected)

    newly_covered = sorted(c for c in newly_added if c in covered_carers)
    expected = None
    if policy == "keep":
        expected = {"carers": 0, "minutes": 0, "note": "维持门槛，人群不变"}
    elif evidence["usable"]:
        per_carer = analysis_scope["reduced_form"]["tau"]
        if policy == "lower":
            n = len(newly_covered)
        else:
            # 上调：只计在维持方案下确实被覆盖、将被移出的人群
            n = -len([c for c in newly_removed if c in keep_cover])
        expected = {
            "carers": n,
            "minutes": round(per_carer * n, 1),
            "note": "按该范围断点估计的门槛效应外推到受影响人群",
        }

    return {
        "scope": scope_row["scope"],
        "policy": policy,
        "threshold": threshold,
        "n_eligible": len(eligible),
        "newly_added": newly_added,
        "newly_removed": newly_removed,
        "assigned": assigned,
        "todos": todos,
        "covered_carers": sorted(covered_carers),
        "slots": {
            name: {
                "total": s["total"],
                "already_promised": s["already_promised"],
                "remaining_after": s["remaining"],
            }
            for name, s in slots.items()
            if s["district"] == scope_row["district"]
        },
        "newly_covered": newly_covered,
        "expected": expected,
        "evidence": evidence,
    }


def _fully_covered(eligible, blocks_by_carer, assigned, todos):
    """全部剩余责任块都被覆盖的合格照护人。"""
    assigned_blocks = {(a["carer"], a["time_kind"], a["start"], a["stop"]) for a in assigned}
    todo_blocks = {(t["carer"], t["time_kind"], t["start"], t["stop"]) for t in todos}
    covered = set()
    for carer in eligible:
        blocks = blocks_by_carer.get(carer, [])
        if all(
            (carer, b["time_kind"], b["start"], b["stop"]) in assigned_blocks
            for b in blocks
        ) and not any(
            (carer, b["time_kind"], b["start"], b["stop"]) in todo_blocks
            for b in blocks
        ):
            covered.add(carer)
    return covered


def _carer_scope(carer, tables):
    for app in tables["applications"]:
        if app["carer"] == carer:
            return f"{app['season']}-{app['district']}"
    return None


def _evidence_link(analysis_scope, affected):
    """候选政策影响的人群是否有同范围证据支撑。"""
    if analysis_scope is None or not analysis_scope.get("admissible"):
        return {
            "usable": False,
            "note": "该范围门槛效应不可归因或证据不足，只能先收集随访",
        }
    if affected is None:
        return {"usable": True, "note": "维持门槛，无新增人群"}
    lo, hi = analysis_scope["window"]
    if affected[0] >= lo and affected[1] <= hi:
        return {
            "usable": True,
            "note": f"受影响分数段 [{affected[0]}, {affected[1]}] 在可估计范围 [{lo}, {hi}] 内",
        }
    return {
        "usable": False,
        "note": f"受影响分数段 [{affected[0]}, {affected[1]}] 超出可估计范围 [{lo}, {hi}]，只能先收集随访",
    }


def simulate_all(tables, analysis):
    """对所有有下季需求的范围，试算 keep/lower/upper 三个候选政策。"""
    blocks_by_carer, locked = remaining_blocks(tables)
    locked = _mark_matched_commitments(tables, locked)
    scopes_with_duties = sorted(
        {_carer_scope(c, tables) for c in blocks_by_carer} - {None}
    )
    cutoffs = {c["scope"]: c for c in tables["cutoffs"]}
    analysis_by_scope = {s["scope"]: s for s in analysis["scopes"]}
    policies = []
    for scope in scopes_with_duties:
        row = cutoffs[scope]
        keep = simulate_scope(
            row, "keep", tables, blocks_by_carer, analysis_by_scope.get(scope), set()
        )
        policies.append(keep)
        keep_cover = set(keep["covered_carers"])
        for policy in ("lower", "upper"):
            policies.append(
                simulate_scope(
                    row,
                    policy,
                    tables,
                    blocks_by_carer,
                    analysis_by_scope.get(scope),
                    keep_cover,
                )
            )
    locked_by_carer = {}
    for item in locked:
        locked_by_carer.setdefault(item["carer"], []).append(item)
    # 签收家庭仍缺的照护（核对：签收记录用于找出家庭还缺哪项）
    locked_unmet = {
        carer: blocks_by_carer.get(carer, [])
        for carer in locked_by_carer
        if blocks_by_carer.get(carer)
    }
    return {
        "policies": policies,
        "locked_commitments": locked,
        "locked_households": {
            carer: items
            for carer, items in locked_by_carer.items()
            if len(items) >= 2
        },
        "locked_unmet": locked_unmet,
        "unmatched_commitments": [
            item for item in locked if not item["matches_duty"]
        ],
    }
