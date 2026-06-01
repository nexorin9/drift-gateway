# drift-gateway

医保编码版本漂移治理网关 — 构建医保目录版本追踪与结算管道一致性校验引擎，服务医保飞检合规举证。

## 目标岗位

- 信息科（监控配置）
- 医保办（对账举证）
- 医务部（合规展示）

## 核心模块

- M1: 数据接入层
- M2: 版本快照存储层
- M3: 漂移检测引擎
- M4: 结算一致性校验引擎
- M5: 飞检举证生成器
- M6: API + CLI 接入层

## 输入

- 国家医保局目录 JSON
- HIS 药品字典快照
- LIS 检验项目关联表

## 输出

- 对齐状态报告（JSON）
- 预警记录（JSONL）
- 审计链路（JSONL）
- HTML 可视化

## 技术栈

- Python 3.11
- FastAPI（API 层）
- Typer（CLI 层）
- SQLite（存储层）
- Pydantic（数据模型）

## 安装

```bash
pip install -r requirements.txt
```

或使用 Docker：

```bash
docker-compose up -d
```

> 注意：Docker 部署默认监听 8000 端口，API 认证默认关闭（生产环境请配置 `API_KEY` 环境变量）。

## 配置

1. 复制 `.env.example` 为 `.env` 并填写真实值
2. 编辑 `config.toml` 调整阈值和参数

### 环境变量说明

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `CATALOG_URL` | 国家医保局目录下载地址（可选，用于自动拉取） | - |
| `HIS_SNAPSHOT_PATH` | HIS 药品字典快照文件路径 | `data/sample_his_snapshot.json` |
| `LIS_MAPPING_PATH` | LIS 检验项目关联表路径 | `data/sample_lis_mapping.json` |
| `DB_PATH` | SQLite 数据库文件路径 | `data/drift_gateway.db` |
| `DRIFT_THRESHOLD` | 漂移告警阈值（0~1） | `0.05` |
| `API_KEY` | API 认证密钥（生产环境必填） | - |
| `HOST` | 服务监听地址 | `0.0.0.0` |
| `PORT` | 服务监听端口 | `8000` |

### config.toml 阈值说明

```toml
drift_threshold = 0.05        # 漂移比例超过此值触发告警
alert_cooldown_seconds = 300   # 同编码同类型告警冷却时间（秒）
lineage_retention_days = 365   # 版本链快照保留天数
```

## 摄入数据

### CLI 方式

```bash
# 摄入医保目录、HIS快照、LIS关联表
typer intake --catalog data/sample_national_catalog.json \
             --his-snapshot data/sample_his_snapshot.json \
             --lis-mapping data/sample_lis_mapping.json
```

### API 方式

```bash
curl -X POST http://localhost:8000/intake \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-api-key" \
  -d '{
    "catalog_path": "data/sample_national_catalog.json",
    "his_snapshot_path": "data/sample_his_snapshot.json",
    "lis_mapping_path": "data/sample_lis_mapping.json"
  }'
```

## API 调用示例

> **认证说明**：API 默认开启密钥校验（`API_KEY` 环境变量控制）。未配置 `API_KEY` 时请求头可省略；配置后所有受保护端点均需传入 `X-API-Key`。

### 健康检查

```bash
curl http://localhost:8000/health
```

响应示例：
```json
{"status":"ok","timestamp":"2026-06-01T18:56:45","version":"0.1.0","uptime_seconds":12.34,"dependencies":{"db_connected":true,"data_dir_writable":true}}
```

### 就绪检查

```bash
curl http://localhost:8000/ready
```

响应示例：
```json
{"ready":true,"db_connected":true,"last_intake":"2026-06-01T18:56:00"}
```

### 指标查询

```bash
curl -H "X-API-Key: your-api-key" http://localhost:8000/metrics
```

响应示例：
```json
{"total_codes":156,"drift_count":3,"alert_count":1}
```

### 查询漂移记录（支持分页和过滤）

```bash
# 查询所有漂移
curl -H "X-API-Key: your-api-key" "http://localhost:8000/drift"

# 按等级过滤
curl -H "X-API-Key: your-api-key" "http://localhost:8000/drift?level=critical"

# 分页查询
curl -H "X-API-Key: your-api-key" "http://localhost:8000/drift?page=1&page_size=20"

# 按日期范围过滤
curl -H "X-API-Key: your-api-key" "http://localhost:8000/drift?start_date=2026-01-01&end_date=2026-06-01"
```

响应示例：
```json
{
  "total": 3,
  "page": 1,
  "page_size": 50,
  "drifts": [
    {"code":"J01CR02","drift_type":"version_changed","his_value":"1.0","catalog_value":"2.0","level":"warning","detected_at":"2026-06-01T10:00:00"}
  ]
}
```

### 查询指定编码漂移详情

```bash
curl -H "X-API-Key: your-api-key" http://localhost:8000/drift/J01CR02
```

### 获取对齐状态报告

```bash
curl -H "X-API-Key: your-api-key" "http://localhost:8000/report"

# 包含详情
curl -H "X-API-Key: your-api-key" "http://localhost:8000/report?include_details=true"

# 对比指定快照
curl -H "X-API-Key: your-api-key" "http://localhost:8000/report?compare=snapshot_id_a,snapshot_id_b"
```

### 获取 HTML 可视化报告

```bash
curl -H "X-API-Key: your-api-key" http://localhost:8000/report/html
```

### 查询版本 lineage 图谱

```bash
curl -H "X-API-Key: your-api-key" "http://localhost:8000/lineage/J01CR02"

# 带日期范围
curl -H "X-API-Key: your-api-key" "http://localhost:8000/lineage/J01CR02?start_date=2026-01-01&end_date=2026-06-01"
```

### OpenAPI 文档

访问 `http://localhost:8000/docs` 查看自动生成的交互式 API 文档（Swagger UI）。

## CLI 命令

```bash
# 摄入数据
typer intake --catalog <path> --his-snapshot <path> --lis-mapping <path>

# 检查指定编码漂移状态
typer check --code <code> --date <date>

# 生成报告（支持 json/html 格式）
typer report --format json --output ./report.json
typer report --format html --output ./report.html

# 启动 API 服务
typer serve --host 0.0.0.0 --port 8000
```

> Tip：首次使用建议先 `typer intake` 摄入样例数据，再通过 API 或 CLI 查询漂移结果。

## 验收

```bash
# 1. 启动服务
docker-compose up -d
# 或直接运行：typer serve --host 0.0.0.0 --port 8000

# 2. 验证健康状态
curl http://localhost:8000/health
# 期望：{"status":"ok",...}

# 3. 验证就绪状态
curl http://localhost:8000/ready
# 期望：{"ready":true,"db_connected":true,...}

# 4. 验证指标接口
curl -H "X-API-Key: your-api-key" http://localhost:8000/metrics
# 期望：返回 {"total_codes":...,"drift_count":...,"alert_count":...}

# 5. 摄入样例数据后查询漂移
curl -X POST http://localhost:8000/intake \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-api-key" \
  -d '{"catalog_path":"data/sample_national_catalog.json"}'
# 期望：{"status":"success","catalog_entries":10,...}

# 6. 查询漂移（期望样例数据可检出漂移）
curl -H "X-API-Key: your-api-key" http://localhost:8000/drift
# 期望：返回 drift 列表（样例数据预置了 ICD 版本差等场景）

# 7. 查看 API 文档
# 浏览器访问 http://localhost:8000/docs
```

## 部署

### Docker Compose（一键启动）

```bash
docker-compose up -d
```

服务将在后台启动，监听 `8000` 端口。数据持久化到 `data/` 目录（含数据库和 JSONL 日志）。

### 自动化验证脚本

```bash
cd data && bash deploy_verify.sh
```

脚本自动执行：启动容器 → 等待 5 秒 → 验证 `/health` → 验证 `/ready` → 停止容器。

### 目录结构（部署后）

```
drift-gateway/
├── data/               # 运行时数据（数据库、JSONL 日志）
├── src/drift_gateway/  # 源码
├── tests/              # 测试代码
├── README.md
├── requirements.txt
├── .env.example
├── config.toml
├── Dockerfile
└── docker-compose.yml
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