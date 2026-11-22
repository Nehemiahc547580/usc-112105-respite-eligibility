"""完整休息时段的计算。

规则（来自资料约定）：同一照护人在某一时刻能休息，当且仅当该时刻
他名下的每一项照护责任都有人接替；一次兑现的预约可以同时接替名单
列出的多名受照料人。只有所有同期责任都被接替的连续区间，才计入
完整休息分钟数。
"""


def complete_rest_minutes(duties, visits):
    """计算一个照护人在一个周期内的完整休息分钟数。

    duties: 可迭代的 (start_min, stop_min, beneficiary)，该照护人的各项责任。
    visits: 可迭代的 (start_min, stop_min, beneficiaries)，已兑现的替代时段，
            beneficiaries 是被接替的受照料人集合。

    返回 int：所有同期责任均被接替的分钟数。没有责任时返回 0。
    """
    duties = [(int(s), int(e), b) for s, e, b in duties if e > s]
    if not duties:
        return 0
    visits = [(int(s), int(e), frozenset(bs)) for s, e, bs in visits if e > s]
    points = sorted(
        {p for duty in duties for p in duty[:2]}
        | {p for visit in visits for p in visit[:2]}
    )
    total = 0
    for t0, t1 in zip(points, points[1:]):
        if t1 <= t0:
            continue
        active = [d for d in duties if d[0] <= t0 and d[1] >= t1]
        if not active:
            continue
        if all(_covered(beneficiary, t0, t1, visits) for _, _, beneficiary in active):
            total += t1 - t0
    return total


def _covered(beneficiary, t0, t1, visits):
    """该受照料人在 [t0, t1) 内是否被某一兑现时段完整接替。"""
    return any(
        s <= t0 and e >= t1 and beneficiary in replaces for s, e, replaces in visits
    )


def merge_blocks(duties):
    """把同一照护人同一时段类型内的责任按时间相交合并成覆盖块。

    一块内的责任互为同期责任，必须同时被接替才形成完整休息；
    返回 [(start, stop, [beneficiary, ...]), ...]，按开始时间排序。
    """
    ordered = sorted((int(s), int(e), b) for s, e, b in duties if e > s)
    blocks = []
    for start, stop, beneficiary in ordered:
        if blocks and start < blocks[-1][1]:
            last_start, last_stop, last_bens = blocks[-1]
            blocks[-1] = (
                last_start,
                max(last_stop, stop),
                last_bens + [beneficiary],
            )
        else:
            blocks.append((start, stop, [beneficiary]))
    return blocks
