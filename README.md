# 会员空间平台 · 后台节目管理接口（S6-POD-011）

面向内容运营后台的节目（Podcast Episode）管理 API：列表筛选、创建、详情、编辑、软删除，以及章节 / 嘉宾 / 相关推荐三张子表的整体替换，外加「已发布内容只许改摘要与推荐且必须留痕」的写保护与审计。

技术栈：Python 3.11 · FastAPI 0.115 · SQLAlchemy 2.0（同步 Session）· Alembic · PostgreSQL 16 · Pydantic v2。

## 1. 目录

```
app/
  config.py          环境变量与 DSN 校验（拒绝非 PostgreSQL，无 SQLite 回退）
  db.py              Engine / SessionFactory
  errors.py          统一错误信封 {detail: {code, message, ...}}
  iam_stub.py        S2-IAM 桩：从网关注入的请求头解析身份（唯一集成点）
  permissions.py     角色 -> 动作矩阵（文档与测试的唯一代码口径）
  models.py          7 张表：episodes / chapters / guests / related_items /
                     authorizations / flags / audit_logs
  schemas.py         请求与响应模型（column <-> column_key 别名）
  audit.py           审计写入与 utcnow
  services/          业务：筛选、状态机、审计、聚合、章节校验
  routers/           HTTP 层：/api/admin/podcast/episodes 与 /healthz
alembic/             迁移（初始版本 69f004843998）
tests/               103 个用例，全部对真实 PostgreSQL 16 运行
docs/                权限矩阵、接口手册
evidence/            本次交付的原始证据（迁移、测试、版本、拒绝 SQLite）
openapi.json         导出的 OpenAPI 3.1 契约
```

## 2. 运行

```bash
python -m venv .venv
. .venv/Scripts/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 必须指向一个真实的 PostgreSQL 16 实例；不提供任何默认值
export DATABASE_URL='postgresql+psycopg://USER:PASS@DBHOST:5432/DBNAME'   # 换成目标实例的真实四段

alembic upgrade head
alembic current                     # 期望：69f004843998 (head)
python -m pytest -v -s              # 103 passed
uvicorn app.main:app --port 8000    # 可选：起服务后用 /docs 手工点
```

`app/config.py` 只接受 `postgresql+psycopg://` 或 `postgresql://` 前缀的 DSN；写成 `sqlite:///...` 会直接 `ConfigError` 退出，而不是悄悄换后端跑绿。测试套件的 `conftest.py` 在会话开始时断言 `select version()` 以 `PostgreSQL 16` 开头且 `alembic_version` 非空，因此「用 SQLite 冒充」在第一步就会失败。

## 3. 接口

| 方法 | 路径 | 作用 | 权限 |
| --- | --- | --- | --- |
| GET | `/api/admin/podcast/episodes` | 列表：栏目 / 状态 / 制作阶段 / 负责人 / 关键词 / 发布时间区间，固定每页 20 | viewer+ |
| POST | `/api/admin/podcast/episodes` | 创建（默认 draft） | editor+ |
| GET | `/api/admin/podcast/episodes/{id}` | 详情：章节、嘉宾、相关推荐、授权汇总、open 标红数 | viewer+ |
| PATCH | `/api/admin/podcast/episodes/{id}` | 局部更新；已发布只允许 summary | editor+ |
| DELETE | `/api/admin/podcast/episodes/{id}` | 软删除，仅 draft | editor+ |
| PUT | `/api/admin/podcast/episodes/{id}/chapters` | 整体替换章节（先校验，失败不改动） | editor+ |
| PUT | `/api/admin/podcast/episodes/{id}/guests` | 整体替换嘉宾 | editor+ |
| PUT | `/api/admin/podcast/episodes/{id}/related-items` | 整体替换相关推荐（已发布也可改，写审计） | editor+ |

角色与逐格状态码见 [docs/PERMISSION_MATRIX.md](docs/PERMISSION_MATRIX.md)；请求 / 响应样例与错误码见 [docs/API.md](docs/API.md)；机器可读契约见 `openapi.json`。

### 错误信封

```json
{"detail": {"code": "published_field_locked", "message": "已发布节目只允许修改 summary 与相关推荐", "fields": ["title"]}}
```

## 4. 关键设计

- **状态机**：`draft → staff_review → published → offline → published`，`published/offline → draft` 为退回；非法流转 409 `status_transition_invalid`。
- **提交与发布拆权**：`episode:submit`（editor 可）与 `episode:publish`（仅 admin）是两个动作，因此编辑能送审但发布不了。
- **已发布写保护**：只允许 `summary`、相关推荐与 `status`；其它字段 409 `published_field_locked`，多字段请求整单拒绝，不会部分生效。下架态进一步锁死内容，只有 `status` 可动。
- **审计一字段一行**：`podcast_audit_logs(action, field_name, old_value, new_value, actor_id, org_id, request_id)`。同值不写行，所以「改一次 summary = 审计 +1」可以精确断言。
- **软删除**：`deleted_at`；所有读写都带 `org_id` 与 `deleted_at is null`，跨 org / 已删 / 不存在统一 404 `episode_not_found`，不泄漏存在性；角色判定先于存在性判定，无角色调用方连「id 是否存在」都拿不到。
- **整体替换用显式 DELETE + flush 再 INSERT**：`(episode_id, position)` 上有唯一约束，靠 ORM 集合级联在同一 flush 里删除并插入会撞顺序；先删后插语义也更贴近「整体替换」。
- **章节校验独立成服务**：区间非负、`end > start`、不越 `duration_seconds`、按开始时间排序后不得重叠、最多 60 章；任一条不过返回 422 `chapter_validation_failed` 并附 `errors[].index`，原数据不动。
- **授权与标红是读聚合**：`podcast_episode_authorizations` / `podcast_episode_flags` 由授权模块和 QA 模块写入（其它工单），本单只做汇总：授权 `overall ∈ {cleared, incomplete, missing}`，`open_red_flags` 只数 `severity=red and status=open`。
- **状态用字符串 + CHECK** 而非 PG ENUM：加值走普通迁移，不需要 `ALTER TYPE`。

## 5. 已知缺口

1. **S2-IAM 是桩**：`app/iam_stub.py` 信任网关注入的 `X-Actor-Id / X-Org-Id / X-Site-Id / X-Roles`，接口自身不验签、不查角色表。接入真实 IAM 时只需替换 `load_identity`，路由与测试无需改动；但在此之前，任何能直连服务的人都能伪造头，必须部署在网关之后。
2. **授权模块与 QA 模块未实现**：本单只读取它们留下的行；授权状态变更为空表时汇总恒为 `missing`，属预期。
3. **无并发编辑保护**：没有 `If-Match` / 版本号，两个编辑同时 PATCH 以后写者为准；审计能查出发生过什么，但不能阻止覆盖。
4. **章节校验不含内容合规**：只做时间轴与数量校验，不做敏感词、口播稿一致性检查。
5. **列表只有精确筛选与关键词**，没有排序参数（固定按 `updated_at` 倒序）与导出；每页 20 是硬编码常量 `EPISODE_PAGE_SIZE`，不支持前端自定义。
6. **未做归档与历史版本**：软删行永久保留，暂无清理策略；审计只增不删，无分区。

## 6. 证据

`evidence/` 下是本次交付跑出来的原始输出（纯文本日志，由命令直接捕获）：

| 文件 | 内容 |
| --- | --- |
| `01_environment.log` | Python / 关键依赖版本、PostgreSQL 16 版本、pgvector 版本 |
| `02_migrate.log` | `alembic upgrade head` 与 `alembic current` 输出 |
| `03_pytest_full.log` | 全量 pytest（`-v -s`，含每格权限矩阵的 PASS 行） |
| `04_pg_refusal.log` | 把 DSN 换成 SQLite 时的拒绝输出（证明没有回退） |
| `05_openapi_export.log` | `openapi.json` 的导出与路径计数 |

复现方式见 `docs/API.md` 末尾的「验收命令」。

