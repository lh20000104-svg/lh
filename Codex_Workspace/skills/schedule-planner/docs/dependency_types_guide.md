# 施工进度计划 — 四种依赖关系使用指南

> 基于 PMBOK、Primavera 最佳实践、Borine/CCM 项目实测分析
> 2026-05-08

## 一、四种依赖的定义

| 类型 | 全称 | 公式 | 记忆口诀 |
|------|------|------|---------|
| **FS** | Finish-to-Start | 前序完成 → 后序开始 | "你做完了我才开工" |
| **SS** | Start-to-Start | 前序开始 → 后序开始 | "你一动我就跟上" |
| **FF** | Finish-to-Finish | 前序完成 → 后序完成 | "我撤之前你得先撤" |
| **SF** | Start-to-Finish | 前序开始 → 后序完成 | "你一启动，我就得收工" |

## 二、选择决策树

```
这个依赖的本质是什么？
│
├─ 物理约束（后序必须等前序100%完成）
│   → FS
│   例: 混凝土养护 → 拆模 / 隐蔽验收 → 下道工序
│
├─ 搭接穿插（可以并行，但不能先结束）
│   ├─ 后继工期 < 前序工期（后继更快）
│   │   → FF
│   │   例: 防火涂料 FF← 钢结构安装
│   │       钢筋绑扎 FF← 模板支设
│   │
│   ├─ 后继工期 > 前序工期（后继更慢）
│   │   → SS
│   │   例: 机电安装 SS+1d ← 主体结构
│   │       装饰装修 SS+7d ← 砌体完成
│   │
│   └─ 需要安全窗口（不能紧贴）
│       → SS/FF + lag (5d/7d/14d)
│
└─ 时间盒约束（前序开始后N天内必须完成后序）
    → SF + lag
    例: 土方回填 SF+7d ← 混凝土浇筑开始
        竣工验收 SF+14d ← 联动调试开始
```

## 三、Primavera 核心法则

**"后继比前序快 → 用 FF；后继比前序慢 → 用 SS"**

原因：
- FF 防止工人因前序延误而等待——倒推开始时间
- SS 允许短任务与长任务重叠进行

来源：[PrimaveraReader - When to Use FF or SS](https://www.primaverareader.com/when-to-use-ff-or-ss-in-project-schedules/)

## 四、施工场景速查表

| 前序 → 后序 | 推荐类型 | 典型 lag | 原因 |
|------------|---------|---------|------|
| 桩基 → 土方开挖 | SF+14d | 14d | 土方在桩基开始后14d内完成 |
| 土方 → 承台 | FF+5d | 5d | 承台不能比土方先完，但可穿插 |
| 承台 → 短柱(含埋件) | FF+5d | 5d | 短柱更快完成 |
| 短柱 → 钢柱 | FS-10d | -10d | 钢柱提前10d插入（负lag） |
| 钢柱 → 钢梁 | FF+7d | 7d | 钢梁穿插，不能比钢柱先完 |
| 钢梁 → 檩条 | SS+3d | 3d | 檩条更慢，钢梁开始3d后插入 |
| 钢梁 → 压型钢板 | FF+14d | 14d | 压型钢板更快完成 |
| 屋面 → 围护 | SF+7d | 7d | 屋面一开始，围护限时7d |
| 混凝土 → 回填 | SF+7d | 7d | 回填限时7d内完成 |
| MEP → 调试 | FF | 0 | 调试不能比MEP先结束 |
| 内墙 → 门窗 | FS | 0 | 门窗等内墙完成 |
| 内墙 → 涂饰 | FS | 0 | 涂饰等内墙完成 |
| 吊顶 → 空调 | FF-21d | -21d | 空调提前21d插入（负lag） |

## 五、实测项目分析

### Borine（博菱二期）：全搭接模式

```
252 tasks | 174 links
FS=0  FF=39  SS=0  SF=135

核心哲学: 零串行，工序全穿插
- SF 用于时间盒约束："你一动，我必须在N天内完成"
- FF 用于并行收尾："我继续干但不比你早撤"
- 典型 SF lag: 5d(24次), 7d(31次), 14d(39次)
- 典型 FF lag: 5d(23次), 7d(6次), 0d(9次)
```

### CCM（上美项目）：串行+搭接模式

```
166 tasks | 117 links
FS=86  FF=0  SS=1  SF=30

核心哲学: FS串行为主，SF搭接为辅
- 86条FS保证核心工序顺序
- 30条SF让部分工序时间盒约束
- 典型 SF lag: 14d(7次), 7d(7次), 0d(12次)
```

## 六、SF（Start-to-Finish）的深度理解

SF 是四种类型中最罕见的，但 Borine 用了 135 次。

### SF 的两种用法

1. **交接/过渡**（PMBOK 标准用法）
   - 旧系统运行 ← 新系统上线（SF）
   - 临时供电 ← 永久供电（SF）
   - 频率：极低

2. **时间盒约束**（Borine 的实际用法）
   - 后序的完成时间 = 前序开始时间 + lag
   - 公式：`finish_date(successor) = start_date(predecessor) + lag_days`
   - 效果：给后序设了一个硬性截止日
   - 频率：Borine 中占 78%

```python
# SF+14d 的含义：
# "混凝土一开始浇筑，回填必须在14天内干完"
# 这不是物理依赖，是管理约束
```

### SF vs FF 的区分

| | FF | SF |
|------|-----|-----|
| 谁触发 | 前序**完成**触发 | 前序**开始**触发 |
| 限制什么 | 后序不能**早于**前序完成 | 后序**必须在**前序开始+N天后完成 |
| 施工含义 | "我等你完工" | "你一动就倒计时" |
| 工期压缩 | 中 | 强（硬性时间盒） |

## 七、对 AI schedule-planner 的启示

### 当前状态（2026-05 更新）

| 能力 | 状态 | 说明 |
|------|------|------|
| 多类型依赖 | ✅ 已实现 | FS/SS/FF/SF 四类型，编码在 process_chains.yaml 跨链规则 |
| lag 值选择 | ✅ 已实现 | 跨链规则预设 5d/7d/14d，基于 Primavera 法则+实测 |
| 负 lag 支持 | ✅ 已实现 | models.py 支持 lag_days: float（含负值），CPM 已处理 |
| 物理依赖 vs 管理约束 | ✅ 已区分 | FS 用于物理约束（拆模→下道），SF 用于管理约束（回填限时） |

### 已实现的跨链规则示例

```yaml
# FF: 后继更快→穿插收尾
- chains: [foundation_earthwork, foundation_structure]
  relation: FF
  lag_days: 5

# SS: 后继更慢→搭接开始
- chains: [concrete_structure, masonry]
  relation: SS
  lag_days: 7

# SF: 时间盒约束
- chains: [roofing, enclosure_masonry]
  relation: SF
  lag_days: 7

# FS+负lag: 提前插入
- chains: [foundation_structure, steel_structure]
  relation: FS
  lag_days: -10
```

### 待改进方向

1. **动态 lag 选择**：当前 lag 为固定预设值，未来可根据工序工期比自动计算（如 lag = 0.3 × pred_duration）
2. **依赖强度标记**：区分硬约束（物理依赖，不可违反）和软约束（管理约束，可协商）
3. **负 lag 边界校验**：FS-10d 需确保后继 ES 不早于前序 ES（否则逻辑不合理）
4. **SF 时间盒冲突检测**：当 SF 约束与 FS/SS 约束矛盾时，自动告警

## 八、参考来源

- PMBOK Guide: Project Schedule Management
- PrimaveraReader: [When to Use FF or SS in Project Schedules](https://www.primaverareader.com/when-to-use-ff-or-ss-in-project-schedules/)
- SimpleTool: [Project Dependencies Explained](https://www.simpletool.co/blog/project-dependencies-explained)
- Borine Phase 2 总进度计划 XML (252 tasks, 174 links)
- CCM 上美项目进度计划 XML (166 tasks, 117 links)
