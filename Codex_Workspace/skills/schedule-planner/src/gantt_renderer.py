"""
交互式 HTML 甘特图渲染器

将 ScheduleResult 渲染为自包含的 HTML 甘特图文件，
基于 Chart.js horizontal bar，支持缩放和关键路径高亮。
"""

import json
from datetime import date, timedelta
from pathlib import Path

from .models import ScheduleResult, Activity


COLORS = {
    '地基与基础':     ('#378ADD', '#E6F1FB'),  # blue
    '主体结构':        ('#D85A30', '#FAECE7'),  # coral
    '建筑屋面':        ('#1D9E75', '#E1F5EE'),  # teal
    '建筑装饰装修':    ('#7F77DD', '#EEEDFE'),  # purple
    '准备':           ('#888780', '#F1EFE8'),  # gray
    '竣工':           ('#639922', '#EAF3DE'),  # green
    '机电安装':        ('#EF9F27', '#FAEEDA'),  # amber
}


class GanttRenderer:
    """HTML 甘特图渲染器"""

    def render(self, result: ScheduleResult, output_path: str, title: str = "工期计划") -> str:
        """
        生成交互式甘特图 HTML 文件

        Args:
            result: 排程结果
            output_path: 输出 HTML 路径
            title: 图表标题

        Returns:
            输出文件路径
        """
        # 提取叶子任务
        tasks = [
            t for t in result.tasks
            if not t.is_summary and t.start_date and t.finish_date and not t.is_milestone
        ]
        milestones = [
            t for t in result.tasks
            if t.is_milestone and t.start_date
        ]

        if not tasks:
            return ""

        # 按 start_date 排序
        tasks.sort(key=lambda t: t.start_date)

        # 生成 Chart.js 数据
        datasets = self._build_datasets(tasks)
        milestone_data = self._build_milestones(milestones, tasks)

        # 时间轴
        all_dates = [t.start_date for t in tasks] + [t.finish_date for t in tasks]
        min_date = min(all_dates)
        max_date = max(all_dates)

        html = self._build_html(
            title=result.project_name or title,
            tasks=tasks,
            datasets=json.dumps(datasets),
            milestone_data=json.dumps(milestone_data),
            min_date=min_date.isoformat(),
            max_date=max_date.isoformat(),
            total_days=result.total_days,
            critical_count=len(result.critical_path),
        )

        Path(output_path).write_text(html, encoding="utf-8")
        return output_path

    def _build_datasets(self, tasks: list[Activity]) -> list[dict]:
        """构建 Chart.js 甘特图数据集"""
        # 按 division 分组
        divisions = {}
        for task in tasks:
            div = task.division or "其他"
            if div not in divisions:
                divisions[div] = []
            divisions[div].append(task)

        datasets = []
        for division, div_tasks in divisions.items():
            color = COLORS.get(division, COLORS['准备'])
            bg_colors = []
            border_colors = []
            labels = []
            starts = []
            durations = []

            for t in div_tasks:
                labels.append(f"{t.wbs_code} {t.name}")
                starts.append(t.start_date.isoformat())
                dur = (t.finish_date - t.start_date).days + 1
                durations.append(dur)
                if t.is_critical:
                    border_colors.append("#E24B4A")  # red
                    bg_colors.append("#FCEBEB")       # light red
                else:
                    border_colors.append(color[0])
                    bg_colors.append(color[1])

            datasets.append({
                "label": division,
                "data": [{"x": s, "y": l, "d": d} for s, l, d in zip(starts, labels, durations)],
                "backgroundColor": bg_colors,
                "borderColor": border_colors,
                "borderWidth": 1,
                "borderRadius": 4,
                "barPercentage": 0.85,
            })

        return datasets

    def _build_milestones(self, milestones: list[Activity], tasks: list[Activity]) -> list[dict]:
        """构建里程碑数据"""
        # 找到任务标签的最大yl索引用作 baseline
        all_labels = [f"{t.wbs_code} {t.name}" for t in tasks]
        return [
            {
                "x": m.start_date.isoformat(),
                "label": m.name,
            }
            for m in milestones
        ]

    def _build_html(
        self, title: str, tasks: list[Activity],
        datasets: str, milestone_data: str,
        min_date: str, max_date: str, total_days: float, critical_count: int,
    ) -> str:
        """拼接完整 HTML"""
        return f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title} - 甘特图</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js"></script>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #f8f9fa; padding: 20px; }}
.header {{ margin-bottom: 16px; }}
.header h1 {{ font-size: 18px; font-weight: 500; color: #1a1a1a; }}
.header .meta {{ font-size: 13px; color: #666; margin-top: 4px; }}
.header .meta span {{ margin-right: 16px; }}
.chart-container {{ background: white; border-radius: 8px; padding: 16px; border: 0.5px solid #e0e0e0; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 12px; margin-top: 12px; font-size: 12px; }}
.legend-item {{ display: flex; align-items: center; gap: 4px; }}
.legend-swatch {{ width: 12px; height: 12px; border-radius: 2px; }}
.critical-swatch {{ width: 12px; height: 12px; border-radius: 2px; background: #FCEBEB; border: 1px solid #E24B4A; }}
canvas {{ width: 100% !important; }}
</style>
</head>
<body>
<div class="header">
  <h1>{title}</h1>
  <div class="meta">
    <span>总工期: {total_days:.0f}天</span>
    <span>任务数: {len(tasks)}</span>
    <span>关键路径: {critical_count}节点</span>
    <span>{min_date} ~ {max_date}</span>
  </div>
</div>
<div class="chart-container">
  <div style="position: relative; height: {max(300, len(tasks) * 28 + 80)}px;">
    <canvas id="ganttChart"></canvas>
  </div>
</div>
<div class="legend">
  <div class="legend-item"><div class="critical-swatch"></div> 关键路径</div>
  <div class="legend-item"><div class="legend-swatch" style="background:#E6F1FB;border:1px solid #378ADD"></div> 地基与基础</div>
  <div class="legend-item"><div class="legend-swatch" style="background:#FAECE7;border:1px solid #D85A30"></div> 主体结构</div>
  <div class="legend-item"><div class="legend-swatch" style="background:#E1F5EE;border:1px solid #1D9E75"></div> 建筑屋面</div>
  <div class="legend-item"><div class="legend-swatch" style="background:#EEEDFE;border:1px solid #7F77DD"></div> 装修</div>
  <div class="legend-item"><div class="legend-swatch" style="background:#FAEEDA;border:1px solid #EF9F27"></div> 准备/机电</div>
</div>

<script>
const datasets = {datasets};
const milestones = {milestone_data};

// 扁平化数据用于 floating bar chart
const allLabels = [];
const allData = [];
const allColors = [];
const allBorders = [];

for (const ds of datasets) {{
  for (const d of ds.data) {{
    allLabels.push(d.y);
    allData.push([d.x, d.d]);
    allColors.push(ds.backgroundColor[ds.data.indexOf(d)]);
    allBorders.push(ds.borderColor[ds.data.indexOf(d)]);
  }}
}}

const ctx = document.getElementById('ganttChart').getContext('2d');

new Chart(ctx, {{
  type: 'bar',
  data: {{
    labels: allLabels,
    datasets: [{{
      label: '工期',
      data: allData.map((d, i) => ({{
        x: [d[0], new Date(new Date(d[0]).getTime() + d[1] * 86400000).toISOString().slice(0,10)],
        y: allLabels[i]
      }})),
      backgroundColor: allColors,
      borderColor: allBorders,
      borderWidth: 1,
      borderRadius: 4,
      barPercentage: 0.8,
      categoryPercentage: 0.9,
    }}]
  }},
  options: {{
    indexAxis: 'y',
    responsive: true,
    maintainAspectRatio: false,
    plugins: {{
      legend: {{ display: false }},
      tooltip: {{
        callbacks: {{
          label: function(ctx) {{
            const start = ctx.raw.x[0];
            const end = ctx.raw.x[1];
            const days = Math.round((new Date(end) - new Date(start)) / 86400000);
            return ctx.raw.y + ': ' + start + ' ~ ' + end + ' (' + days + '天)';
          }}
        }}
      }}
    }},
    scales: {{
      x: {{
        type: 'time',
        time: {{ unit: 'week', displayFormats: {{ week: 'MM-dd' }} }},
        min: '{min_date}',
        max: '{max_date}',
        title: {{ display: false }},
        grid: {{ display: true, color: '#f0f0f0' }},
        ticks: {{ font: {{ size: 11 }} }}
      }},
      y: {{
        ticks: {{ font: {{ size: 11 }}, autoSkip: false }},
        grid: {{ display: false }}
      }}
    }}
  }}
}});
</script>
</body>
</html>'''


def render_gantt(result: ScheduleResult, output_path: str, title: str = "") -> str:
    """快捷函数"""
    return GanttRenderer().render(result, output_path, title or result.project_name)
