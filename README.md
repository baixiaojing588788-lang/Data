# csvreport

零依赖的 Python CLI 工具：读取 CSV → 自动统计分析 → 生成内嵌 SVG 图表的自包含 HTML 报告。

**无需安装任何第三方库**，只用 Python 标准库，任何装了 Python 3.7+ 的环境都能直接运行。

## 快速开始

```bash
python3 csvreport.py sample_data.csv --open
```

生成 `sample_data.html` 并在浏览器中打开。

## 功能

- **自动类型推断**：数值 / 分类 / 时间，每列自动识别
- **统计指标**：计数、均值、标准差、四分位数、中位数、最值、总和
- **图表**（全部为内嵌 SVG，不依赖外部资源）：
  - 数值列 → 直方图
  - 分类列 → Top-10 水平条形图
  - 时间列 → 时间趋势折线图
  - 数值字段之间 → Pearson 相关性热力图
- **数据预览**：前 20 行表格
- **容错解析**：自动跳过缺失值、识别千分位逗号 `1,200`、百分比 `12%`、货币符号 `¥99`
- **单文件输出**：HTML 自包含，可直接分享、邮件发送或归档

## 用法

```
python3 csvreport.py <csv文件> [选项]

选项:
  -o, --output FILE     输出 HTML 路径（默认 <输入名>.html）
  -t, --title TEXT      报告标题（默认用文件名）
  -d, --delimiter CHAR  字段分隔符（默认自动探测 , ; \t |）
  -e, --encoding ENC    文件编码（默认 utf-8-sig；中文 GBK 文件用 gbk）
  --open                生成后自动用浏览器打开
```

## 示例

```bash
# 基础用法
python3 csvreport.py data.csv

# 指定标题和输出路径
python3 csvreport.py data.csv -o 报告.html -t "2024 销售分析"

# 分号分隔的 GBK 编码文件
python3 csvreport.py data.csv -d ';' -e gbk --open
```

## 依赖

无。仅需 Python 3.7+。
```

## 文件说明

- `csvreport.py` — 主程序（单文件）
- `sample_data.csv` — 示例数据（25 行销售记录）
```
