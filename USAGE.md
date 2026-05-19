# RAG-VKB 共用向量知识库 — 使用文档

## 目录
1. [快速开始](#1-快速开始)
2. [系统架构概览](#2-系统架构概览)
3. [API 完整参考](#3-api-完整参考)
4. [三大核心机制详解](#4-三大核心机制详解)
5. [配置指南](#5-配置指南)
6. [仪表盘使用](#6-仪表盘使用)
7. [场景示例](#7-场景示例)
8. [运维与调试](#8-运维与调试)

---

## 1. 快速开始

### 环境要求
- Python 3.10+
- 网络连接（首次运行需下载 embedding 模型）

### 安装与启动
```bash
cd D:/Documents/rag-vkb

# 安装依赖
pip install -r requirements.txt

# 启动服务（demo 模式）
python run.py
```

启动成功日志：
```
[init] Loading embedding model: shibing624/text2vec-base-chinese...
[init] Embedding model loaded.
[init] Initializing ChromaDB (demo_mode=True)...
[init] ChromaDB ready. Collections: ['company_rules', 'brand_info', ...]
```

### 访问入口
| 地址 | 用途 |
|------|------|
| `http://localhost:8000/` | 管理仪表盘 |
| `http://localhost:8000/docs` | Swagger API 文档（可在线调试） |
| `http://localhost:8000/api/health` | 健康检查 |

### 快速验证
```bash
# 1. 创建一条知识
curl -X POST http://localhost:8000/api/knowledge \
  -H "Content-Type: application/json" \
  -d '{"collection":"company_rules","knowledge_type":"rule","content":"测试规则：所有调价需审批"}'

# 2. 检索
curl -X POST http://localhost:8000/api/search \
  -H "Content-Type: application/json" \
  -d '{"query":"调价审批","scenario":"pricing","user_role":"operator"}'

# 3. 脱敏测试
curl -X POST http://localhost:8000/api/desensitize \
  -H "Content-Type: application/json" \
  -d '{"raw_text":"成本23元，毛利红线35%","user_role":"customer_service","knowledge_types":["finance_knowledge"]}'
```

---

## 2. 系统架构概览

```
┌─────────────────────────────────────────────────┐
│                   客户端                          │
│         仪表盘 / Swagger / 外部系统               │
└─────────────────┬───────────────────────────────┘
                  │ HTTP REST
┌─────────────────▼───────────────────────────────┐
│              FastAPI 应用层                       │
│  ┌──────────┬──────────┬──────────┬──────────┐  │
│  │ /search  │/knowledge│/lifecycle│/desensitize│ │
│  └────┬─────┴────┬─────┴────┬─────┴─────┬────┘  │
└───────┼──────────┼──────────┼───────────┼───────┘
        │          │          │           │
┌───────▼──────────▼──────────▼───────────▼───────┐
│              服务层 (Services)                    │
│  ┌──────────────┐ ┌──────────┐ ┌─────────────┐  │
│  │ MergeRanker  │ │Lifecycle │ │Desensitizer │  │
│  │ 跨库加权检索  │ │  管理器   │ │  脱敏管道    │  │
│  └──────┬───────┘ └────┬─────┘ └──────┬──────┘  │
└─────────┼──────────────┼──────────────┼─────────┘
          │              │              │
┌─────────▼──────────────▼──────────────▼─────────┐
│               核心层 (Core)                       │
│  ┌──────────┐ ┌───────────┐ ┌───────────────┐   │
│  │ConfigLoad│ │Embedding  │ │ ChromaStore   │   │
│  │ 配置管理  │ │ 向量化服务 │ │  向量库客户端  │   │
│  └──────────┘ └───────────┘ └───────┬───────┘   │
└──────────────────────────────────────┼──────────┘
                                       │
┌──────────────────────────────────────▼──────────┐
│        ChromaDB (8 个 Collection)                │
│  company_rules  brand_info  finance_knowledge   │
│  product_knowledge  work_sop  platform_rules    │
│  agent_rules  decision_review                    │
└─────────────────────────────────────────────────┘
```

### 两种运行模式

| 模式 | 配置 | 说明 |
|------|------|------|
| **Demo 模式** | `demo_mode: true` | 数据存内存，重启后消失，适合开发测试 |
| **持久化模式** | `demo_mode: false` | 数据存磁盘 `./chroma_data/`，持久保留 |

---

## 3. API 完整参考

### 3.1 健康检查

**GET** `/api/health`

返回：
```json
{
  "status": "ok",
  "demo_mode": true,
  "collections": ["company_rules", "brand_info", "finance_knowledge",
                   "product_knowledge", "work_sop", "platform_rules",
                   "agent_rules", "decision_review"]
}
```

---

### 3.2 知识条目 CRUD

#### 创建知识条目
**POST** `/api/knowledge`

请求体：
```json
{
  "collection": "product_knowledge",
  "knowledge_type": "product_selling_point",
  "content": "巴拉巴拉夏季连衣裙：A类纯棉面料，适用3-8岁，售价39.9元",
  "shop_id": "pdd_balabala",
  "brand": "balabala",
  "platform": "pdd",
  "department": "operation",
  "permission_level": "normal",
  "owner_department": "商品部",
  "source_type": "manual",
  "source_id": "doc_123",
  "risk_level": "low",
  "valid_until": "2026-12-31"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `collection` | string | 是 | 目标库名（8 选 1） |
| `knowledge_type` | string | 是 | 知识类型，如 `product_selling_point`、`margin_rule` |
| `content` | string | 是 | 知识文本内容 |
| `shop_id` | string | 否 | 店铺标识，如 `pdd_balabala` |
| `brand` | string | 否 | 品牌名：`balabala`、`minibala`、`xizhilang`、`mediheal` |
| `platform` | string | 否 | 平台：`pdd`、`tmall`、`taobao`、`dewu` |
| `permission_level` | enum | 否 | `normal` / `sensitive` / `restricted` |
| `source_type` | enum | 否 | `manual` / `erp` / `platform` / `meeting` / `boss_decision` |
| `risk_level` | enum | 否 | `low` / `medium` / `high` / `critical` |
| `valid_until` | string | 否 | 有效期截止日期（ISO 格式） |

返回：
```json
{
  "knowledge_id": "a8755541-1a6c-4e3d-b891-...",
  "status": "active",
  "message": "知识条目已创建"
}
```

#### 获取单个知识条目
**GET** `/api/knowledge/{knowledge_id}?collection=product_knowledge`

> 注意：必须指定 `collection` 参数，因为不同 collection 内 ID 可能重复。

#### 更新知识条目
**PUT** `/api/knowledge/{knowledge_id}?collection=product_knowledge`

请求体（所有字段可选）：
```json
{
  "content": "更新后的内容",
  "status": "inactive",
  "permission_level": "sensitive",
  "risk_level": "high",
  "valid_until": "2027-01-01",
  "version": 2
}
```

#### 删除知识条目（软删除）
**DELETE** `/api/knowledge/{knowledge_id}?collection=product_knowledge`

条目状态变为 `inactive`，不再被默认检索，但数据保留。

---

### 3.3 跨库检索

**POST** `/api/search`

请求体：
```json
{
  "query": "巴拉巴拉商品能打折吗",
  "scenario": "pricing",
  "user_role": "operator",
  "top_k": 10,
  "filters": {
    "brand": "balabala",
    "status": "active"
  }
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `query` | string | 是 | 检索查询文本 |
| `scenario` | string | 否 | 场景名（默认 `general`） |
| `user_role` | string | 否 | 用户角色（默认 `operator`） |
| `top_k` | int | 否 | 返回结果数（默认 20） |
| `filters` | object | 否 | metadata 过滤条件 |

**可用场景**：

| 场景名 | 适用情况 |
|--------|----------|
| `pricing` | 定价、调价决策 |
| `customer_service` | 客服回复、商品咨询 |
| `finance` | 对账、结算、成本分析 |
| `platform_inquiry` | 平台活动规则、违规处罚咨询 |
| `agent_execution` | Agent 判断是否自动执行某动作 |
| `product_info` | 查询商品资料、卖点、规格 |
| `general` | 通用知识检索（默认） |

**可用角色**：`admin`、`boss`、`finance`、`manager`、`operator`、`customer_service`、`visual_designer`、`viewer`

返回：
```json
{
  "query": "巴拉巴拉商品能打折吗",
  "scenario": "pricing",
  "user_role": "operator",
  "output_level": 3,
  "total_hits": 4,
  "collection_breakdown": {
    "agent_rules": 1,
    "finance_knowledge": 1,
    "decision_review": 1,
    "platform_rules": 1
  },
  "results": [
    {
      "knowledge_id": "ab4a00ca...",
      "collection": "agent_rules",
      "content": "Agent执行规则：自动改价仅限毛利>=35%且调价幅度<=5%...",
      "score": 5.0,
      "raw_score": 1.0,
      "weight": 5,
      "metadata": { "status": "active", "risk_level": "high" }
    },
    {
      "knowledge_id": "1a929c34...",
      "collection": "finance_knowledge",
      "content": "财务规则：全品牌毛利红线为35%...",
      "score": 4.0,
      "raw_score": 1.0,
      "weight": 4,
      "metadata": { "status": "active", "risk_level": "critical" }
    }
  ]
}
```

**关键解读**：
- `score` = 库权重 × 归一化后的库内相似度，用于跨库排序
- `collection_breakdown` 显示各库的命中分布
- 结果按 `score` 降序排列

---

### 3.4 场景查询

**GET** `/api/scenarios`

返回所有可用场景及其描述和权重配置。

---

### 3.5 脱敏处理

**POST** `/api/desensitize`

请求体：
```json
{
  "raw_text": "不能打折。成本23元，当前售价29元，毛利红线35%，实际毛利20.7%。",
  "user_role": "customer_service",
  "knowledge_types": ["finance_knowledge", "product_knowledge"]
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `raw_text` | string | 是 | 待脱敏的原始文本 |
| `user_role` | string | 是 | 用户角色 |
| `knowledge_types` | string[] | 是 | 涉及的知识类型（影响权限判断） |

返回：
```json
{
  "output_text": "不能打折。\n摘要：不满足毛利要求。",
  "output_level": 2,
  "stripped_fields": ["numbers", "full_context"],
  "censored_words": ["毛利", "成本", "红线"],
  "retry_count": 2,
  "blocked": false
}
```

**输出粒度等级**：

| 等级 | 含义 | 可见内容 | 示例输出 |
|------|------|----------|----------|
| L0 | 无权限 | 无 | "内容包含敏感信息，已拦截" |
| L1 | 仅结论 | 判断结果 | "不能打折" |
| L2 | 摘要 | 大致原因，无数字 | "不满足毛利要求" |
| L3 | 含数值 | 具体数字 | "毛利红线35%，当前毛利20.7%" |
| L4 | 完整 | 全部内容 | 含供应商、成本等全部信息 |

#### 权限查询

**GET** `/api/desensitize/roles` — 列出所有角色的权限配置

**GET** `/api/desensitize/forbidden-words` — 列出所有禁词

**GET** `/api/desensitize/levels` — 列出粒度等级定义

---

### 3.6 生命周期管理

#### ERP Webhook（商品状态变更）
**POST** `/api/lifecycle/webhook/erp`

```json
{
  "product_id": "SKU-BL-2024-099",
  "collection": "product_knowledge",
  "content": "新品：冬季加绒卫衣，成本45元，售价89元",
  "event": "product_created",
  "metadata": { "brand": "balabala", "platform": "pdd" }
}
```

| event 值 | 行为 |
|----------|------|
| `product_created` | 新建知识条目 |
| `product_updated` | 新建知识条目（新版本）|
| `product_deleted` | 标记所有关联条目为 `inactive` |
| `product_offline` | 标记所有关联条目为 `inactive` |

#### 平台爬取结果入库
**POST** `/api/lifecycle/crawl-result`

```json
{
  "platform": "pdd",
  "rule_id": "pdd_618_2026",
  "content": "拼多多618活动规则：报名截止5月25日...",
  "source_url": "https://mms.pinduoduo.com/activity/618",
  "effective_date": "2026-05-20"
}
```

行为：查找旧版本 → 标记为 `superseded` → 插入新版本。

#### 老板决策入库
**POST** `/api/lifecycle/boss-decision`

```json
{
  "content": "下月起所有童装毛利红线从35%提高到40%",
  "collection": "decision_review",
  "owner": "张总",
  "metadata": { "summary": "价格策略调整" }
}
```

条目状态为 `unverified`，需在 24 小时内确认，否则自动归档。

#### 续期
**POST** `/api/lifecycle/renew`

```json
{
  "collection": "work_sop",
  "knowledge_id": "c7dfa9c5..."
}
```

续期规则：
- 每次续期延长 30 天
- 最多续期 3 次
- 超过 3 次自动标记 `expired`，需人工审核

#### 即将过期查询
**GET** `/api/lifecycle/expiring?days=7`

返回 7 天内即将过期的所有条目。

#### 清理任务
**POST** `/api/lifecycle/trigger-cleanup`

执行动作：
- 将 `expired` 超过 90 天的条目归档（`archived`）
- 将 `valid_until` 已过的 `active` 条目标记为 `expired`
- 将超过 24 小时未确认的 `unverified` 条目归档

#### 生命周期规则查询
**GET** `/api/lifecycle/rules`

---

## 4. 三大核心机制详解

### 4.1 机制一：跨库检索合并排序

**问题**：一条定价查询需要同时检索 5 个库，不同库的相似度分数不可直接比较，且不同库的业务重要性不同。

**方案**：场景驱动的权重矩阵 + 库内归一化 + 硬下限保护。

**计算流程**：
```
输入：query="巴拉巴拉能打折吗", scenario="pricing"

Step 1: 查权重矩阵
  pricing 场景权重: {
    agent_rules: 5,
    finance_knowledge: 4,
    product_knowledge: 3,
    decision_review: 2,
    platform_rules: 1
  }

Step 2: 硬下限检查
  finance_knowledge 下限=3 → 当前 4 >= 3 ✓
  agent_rules 下限=2 → 当前 5 >= 2 ✓

Step 3: 并行检索各库（各取 top-10）
  agent_rules 结果: [{id, document, distance: 0.92}, ...]
  finance_knowledge 结果: [{id, document, distance: 0.85}, ...]
  ...

Step 4: 库内归一化 [0,1]
  agent_rules 归一化后: 最高 1.0, 最低 0.0
  finance_knowledge 归一化后: 最高 1.0, 最低 0.0

Step 5: 加权合并
  final_score = library_weight × normalized_score
  例: agent_rules 某条 = 5 × 1.0 = 5.0
      finance 某条 = 4 × 1.0 = 4.0

Step 6: 全局降序排列，返回 top-K
```

**配置位置**：`config/collection_weights.yaml`

**添加新场景**：
```yaml
scenarios:
  new_scenario:
    description: "新场景描述"
    weights:
      collection_a: 5
      collection_b: 3
    hard_lower_limits:
      collection_a: 2
```

---

### 4.2 机制二：脱敏粒度控制

**问题**：同一份检索结果，客服只能看结论不能看毛利数字，财务却能看全部细节。

**方案**：L0-L4 五级粒度 + 角色×知识类型矩阵 + 禁词过滤。

**处理管道**：
```
原始文本: "不能打折。成本23元，毛利红线35%。"
    │
    ▼
Stage 1 — 结构化提取
    {
      conclusion: "不能打折",
      summary: "不满足毛利要求",
      numbers: "成本23元，毛利红线35%",
      full_context: "完整内容..."
    }
    │
    ▼
Stage 2 — 权限裁剪
    角色 = customer_service
    最大粒度 = L2（摘要）
    → 移除 numbers 和 full_context
    → 输出: "不能打折。不满足毛利要求。"
    │
    ▼
Stage 3 — 禁词扫描
    禁词表: [毛利, 成本, 进价, 红线, ...]
    → 命中: "毛利"
    → L2 角色: 移除含禁词句子并重写
    → 最终输出: "不能打折。"
```

**各角色默认粒度**：

| 角色 | 财务知识 | 商品知识 | 品牌信息 | SOP | 决策复盘 |
|------|----------|----------|----------|-----|----------|
| admin | L4 | L4 | L4 | L4 | L4 |
| boss | L4 | L4 | L4 | L4 | L4 |
| finance | L4 | L2 | L2 | L3 | L3 |
| manager | L2 | L3 | L3 | L3 | L3 |
| operator | L1 | L3 | L3 | L3 | L2 |
| customer_service | L0 | L2 | L2 | L3 | L0 |
| visual_designer | L0 | L2 | L3 | L2 | L1 |
| viewer | L0 | L1 | L1 | L1 | L0 |

**配置位置**：`config/role_permissions.yaml`

---

### 4.3 机制三：知识生命周期管理

**问题**：商品下架后知识不更新、平台规则过期后仍在检索、老板口头决策无追踪。

**方案**：按知识来源的差异化触发机制。

#### 四种来源的处理方式

```
来源: ERP同步
触发: Webhook（商品状态变更）
┌──────────────────────────────────┐
│ product_created → 新建 active    │
│ product_updated → 新建 active    │
│ product_offline → 标记 inactive  │
│ product_deleted → 标记 inactive  │
└──────────────────────────────────┘

来源: 平台规则爬取
触发: 定时爬取 + 新版本发现
┌──────────────────────────────────┐
│ 新版本入库                        │
│ 查找旧版本 → 标记 superseded     │
│ 支持续期（最多3次×30天）         │
└──────────────────────────────────┘

来源: 会议/钉钉决策
触发: 人工提炼入库
┌──────────────────────────────────┐
│ 必须填写 valid_until             │
│ 到期前7天通知 owner              │
│ 支持续期（最多3次）              │
│ 超过续期上限 → expired → 需审核  │
└──────────────────────────────────┘

来源: 老板口头决策
触发: 人工录入
┌──────────────────────────────────┐
│ 入库状态 = unverified            │
│ 24h 倒计时                       │
│ 超时未确认 → archived            │
│ 确认后 → active                  │
└──────────────────────────────────┘
```

#### 清理任务执行周期

每小时执行一次（可配置）：
1. 扫描 `valid_until < now()` 的 `active` 条目 → 标记 `expired`
2. 扫描 `expired` 超过 90 天的条目 → 标记 `archived`
3. 扫描 `unverified` 超过 24h 的条目 → 标记 `archived`

---

## 5. 配置指南

所有配置文件位于 `config/` 目录，修改后无需重启（调用 `ConfigLoader().reload()` 或重启服务）。

### 5.1 settings.yaml — 全局配置

```yaml
app:
  host: "0.0.0.0"          # 监听地址
  port: 8000               # 端口
  demo_mode: true          # true=内存模式, false=持久化
  debug: true              # 热重载

embedding:
  model_name: "shibing624/text2vec-base-chinese"  # 可换 text2vec-large-chinese
  device: "cpu"            # cpu / cuda
  batch_size: 32

chromadb:
  persist_path: "./chroma_data"   # 持久化路径（demo_mode=false 时生效）
  collection_names:               # 知识库列表
    - company_rules
    - brand_info
    - finance_knowledge
    - product_knowledge
    - work_sop
    - platform_rules
    - agent_rules
    - decision_review

retrieval:
  default_top_k: 10        # 每个库默认检索数
  final_top_k: 20          # 最终返回数
  min_similarity: 0.3      # 最低相似度阈值
```

### 5.2 collection_weights.yaml — 场景权重

定义不同检索场景下各库的权重和硬下限。修改后新的检索请求立即生效。

### 5.3 role_permissions.yaml — 权限矩阵

- `defaults.*`：默认最大粒度
- `overrides.<知识类型>`：覆盖特定知识类型的粒度
- `forbidden_words`：禁词表，按类别组织

### 5.4 lifecycle_rules.yaml — 生命周期规则

配置各来源类型的过期、续期、验证规则。

---

## 6. 仪表盘使用

仪表盘是一个单页 HTML 应用，无需构建，直接通过浏览器访问 `http://localhost:8000/`。

### 6.1 检索测试标签
- 输入查询文本
- 选择场景和角色
- 点击"检索"查看跨库加权结果
- 结果中显示每个条目的来源库、权重和得分

### 6.2 知识管理标签
- 创建知识条目：填写元数据 + 内容
- "填充8个库的演示数据"按钮：一键 seed 测试数据
- 目前通过 API 进行更新/删除

### 6.3 生命周期标签
- ERP Webhook 模拟
- 老板决策入库
- 查询即将过期条目
- 手动触发清理

### 6.4 脱敏测试标签
- 输入原始文本
- 选择角色和知识类型
- 查看不同角色的输出差异

### 6.5 配置查看标签
- 查看当前场景权重矩阵
- 查看角色权限配置
- 查看系统状态
- 查看禁词列表

---

## 7. 场景示例

### 示例 1：运营询问定价

```bash
curl -X POST http://localhost:8000/api/search \
  -H "Content-Type: application/json" \
  -d '{
    "query": "巴拉巴拉童装连衣裙能打折吗",
    "scenario": "pricing",
    "user_role": "operator"
  }'
```

系统行为：
1. 识别为 `pricing` 场景
2. 按权重检索：agent_rules(5) → finance_knowledge(4) → product_knowledge(3) → decision_review(2) → platform_rules(1)
3. 合并排序后返回
4. operator 角色能看到 L3 粒度（含数值，不含完整上下文）

### 示例 2：客服问商品

```bash
curl -X POST http://localhost:8000/api/search \
  -H "Content-Type: application/json" \
  -d '{
    "query": "连衣裙用什么面料",
    "scenario": "customer_service",
    "user_role": "customer_service"
  }'
```

系统行为：
1. 按 `customer_service` 场景权重检索
2. customer_service 角色只能看 L0-L2：
   - 财务知识 → L0（完全不可见）
   - 商品知识 → L2（含品牌卖点，但不含成本/毛利数字）

### 示例 3：财务查询对账规则

```bash
curl -X POST http://localhost:8000/api/search \
  -H "Content-Type: application/json" \
  -d '{
    "query": "平台扣点怎么算",
    "scenario": "finance",
    "user_role": "finance"
  }'
```

系统行为：
1. 按 `finance` 场景权重检索
2. finance 角色对财务知识有 L4 完整权限
3. 其他库降级但可见

### 示例 4：平台规则更新

```bash
# 爬虫发现新版本
curl -X POST http://localhost:8000/api/lifecycle/crawl-result \
  -H "Content-Type: application/json" \
  -d '{
    "platform": "pdd",
    "rule_id": "pdd_618_2026",
    "content": "拼多多618活动规则更新：报名截止延长至5月28日",
    "source_url": "https://mms.pinduoduo.com/activity/618_v2",
    "effective_date": "2026-05-20"
  }'

# 响应
{
  "action": "created_new_version",
  "knowledge_id": "crawl_pdd_...",
  "superseded_count": 1
}
```

---

## 8. 运维与调试

### 8.1 查看日志

服务日志输出到 stdout，包含：
- embedding 模型加载状态
- ChromaDB 初始化状态
- 每次 API 请求的状态码

### 8.2 从 Demo 模式迁移到持久化

1. 停止服务
2. 修改 `config/settings.yaml`：
   ```yaml
   app:
     demo_mode: false
   chromadb:
     persist_path: "./chroma_data"  # 数据将存到此处
   ```
3. 重新启动：`python run.py`
4. 数据目录 `chroma_data/` 将被创建

### 8.3 热重载配置

修改 YAML 配置文件后，可通过以下方式使其生效：
- **方法一**：重启服务（推荐）
- **方法二**：调用 `ConfigLoader().reload()`（代码内）

### 8.4 添加新的知识库

1. 在 `config/settings.yaml` 的 `collection_names` 中添加新库名
2. 在 `config/collection_weights.yaml` 中为新库配置场景权重
3. 重启服务

### 8.5 常见问题

| 问题 | 原因 | 解决 |
|------|------|------|
| 启动时长时间卡住 | 首次下载 embedding 模型 | 等待 1-2 分钟，模型约 400MB |
| `Internal Server Error` | 可能传入了错误的数据格式 | 检查 collection 名拼写，查看日志 |
| 检索结果为空 | 该库未写入数据 / 相似度低于阈值 | 先通过 `/api/knowledge` 写入数据 |
| 禁词漏过 | 禁词表未覆盖该词汇 | 在 `role_permissions.yaml` 中添加 |
| 端口被占用 | 已有 Python 进程占用 8000 | `taskkill /F /IM python.exe` 后重启 |

### 8.6 性能建议

- **Demo 模式**：数据存内存，适合 < 1000 条知识的开发测试
- **持久化模式**：适合更大规模，ChromaDB 基于 DuckDB/Parquet
- **Embedding 模型**：text2vec-base-chinese 平衡速度与质量；若精度优先可换 `text2vec-large-chinese`
- **GPU 加速**：修改 `settings.yaml` 中 `device: "cuda"`（需安装 CUDA 版 PyTorch）
