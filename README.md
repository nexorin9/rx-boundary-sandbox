# Rx Boundary Sandbox

互联网医院 AI 审方沙箱验证平台 —— 验证 AI 处方审核系统的能力边界。

## 核心功能

- **边界定义引擎 (M1)**：DSL 规则解析与热更新
- **规则执行器 (M2)**：DDI 禁忌、累计用量、适应症白名单
- **LLM 判断边界器 (M3)**：非结构化临床文本结构化
- **混合边界仲裁器 (M4)**：规则引擎与 LLM 冲突仲裁
- **处方沙箱回放引擎 (M5)**：历史处方重放与对比
- **人工介入触发器 (M6)**：边界触发时生成复核工单
- **跨系统链路模拟器 (M7)**：HIS—药房—医保三节点模拟
- **审计链生成器 (M8)**：HMAC-SHA256 链式哈希防篡改
- **报告生成器 (M9)**：JSON/HTML 双格式报告
- **REST API + CLI (M10)**：实时验证与批量验证

## 快速上手

### 环境准备

```bash
pip install -r requirements.txt
cp .env.example .env
# 编辑 .env 填入必要的 API Key
```

### 配置文件

```bash
# 编辑边界规则 DSL
vim config/boundaries.yaml

# 编辑规则版本
vim config/rules_version.yaml
```

### 运行服务

```bash
# REST API 服务
uvicorn src.api_cli.main:app --reload --port 8000

# CLI 批量验证
python -m src.api_cli.cli review-batch --input data/sample_prescriptions.jsonl --output /tmp/report.html
```

### 验证部署

```bash
# 健康检查
curl http://127.0.0.1:8000/health

# 处方边界验证
curl -X POST http://127.0.0.1:8000/review \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-api-key" \
  -d @data/sample_prescriptions.jsonl
```

## 目录结构

```
rx-boundary-sandbox/
├── src/
│   ├── boundary_engine/    # M1: 边界定义引擎
│   ├── rule_executor/      # M2: 规则执行器
│   ├── llm_judgement/      # M3: LLM判断边界器
│   ├── arbiter/           # M4: 混合边界仲裁器
│   ├── sandbox_replay/     # M5: 处方沙箱回放引擎
│   ├── human_review_trigger/  # M6: 人工介入触发器
│   ├──链路_simulator/     # M7: 跨系统链路模拟器
│   ├── audit_chain/       # M8: 审计链生成器
│   ├── report_generator/  # M9: 报告生成器
│   ├── api_cli/           # M10: REST API + CLI
│   └── db.py              # 数据库模型
├── config/
│   ├── boundaries.yaml    # 边界规则DSL
│   └── rules_version.yaml # 规则版本管理
├── data/
│   └── sample_prescriptions.jsonl  # 脱敏样例数据
├── tests/
│   └── ...
├── requirements.txt
└── README.md
```

## API 参考

| 端点 | 方法 | 说明 |
|------|------|------|
| `/review` | POST | 实时处方边界验证 |
| `/boundary` | GET | 查询当前边界规则 |
| `/audit` | GET | 查询审计链完整性 |
| `/work_orders` | GET | 工单查询与过滤 |
| `/health` | GET | 存活探测 |
| `/ready` | GET | 就绪探测 |
| `/metrics` | GET | 指标暴露 (Prometheus) |

## 部署

### Docker 部署

```bash
docker-compose build
docker-compose up -d
```

### 目录说明

- `data/`：样例数据（脱敏）
- `logs/`：运行时日志
- `config/`：规则配置

## 验证测试

```bash
# 运行所有测试
pytest tests/ -v

# 端到端测试
pytest tests/test_e2e_sandbox_replay.py -v
```

---

## 支持作者

如果您觉得这个项目对您有帮助，欢迎打赏支持！
Wechat:gdgdmp
![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| 币种 | 地址 |
|------|------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |