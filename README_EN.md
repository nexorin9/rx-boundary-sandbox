# Rx Boundary Sandbox

Internet Hospital AI Prescription Review Sandbox Verification Platform — validating the capability boundaries of AI prescription auditing systems.

## Core Features

- **Boundary Definition Engine (M1)**: DSL rule parsing with hot-reload
- **Rule Executor (M2)**: DDI contraindications, cumulative dosage, indication whitelist
- **LLM Boundary Classifier (M3)**: Unstructured clinical text structuring
- **Hybrid Boundary Arbiter (M4)**: Rule engine vs. LLM conflict resolution
- **Prescription Sandbox Replay Engine (M5)**: Historical prescription replay and comparison
- **Human Review Trigger (M6)**: Work order generation on boundary violations
- **Cross-System链路 Simulator (M7)**: HIS—Pharmacy—Insurance three-node simulation
- **Audit Chain Generator (M8)**: HMAC-SHA256 chain hashing for tamper protection
- **Report Generator (M9)**: JSON/HTML dual-format reports
- **REST API + CLI (M10)**: Real-time and batch verification

## Quick Start

### Environment Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Edit .env to fill in required API keys
```

### Configuration Files

```bash
# Edit boundary rule DSL
vim config/boundaries.yaml

# Edit rule version
vim config/rules_version.yaml
```

### Running the Service

```bash
# REST API server
uvicorn src.api_cli.main:app --reload --port 8000

# CLI batch verification
python -m src.api_cli.cli review-batch --input data/sample_prescriptions.jsonl --output /tmp/report.html
```

### Verify Deployment

```bash
# Health check
curl http://127.0.0.1:8000/health

# Prescription boundary verification
curl -X POST http://127.0.0.1:8000/review \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-api-key" \
  -d @data/sample_prescriptions.jsonl
```

## Directory Structure

```
rx-boundary-sandbox/
├── src/
│   ├── boundary_engine/    # M1: Boundary Definition Engine
│   ├── rule_executor/      # M2: Rule Executor
│   ├── llm_judgement/      # M3: LLM Boundary Classifier
│   ├── arbiter/           # M4: Hybrid Boundary Arbiter
│   ├── sandbox_replay/     # M5: Prescription Sandbox Replay Engine
│   ├── human_review_trigger/  # M6: Human Review Trigger
│   ├──链路_simulator/     # M7: Cross-System Link Simulator
│   ├── audit_chain/       # M8: Audit Chain Generator
│   ├── report_generator/  # M9: Report Generator
│   ├── api_cli/           # M10: REST API + CLI
│   └── db.py              # Database models
├── config/
│   ├── boundaries.yaml    # Boundary rule DSL
│   └── rules_version.yaml # Rule version management
├── data/
│   └── sample_prescriptions.jsonl  # Desensitized sample data
├── tests/
│   └── ...
├── requirements.txt
└── README.md
```

## API Reference

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/review` | POST | Real-time prescription boundary verification |
| `/boundary` | GET | Query current boundary rules |
| `/audit` | GET | Query audit chain integrity |
| `/work_orders` | GET | Work order query and filtering |
| `/health` | GET | Liveness probe |
| `/ready` | GET | Readiness probe |
| `/metrics` | GET | Metrics exposure (Prometheus) |

## Deployment

### Docker Deployment

```bash
docker-compose build
docker-compose up -d
```

### Directory Description

- `data/`: Sample data (desensitized)
- `logs/`: Runtime logs
- `config/`: Rule configuration

## Verification Tests

```bash
# Run all tests
pytest tests/ -v

# End-to-end test
pytest tests/test_e2e_sandbox_replay.py -v
```

---

## Support the Author

If you find this project helpful, feel free to buy me a coffee! ☕

![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| Chain | Address |
|-------|---------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |
