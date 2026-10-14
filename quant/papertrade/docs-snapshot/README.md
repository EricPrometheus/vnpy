# Papertrade 官方文档 Markdown 快照

- 来源：https://docs.papertrade.xyz/（官方文档站）
- 抓取日期：2026-10-14
- 覆盖范围：全部 23 个页面，按站内导航分 6 个板块目录
- 提取方式：站点是 Vite 单页应用，全部页面内容以内嵌 HTML 字符串形式打包在
  `/assets/index-*.js` 中；本快照从线上 JS bundle 解析出 23 页的
  title/eyebrow/lead/body，经 pandoc 转为 GFM markdown。表格、链接、公式原样保留。
- 每页 frontmatter 含 `slug`、原始 `source` 链接与抓取日期；`_manifest.json`
  是全部页面的清单（含字符数）。
- 用途：配合 `../papertrade-费率调研.md` 与策略反推研究阅读；站内 `#/xxx`
  锚点链接保留原样，可在原站跳转。

## 板块结构

| 目录 | 页数 | 内容 |
|---|---|---|
| Introduction/ | 3 | 平台介绍 / FAQ / 快速上手 |
| How-it-works/ | 8 | 交易定价 / 盈亏 / 清算 / LP 队列 / 排放 / 分红 / 充提 / 会话密钥 |
| How-it-actually-works/ | 8 | 架构 / BBO 预编译 / 不对称折减 / 偿付队列 / 铸造曲线 / CREATE2 / Builder codes / 风险 |
| Martingaler-LP/ | 1 | LP 自举机制 |
| PAPER/ | 2 | 代币概览 / 质押与领取 |
| Developer-reference/ | 1 | 合约地址 |

文档会随官方更新而过时——以线上站点为最新权威，本快照用于离线引用与对照。
