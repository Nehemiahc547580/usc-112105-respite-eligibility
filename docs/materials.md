# 照护喘息名额政策资料约定

分数、需求、服务、随访与现有承诺均为合成，门槛只用于分析服务机会。

## applications

原始锁定分、申请日、照料人与受照料人、能用时段。多个申请可能属于同一照料人。

字段 `application`, `district`, `season`, `beneficiary`, `carer`, `applied_on`, `locked_score`, `availability`。

## decisions

offered 表示实际获邀，由书面例外或一般资格取得。门槛归属按申请时分数回查。

字段 `decision`, `application`, `offered`, `basis`, `made_on`。

## score_reviews

复议仅对起日后的排队状态有效，不修改原锁定分。

字段 `review`, `application`, `score`, `effective`。

## care_intervals

week 为申请后的服务相对周。只有同一照料人的所有照料责任的重叠区间都有人接替，才形成可连续休息时间。

字段 `duty`, `carer`, `beneficiary`, `week`, `start_min`, `stop_min`。

## visits

实际预约及兑现，missed 表示未曾替代。同一兑现时段可涵盖多个由名单列出的受照料人。

字段 `visit`, `application`, `week`, `state`, `start_min`, `stop_min`, `replaces`。

## interviews

六周回访另证实的休息分钟数，不与服务兑现时段重复。observed 时才有效，pending 在资料日尚未收齐，refused 是拒访。

字段 `interview`, `application`, `carer`, `state`, `other_rest_minutes`, `due_on`。

## cutoffs

原门槛与候选门槛，分数等于门槛时在合格侧。比较最少样本按门槛每侧适用。

字段 `scope`, `season`, `district`, `original`, `lower`, `upper`, `min_side_size`。

## other_changes

同一政策区、季与分数处另一个同期政策发生变化。该范围不能把全部跳变归给喘息服务。

字段 `change`, `season`, `district`, `from_score`, `policy`。

## capacity

下季候选时段分区和可用数量。旧承诺先占据相应时段。

字段 `slot`, `district`, `time_kind`, `total`, `already_promised`。

## next_duties

下季家庭申请编号关联到观察期照护人。按区及服务时段的每份照护责任登记，desired_minutes 是该申请期望的连续分钟。

字段 `request`, `carer`, `beneficiary`, `district`, `time_kind`, `start`, `stop`, `desired_minutes`。

## next_commitments

已签收的家庭时段与当期申请号。只有覆盖照护人在该时段的全部受照护人时才形成完整休息。未承诺部分可参与试算。

字段 `commitment`, `carer`, `beneficiary`, `slot`, `start`, `stop`, `state`。
