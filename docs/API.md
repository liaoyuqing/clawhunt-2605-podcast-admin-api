# 接口手册

所有接口前缀 `/api/admin/podcast/episodes`，请求与响应均为 JSON；时间一律 ISO 8601 带时区。错误统一为 `{"detail": {"code": ..., "message": ..., ...}}`。

身份头（由 IAM 网关注入，本单以桩实现）：`X-Actor-Id`、`X-Org-Id`（必填 UUID）、`X-Site-Id`（可选）、`X-Roles`（逗号分隔）、`X-Request-Id`（可选，写入审计）。

## 1. 列表 `GET /api/admin/podcast/episodes`

查询参数：

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `column` | string(≤64) | 栏目，精确匹配 |
| `status` | `draft` / `staff_review` / `published` / `offline` | 状态 |
| `production_stage` | `planning` / `recording` / `editing` / `review` / `ready` | 制作阶段 |
| `owner_staff_id` | UUID | 负责编导 |
| `site_id` | UUID | 站点 |
| `q` | string(≤100) | 关键词，匹配标题或摘要（`%`、`_`、`\` 按字面处理） |
| `publish_from` / `publish_to` | datetime | 发布时间闭区间；`from > to` 返回 422 `publish_range_invalid` |
| `page` | int ≥ 1 | 页码，默认 1；每页固定 20，`page_size` 参数不存在（传了也被忽略） |

响应：

```json
{
  "items": [{"id": "...", "column": "founder_story", "status": "draft", "title": "...", "open_red_flags": 0, "updated_at": "2026-12-06T04:00:00+00:00"}],
  "total": 25,
  "page": 1,
  "page_size": 20,
  "pages": 2
}
```

固定按 `updated_at` 倒序；超出末页返回空 `items` 但 `total` 不变。

## 2. 创建 `POST /api/admin/podcast/episodes`

```json
{"column": "founder_story", "title": "产业资源连接", "summary": "一句话简介", "production_stage": "planning"}
```

`status` 只接受 `draft` / `staff_review`（后者需要 `episode:submit`，即 editor 及以上）。`org_id` 可选，若传入且与身份不一致返回 403 `org_mismatch`。成功 201，带 `Location` 头与完整详情。

字段约束：`title` 1–200 字符且不可全空白、`summary` ≤600、`description` ≤5000、`duration_seconds > 0`；未知字段 422。

## 3. 详情 `GET /api/admin/podcast/episodes/{id}`

返回列表字段 + `description`、`duration_seconds`、`offline_at`、`created_at/by`、`updated_by`、`reviewed_by/at`、`deleted_at`，以及：

```json
{
  "chapters": [{"position": 1, "title": "开场", "start_seconds": 0, "end_seconds": 59}],
  "guests": [{"position": 1, "name": "嘉宾甲", "title": "创始人", "is_primary": true}],
  "related_items": [{"position": 1, "target_type": "episode", "target_id": "...", "title": "关联节目"}],
  "authorization": {"total": 2, "granted": 1, "pending": 1, "expired": 0, "rejected": 0, "overall": "incomplete", "items": [{"scope": "audio", "status": "granted", "expires_at": null}]},
  "open_red_flags": 2,
  "flags": [{"code": "missing_consent", "severity": "red", "status": "open", "message": "...", "created_at": "..."}]
}
```

`authorization.overall`：无记录 `missing`；全部 `granted` 为 `cleared`；存在 `pending/expired/rejected` 为 `incomplete`。`open_red_flags` 只统计 `severity=red` 且 `status=open` 的条数，列表项也带这个数字。

## 4. 更新 `PATCH /api/admin/podcast/episodes/{id}`

可改：`column`、`title`、`summary`、`description`、`production_stage`、`status`、`owner_staff_id`、`duration_seconds`、`publish_at`。空对象、未知字段 422。

- `draft` / `staff_review`：内容可改；`status` 可提交审核（`staff_review`）或发布（`published`，需 admin）。
- `published`：只允许 `summary`，其它字段 409 `published_field_locked`，多字段整单拒绝。
- `offline`：只允许 `status`，其它字段 409 `offline_field_locked`。
- 状态目标须在允许集合内，否则 409 `status_transition_invalid`（响应带 `current` / `target` / `allowed`）。

每次改动按字段写审计，值未变不写行。

## 5. 删除 `DELETE /api/admin/podcast/episodes/{id}`

仅 `draft` 可删，成功 204 无正文；其它状态 409 `episode_delete_conflict`。软删除：写 `deleted_at` 并落 `episode.delete` 审计，之后对该 id 一律 404。

## 6. 章节 `PUT /api/admin/podcast/episodes/{id}/chapters`

```json
{"chapters": [{"title": "开场", "start_seconds": 0, "end_seconds": 59, "summary": null}]}
```

整体替换：旧章节全部删除，按数组顺序写入 `position = 1..n`；传空数组即清空。校验规则：`start ≥ 0`、`end > start`、`end ≤ duration_seconds`（若已填时长）、按开始时间排序后互不重叠、最多 60 条。失败返回 422 `chapter_validation_failed`，`errors[]` 给出 `index` 与 `code`（`chapter_overlap` / `chapter_out_of_range` / `chapter_range_invalid` 等），数据库不做任何改动。

## 7. 嘉宾 `PUT /api/admin/podcast/episodes/{id}/guests`

```json
{"guests": [{"name": "嘉宾甲", "title": "创始人", "organization": "虚构科技", "bio": "...", "is_primary": true}]}
```

整体替换，`position` 按数组顺序；`name` 必填（1–120），`is_primary` 缺省 false。

## 8. 相关推荐 `PUT /api/admin/podcast/episodes/{id}/related-items`

```json
{"related_items": [
  {"target_type": "episode", "target_id": "<uuid>", "title": "关联节目"},
  {"target_type": "external_link", "url": "https://example.com/report", "title": "外部报告"}
]}
```

`target_type=episode/article` 必须给 `target_id`，`external_link` 必须给 `url`（http/https），否则 422。整体替换；**已发布也可修改**，并写 `episode.related_items.replace` 审计（新旧值都是 JSON 快照）。

## 9. 错误码

| HTTP | code | 场景 |
| --- | --- | --- |
| 401 | `identity_required` / `identity_invalid` | 身份头缺失 / 非 UUID |
| 403 | `role_forbidden` | 角色不匹配（带 `action`、`required_roles`） |
| 403 | `org_mismatch` | 创建时 `org_id` 与身份不一致 |
| 404 | `episode_not_found` | 不存在 / 跨 org / 已软删（三者不区分） |
| 409 | `published_field_locked` | 已发布改了 summary 以外的字段 |
| 409 | `offline_field_locked` | 已下架改了 status 以外的字段 |
| 409 | `status_transition_invalid` | 状态流转不允许 |
| 409 | `episode_delete_conflict` | 非 draft 删除 |
| 409 | `episode_state_locked` | 非 draft/staff_review 改章节或嘉宾 |
| 422 | `chapter_validation_failed` | 章节校验失败（带 `errors[]`） |
| 422 | `publish_range_invalid` | `publish_from > publish_to` |
| 422 | `empty_update` / `field_not_supported` / `field_not_nullable` | PATCH 语义错误 |
| 422 | Pydantic 校验 | 字段类型 / 长度 / 枚举 / 未知字段 |

## 10. 验收命令

```bash
# 0. 环境自检（另附脚本输出，见 evidence/01_environment.log）
python -V && pip show fastapi sqlalchemy alembic psycopg pydantic pytest | grep -E '^(Name|Version)'

# 1. 迁移
alembic upgrade head
alembic current                       # 期望 69f004843998 (head)

# 2. 全量测试（含权限矩阵逐格 PASS 打印）
python -m pytest -v -s

# 3. 只跑三条 AC
python -m pytest tests/test_permission_matrix.py -v -s
python -m pytest tests/test_org_isolation.py -v -s
python -m pytest tests/test_published_state.py -v -s

# 4. 契约导出
python -c "import json, app.main; print(len(app.main.app.openapi()['paths']))"
```
