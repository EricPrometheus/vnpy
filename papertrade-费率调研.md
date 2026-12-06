# Papertrade（exchange.papertrade.xyz）费率与资金规则调研

> 调研日期：2025-10-13
> 来源：官方文档 https://docs.papertrade.xyz （全部 23 个页面）+ 官网 https://papertrade.xyz
> 平台性质：部署在 Hyperliquid 生态（HyperEVM L1 合约 + HyperCore USDC 账本）的**合成永续合约**交易所，用户与协议 LP 对赌，无订单簿、无撮合引擎。目前仅 BTC / ETH，最高 **1000 倍杠杆**，单仓名义价值上限 **$10M**。

---

## 一、总览：钱在哪些环节进出

| 环节 | 是否收费 | 金额/规则 |
|---|---|---|
| 充值 | 平台不收手续费 | 仅首次存款一次性 **1 USDC 账户激活费**；跨链存款付第三方桥费 |
| 提现 | **平台不收费** | 仅链上/路由费；最低提现 10 USDC |
| 交易手续费 | **无名义手续费、无点差、无滑点、无资金费率、用户无 gas** | 费用全部从**盈利平仓**中收 |
| 盈利平仓 | 收费 | deadband 0.2 bps → 不对称影响折减（最多保留 90%）→ **2% 盈利费** |
| 亏损平仓 | 用户不额外付费 | 2% 费用从 LP 收益中扣（LP 付不起时豁免） |
| 清算 | 没收全部保证金 | 另有 2% 清算费从保证金中扣（同样仅在 LP 有钱时） |
| Gas | 用户 0 | relayer 代付，交易用 session key 免签名确认 |
| 质押 PAPER / 领分红 | 免费 | 无锁定、无冷却、无领取费 |

---

## 二、充值（Deposits）

- **支持币种与链**：USDC（Hyperliquid 原生、HyperEVM、Ethereum、Arbitrum、Solana）；USDG（Robinhood Chain，经 Across）。
- **费用构成**：
  - 平台本身**不收充值手续费**。
  - **首次存款收一次性 1 USDC 账户激活费**（创建专属存款代理地址）。
  - 从其他链充值需承担**第三方桥费**（Circle CCTP / Across 等）；App 会显示每条路线的最低到账金额。
- **最低金额**：扣除费用后**至少 10 USDC 到账**才会被处理入账；不足 10 USDC 会在你的专属地址等待凑单。
- **到账时间**：Hyperliquid 原生充值数秒内；跨链等桥完成。入账后约 1–3 个 HL 区块进入可交易余额。
- **机制**：每个用户有 CREATE2 确定性专属存款地址，平台 sweeper 检测到余额后扫入 Exchange 合约。直接向代理地址转 ERC-20（非托管路线）不会被监控。

## 三、提现（Withdrawals）

- **平台不收提现手续费**；签名前 App 显示路由费（链上费用）。
- **最低提现 10 USDC**。
- 可提现金额 = 可用余额（未被仓位占用为保证金的部分）。
- 提现目的地：Hyperliquid 钱包，或转至 HyperEVM / Ethereum / Arbitrum / Solana。
- **提现始终由用户真实钱包签名控制**，合约没有管理员开关能冻结用户余额（withdrawToCore 用户可直接调用）。

## 四、交易费用（核心）

### 4.1 不收的费用
- **无点差（spread）**：成交价即 Hyperliquid 订单簿 BBO 中间价。
- **无滑点**：不论仓位大小都按 BBO mid 成交（受单币种 OI 上限约束）。
- **无资金费率（funding）**：合成合约，不实际持有 perp 仓位。
- **无名义价值手续费**：不按仓位大小收费。
- **用户无 gas**：relayer 代付；首次连接创建 session key，后续交易免钱包弹窗。

### 4.2 盈利平仓：三层扣减（按顺序）
1. **抖动保护死区（deadband）**：盈利按"退出价差 0.2 bps"（`entryPrice / 50000`）折算；小于该幅度的盈利直接归零。
2. **不对称影响折减（asymmetric impact）**：对剩余盈利乘以折减系数
   ```
   scale       = (1 − baseRate) / (1 + term1 + term2)
   term1       = 1 / (move × rateMultiplier)
   term2       = referenceNotional / (10⁶ × move × positionMultiplier)
   move        = |exitPrice − entryPrice| / entryPrice
   ```
   - **上线参数（BTC 与 ETH 相同）**：`baseRate = 10%`，`rateMultiplier = 15000`，`referenceNotional = $100,000`；`positionMultiplier`：BTC 814.598，ETH 483.979。
   - 效果：**盈利最多保留原收益的 90%**（ fee 前）；价格波动越大保留越多、越小扣得越狠。BTC 上：1% 波动约保留 88%，0.1% 波动约保留 74%。
   - 折减比例与仓位大小无关（$100 和 $100K 仓位相同），源自 Rollbit 市场影响模型。
3. **2% 盈利费（win fee）**：对折减后的盈利收 2%，用户得 98%。**无论 LP 状态如何，只要盈利平仓就先扣**。

> 示例：raw gain → 减 deadband → 乘 scale（≤0.9）→ 减 2%。两项都只作用于盈利，从不作用于本金或名义价值。

### 4.3 亏损平仓
- 用户**损失之外不付任何费用**（无 extra fee、无 haircut）。
- LP 侧：若 payout queue 为空且 LP 有自由现金，从 **LP 的收益中**扣 2%（分给 stakers 和 dev）；队列活跃时豁免，亏损保证金进入 `sideBucket` 排队赔付。
- 亏损同时按损失额 **mint PAPER 代币**给用户（见第六节）。

### 4.4 清算（Liquidation）
- Bust price 触发即**没收全部隔离保证金**（hard bust），即使手动平仓本可挽回部分权益。清算缓冲约 **5 bps**（价格偏移 0.05%，与杠杆无关；1000 倍下价格反向移动约 0.052% 即清算）。
- 从可用余额开的仓位：queue 为空时从没收的保证金中收 **2% 清算费**（给 stakers + dev）；队列活跃时豁免。
- 用**排队余额（queued balance）**开的仓位被清算：不收清算费。
- 亏损和清算均按全额损失 mint PAPER。

### 4.5 Builder codes（计划中，未上线）
- 第三方前端可标记 builder id，从其带来的交易 LP 收入分成中拿 **1%**；**用户无需额外付费**，对用户不可见。

## 五、费用的去向（协议收入分配）

- 每笔 2% 费用（盈利费/亏损 LP 侧费/清算费）五五分：**50% 给 PAPER 质押者，50% 给 dev fee recipient**（owner 可设置）。
- **派发条件**：仅在 payout queue 为空且 LP 自由现金能覆盖时实际派发；否则不派发——盈利者的排队债权已扣除该费用（费用在平仓时即已从你的应得中拿走，只是分配延后）。
- **LP 超额扫出**：tracked LP 超过 **$5M staker reward cap** 后，超出部分全部可分给质押者（USDC）。
- 质押：随时 stake/unstake，**无锁定、无冷却、无 vesting**；分红 USDC 随时 claim，无手续费。

## 六、PAPER 代币（与费用相关的经济模型）

- **公平启动**：零供应起步，无预挖、无团队/VC 份额、无空投、无 vesting。
- **铸造来源唯一**：亏损平仓或被清算时按 eligible loss basis 铸造：
  - tracked LP < **$2M**（含水下）：**100 PAPER / $1 损失**（平坦区）。
  - 超过 $2M 后渐近衰减（`tailDecayScaleUsd = $120M`）。
- **上线初期 PAPER 不可转账**，只能质押/取消质押。
- 质押收益 = 交易费的一半 + LP 超 $5M 的溢出，以 USDC 支付。

## 七、其他资金相关限制

| 项目        | 数值                                             |
| --------- | ---------------------------------------------- |
| 单方向 OI 上限 | keeper 配置I为当前 O + $1B（10% 滞回带$900M–$1.1B 内不调整） |
| 单仓名义价值上限  | $10M                                           |
| 最低存款/提现   | 10 USDC                                        |
| 账户激活费     | 1 USDC（仅首次存款）                                  |
| 清算价格缓冲    | \~5 bps                                        |
| 仓位管理      | 不允许加保证金/调整杠杆，只能整仓平仓；可同时开多个独立仓位                 |

## 八、需要知道的风险点

1. **盈利排队风险**：LP 从 $0 起步（无种子资金），LP 不足时盈利的利润部分进入 FIFO 队列延迟支付（本金保证金永不入队）；排队期间费用暂停派发。
2. **参数可改**：合约 owner 可调整折减曲线、费率参数、dev 收款地址，并可代理升级合约——当前费率非硬承诺。
3. **bust price ≠ 破产价**：触及即没收全部保证金，高杠杆下缓冲相对保证金占比可观（1000 倍时约 0.052% 波动即清算）。
4. **BBO 操纵残余风险**：协议自己承认无独立偏离熔断，靠经济摩擦缓解。

---

## 附：官方费率相关页面索引

- FAQ（费率问答）：https://docs.papertrade.xyz/#/intro/faq
- 充提规则：`#/learn/deposits-withdrawals`；充值技术细节：`#/how/deposits`
- 交易与定价：`#/learn/trades-pricing`；盈亏：`#/learn/wins-losses`
- 不对称影响公式：`#/how/asymmetric-impact`
- 清算：`#/learn/liquidations`
- LP 与赔付队列：`#/learn/lp-queue`、`#/how/solvency-queue`
- 质押分红：`#/learn/staking-dividends`、`#/paper/staking`
- PAPER 排放：`#/learn/paper-emissions`、`#/how/mint-curve`
- Builder codes：`#/how/builder-codes`
