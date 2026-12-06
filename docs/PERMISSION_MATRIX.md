# 后台节目管理接口 · 权限矩阵

本文件是权限的唯一文档口径，与 `app/permissions.py`（代码）、`tests/test_permission_matrix.py`（测试）三者一一对应。测试会直接解析本文件的表格并逐格执行接口调用，因此**改动本表等于改动验收口径**。

## 1. 角色

| 角色 | 来源 | 能力概述 |
| --- | --- | --- |
| `podcast_viewer` | S2-IAM（本单以桩实现） | 只读：列表、详情 |
| `podcast_editor` | S2-IAM（本单以桩实现） | 创建节目；编辑 `draft` / `staff_review` 状态的内容；提交审核 |
| `podcast_admin` | S2-IAM（本单以桩实现） | 编辑全部能力 + 审核、发布、下架、退回草稿 |
| `none` | —— | 已登录但没有任何 podcast 角色，所有接口 403 |

多个角色用逗号分隔放在 `X-Roles` 里时按**并集**计算；身份头由 IAM 网关注入，接口本身不做登录态解析（见 `app/iam_stub.py`）。

## 2. 接口 × 角色矩阵（机器可读，`test_permission_matrix.py` 逐行执行）

矩阵以「一条 `draft` 状态、属于调用方 org 的节目」为基线对象；路径中的 `{episode_id}` 在执行时替换为真实 id。

<!-- matrix-rows:start -->
| caller | method | path | expected_status | note |
| --- | --- | --- | --- | --- |
| podcast_viewer | GET | /api/admin/podcast/episodes | 200 | 只读列表 |
| podcast_viewer | POST | /api/admin/podcast/episodes | 403 | 不能创建 |
| podcast_viewer | GET | /api/admin/podcast/episodes/{episode_id} | 200 | 只读详情 |
| podcast_viewer | PATCH | /api/admin/podcast/episodes/{episode_id} | 403 | 不能编辑 |
| podcast_viewer | DELETE | /api/admin/podcast/episodes/{episode_id} | 403 | 不能删除 |
| podcast_viewer | PUT | /api/admin/podcast/episodes/{episode_id}/chapters | 403 | 不能改章节 |
| podcast_viewer | PUT | /api/admin/podcast/episodes/{episode_id}/guests | 403 | 不能改嘉宾 |
| podcast_viewer | PUT | /api/admin/podcast/episodes/{episode_id}/related-items | 403 | 不能改相关推荐 |
| podcast_editor | GET | /api/admin/podcast/episodes | 200 | 可读列表 |
| podcast_editor | POST | /api/admin/podcast/episodes | 201 | 可创建 |
| podcast_editor | GET | /api/admin/podcast/episodes/{episode_id} | 200 | 可读详情 |
| podcast_editor | PATCH | /api/admin/podcast/episodes/{episode_id} | 200 | 可编辑 draft |
| podcast_editor | DELETE | /api/admin/podcast/episodes/{episode_id} | 204 | draft 可软删 |
| podcast_editor | PUT | /api/admin/podcast/episodes/{episode_id}/chapters | 200 | 可改章节 |
| podcast_editor | PUT | /api/admin/podcast/episodes/{episode_id}/guests | 200 | 可改嘉宾 |
| podcast_editor | PUT | /api/admin/podcast/episodes/{episode_id}/related-items | 200 | 可改相关推荐 |
| podcast_admin | GET | /api/admin/podcast/episodes | 200 | 可读列表 |
| podcast_admin | POST | /api/admin/podcast/episodes | 201 | 可创建 |
| podcast_admin | GET | /api/admin/podcast/episodes/{episode_id} | 200 | 可读详情 |
| podcast_admin | PATCH | /api/admin/podcast/episodes/{episode_id} | 200 | 可编辑 draft |
| podcast_admin | DELETE | /api/admin/podcast/episodes/{episode_id} | 204 | draft 可软删 |
| podcast_admin | PUT | /api/admin/podcast/episodes/{episode_id}/chapters | 200 | 可改章节 |
| podcast_admin | PUT | /api/admin/podcast/episodes/{episode_id}/guests | 200 | 可改嘉宾 |
| podcast_admin | PUT | /api/admin/podcast/episodes/{episode_id}/related-items | 200 | 可改相关推荐 |
| none | GET | /api/admin/podcast/episodes | 403 | 无 podcast 角色 |
| none | POST | /api/admin/podcast/episodes | 403 | 无 podcast 角色 |
| none | GET | /api/admin/podcast/episodes/{episode_id} | 403 | 无 podcast 角色 |
| none | PATCH | /api/admin/podcast/episodes/{episode_id} | 403 | 无 podcast 角色 |
| none | DELETE | /api/admin/podcast/episodes/{episode_id} | 403 | 无 podcast 角色 |
| none | PUT | /api/admin/podcast/episodes/{episode_id}/chapters | 403 | 无 podcast 角色 |
| none | PUT | /api/admin/podcast/episodes/{episode_id}/guests | 403 | 无 podcast 角色 |
| none | PUT | /api/admin/podcast/episodes/{episode_id}/related-items | 403 | 无 podcast 角色 |
<!-- matrix-rows:end -->

合计 4（调用方）× 8（接口）= 32 格，测试同时校验「行数 = 32」与「每个组合恰好出现一次」，防止漏格。

## 3. 动作级权限（状态流转用，与 `app/permissions.py` 的 `ACTION_PERMISSIONS` 对照）

| 动作 | podcast_viewer | podcast_editor | podcast_admin |
| --- | --- | --- | --- |
| `episode:list` | ✓ | ✓ | ✓ |
| `episode:read` | ✓ | ✓ | ✓ |
| `episode:create` | — | ✓ | ✓ |
| `episode:update` | — | ✓ | ✓ |
| `episode:delete` | — | ✓ | ✓ |
| `episode:chapters:write` | — | ✓ | ✓ |
| `episode:guests:write` | — | ✓ | ✓ |
| `episode:related:write` | — | ✓ | ✓ |
| `episode:submit` | — | ✓ | ✓ |
| `episode:publish` | — | — | ✓ |

「提交审核」（`draft → staff_review`）与「发布 / 下架」（`staff_review → published`、`published → offline`、`offline → published`、退回 `draft`）刻意拆成两个动作：编辑必须能提交审核，否则审核流程走不动；但只有管理员能发布与下架。

## 4. 状态与写保护

| 状态 | 允许改的内容 | 说明 |
| --- | --- | --- |
| `draft` | 全部业务字段 | 可删除 |
| `staff_review` | 全部业务字段 | 仅能在回到 `draft` 后删除 |
| `published` | `summary`、相关推荐（`PUT /related-items`）、`status` | 其它字段 409 `published_field_locked` |
| `offline` | `status` | 其它字段 409 `offline_field_locked`；重新发布后解除 |

以上判定与角色无关：`podcast_admin` 改已发布节目标题同样 409。

## 5. 判定顺序

1. 请求体 / 查询参数结构校验 → `422`（FastAPI 在进入处理函数之前完成）；
2. 身份头缺失或非法 → `401 identity_required` / `identity_invalid`；
3. 角色不匹配 → `403 role_forbidden`（返回 `action` 与 `required_roles`）；
4. 对象不存在 / 跨 org / 已软删 → `404 episode_not_found`（不区分三者，避免泄漏存在性）；
5. 状态机不允许 → `409`；
6. 字段级语义校验（已发布锁定、章节区间重叠等）→ `409` / `422`。

第 3 步先于第 4 步是刻意的：无角色调用方拿不到「这个 id 存不存在」的信息。

## 6. 审计

写操作一律落 `podcast_audit_logs`，一字段一行：`action`、`field_name`、`old_value`、`new_value`、`actor_id`、`org_id`、`request_id`（取自 `X-Request-Id`）。值未变化时不写行，因此「改一次 summary = 审计 +1」是可断言的。

## 7. 自检

```
alembic upgrade head
python -m pytest tests/test_permission_matrix.py -v -s
```

输出中每一格都会打印 `PASS [caller] METHOD path -> status`，任一格与上表不符即失败。
