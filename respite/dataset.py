"""构造照护人层面的分析数据集。

关键口径：

- 一个照护人只占一行（去重）；其分数取各申请锁定分的最大值
  （score_max，主口径）与最小值（score_min，稳健性口径）。
- 门槛归属只用申请时锁定分；复议分不进入本数据集。
- 服务休息分钟按服务周汇总：照护责任按登记周向后续服务周沿用
  （资料中责任按周登记，随访期内的服务周共用同一登记模式）。
- 六周随访另证实的休息分钟只在 observed 时计入；refused（拒访）
  与 pending（未到随访期）不计入，并在报告中单列。
"""
import collections

# 随访状态去重优先级：任一申请回访成功即视为可核实
_INTERVIEW_RANK = {"observed": 3, "pending": 2, "refused": 1}


def service_weeks(tables):
    """随访期内有服务记录的相对周，按升序。"""
    return sorted({v["week"] for v in tables["visits"]})


def build_carer_table(tables):
    """返回以照护人为单位的记录列表，按 carer 排序。"""
    apps = tables["applications"]
    decisions = {d["application"]: d for d in tables["decisions"]}

    carers = {}
    for app in apps:
        row = carers.setdefault(
            app["carer"],
            {
                "carer": app["carer"],
                "season": app["season"],
                "district": app["district"],
                "applications": [],
                "scores": [],
                "availability": set(),
            },
        )
        row["applications"].append(app["application"])
        row["scores"].append(app["locked_score"])
        row["availability"].add(app["availability"])

    duties = collections.defaultdict(list)
    for duty in tables["care_intervals"]:
        duties[duty["carer"]].append(duty)

    fulfilled = collections.defaultdict(list)
    missed = collections.Counter()
    app_to_carer = {a["application"]: a["carer"] for a in apps}
    for visit in tables["visits"]:
        carer = app_to_carer[visit["application"]]
        if visit["state"] == "fulfilled":
            fulfilled[(carer, visit["week"])].append(
                (visit["start_min"], visit["stop_min"], visit["replaces"])
            )
        else:
            missed[carer] += 1

    interviews = collections.defaultdict(list)
    for record in tables["interviews"]:
        interviews[record["carer"]].append(record)

    weeks = service_weeks(tables)
    table = []
    for carer, row in sorted(carers.items()):
        rest_service = 0
        carer_duties = duties.get(carer, [])
        registered_weeks = sorted({d["week"] for d in carer_duties})
        for week in weeks:
            pattern = _duties_for_week(carer_duties, registered_weeks, week)
            rest_service += _week_rest(pattern, fulfilled.get((carer, week), []))

        state, minutes = _dedupe_interviews(interviews.get(carer, []))
        offered_apps = [
            a for a in row["applications"] if decisions[a]["offered"]
        ]
        table.append(
            {
                "carer": carer,
                "season": row["season"],
                "district": row["district"],
                "scope": f"{row['season']}-{row['district']}",
                "n_applications": len(row["applications"]),
                "score_max": max(row["scores"]),
                "score_min": min(row["scores"]),
                "availability": sorted(row["availability"]),
                "offered_any": bool(offered_apps),
                "n_offers": len(offered_apps),
                "offered_by_exception": any(
                    decisions[a]["basis"] == "written_exception"
                    for a in offered_apps
                ),
                "visits_missed": missed.get(carer, 0),
                "has_duties": bool(carer_duties),
                "rest_service_min": rest_service,
                "interview_state": state,
                "interview_min": minutes,
                "rest_total_min": (
                    rest_service + minutes if state == "observed" else None
                ),
            }
        )
    return table


def _duties_for_week(carer_duties, registered_weeks, week):
    """某服务周沿用的责任模式：取不晚于该周的最晚登记周。"""
    usable = [w for w in registered_weeks if w <= week]
    if not usable:
        return []
    chosen = max(usable)
    return [
        (d["start_min"], d["stop_min"], d["beneficiary"])
        for d in carer_duties
        if d["week"] == chosen
    ]


def _week_rest(duties, visits):
    from .rest import complete_rest_minutes

    return complete_rest_minutes(duties, visits)


def _dedupe_interviews(records):
    """同一照护人多条随访去重：observed > pending > refused。"""
    if not records:
        return "none", None
    best = max(records, key=lambda r: _INTERVIEW_RANK.get(r["state"], 0))
    if best["state"] != "observed":
        return best["state"], None
    minutes = max(
        r["other_rest_minutes"] for r in records if r["state"] == "observed"
    )
    return "observed", minutes


def review_flip_count(tables):
    """若误用复议分替代锁定分，会改变门槛归属的申请数（数据核查用）。"""
    cutoffs = {
        (c["season"], c["district"]): c["original"] for c in tables["cutoffs"]
    }
    apps = {a["application"]: a for a in tables["applications"]}
    flips = 0
    for review in tables["score_reviews"]:
        app = apps[review["application"]]
        cutoff = cutoffs[(app["season"], app["district"])]
        if (app["locked_score"] >= cutoff) != (review["score"] >= cutoff):
            flips += 1
    return flips
