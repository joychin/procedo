# 飞书卡片 + 移动审批 H5 参考实现（feishu_card@0.4.0）

> 定位：辅助层参考实现，**不进 wheel、随 sdist 分发**（用 `procedo assets fetch` 取回）。
> 拷进你的工程再改，保留文件首行 `# procedo-reference: feishu_card@x.y.z` 版本戳。

## 跑起来（仓库根目录，零外部依赖）

```bash
uv run uvicorn examples.feishu_card.feishu_card:app --port 8022
# 移动待办页（H5）：http://127.0.0.1:8022/m
# 详情页示例（默认模拟身份通过 ?as=<user> 切换）：
#   http://127.0.0.1:8022/task/<task_id>?as=u_bob
# 卡片回调 webhook（配到飞书开放平台后台的事件订阅地址）：
#   POST http://<公网域名>/api/cards/callback
```

- 默认演示身份映射：`ou_<user>` ↔ `<user>`（例如 `ou_u_bob` → `u_bob`）。
  生产请传 `create_app(open_id_to_user={...}, user_to_open_id={...}, allow_unmapped_passthrough=False)`，
  并在宿主登录体系里完成绑定（演示环境用 `?as=` 或 `X-Actor` 头只为对齐契约套件）。
- 本参考实现同时提供 `/api/todos`、`/api/todos/{task_id}/{action}`、`/api/done`、
  `/api/done/{task_id}/withdraw`、`/api/evidence/{instance_id}`、`POST /api/claims`——
  因此可直接跑满 conformance **14 条判例零豁免**（含 C13 卡片回调）。

## 接到真实飞书租户（三步）

1. `create_app(encrypt_key="<飞书后台 Verification Token / Encrypt Key>", sender=my_sender, ...)`
   传入回调验签密钥后，未签名或签名不符的回调直接返回 401 且不触碰引擎。
2. `my_sender(kind, record)` 里调飞书开放平台 API（需要你自己申请 `im:message` 权限并换
   `tenant_access_token`，本仓库不内置凭证）：
   - `kind == "send_card"`：`POST /open-apis/im/v1/messages?receive_id_type=open_id`，body
     `{"receive_id": record["open_id"], "msg_type": "interactive", "content": json.dumps(record["card"])}`。
     **把返回的真实 `message_id` 作为 `sender` 返回值交回**（适配器会用它替换本地占位 `om_` id
     并登记发卡时间，用于 14 天有效期与「先回执后更新」）。
   - `kind == "update_card"`：`PATCH /open-apis/im/v1/messages/{record["msg_id"]}`，body
     `{"content": json.dumps(record["card"])}`。更新由 FastAPI `BackgroundTasks` 在回执发出后执行，
     并受 30 分钟 token 最多 2 次的预算保护（超预算跳过并累加 `token_updates_skipped`）。
3. 卡片按钮只放轻动作（`complete` / 池任务 `claim`）；驳回等需要理由的复杂动作回执里直接给
   H5 详情页链接（`/task/{task_id}`），不在卡片里强行做表单。

## 已实测与未实测边界

- 已实测：outbox 推卡（直派 + 候选池展开 + 幂等不重发）、v1/v2 回调结构解析、challenge 验证、
  签名验证（正确过 / 错签与无签 401）、`ou_`→`u_` 身份映射与未绑定拒绝、`may_act` 越权拒绝、
  迟到/双击幂等回执、过期与复杂动作引导 H5、先回执后更新与 token 频控、全套 14 判例零豁免、
  SQLite 文件库 complete/reject 事务耗时 p95 < 7ms（预算 3000ms）。
- 未实测：真实飞书租户公网收发卡片（沙箱无租户凭证，`sender=None` 时走本地台账记录卡片 JSON）；
  验签兼容 sha256 拼接 hex 与 HMAC-SHA256 hex 两种写法，接入时以飞书后台实际算法为准。

## 跑契约套件

```bash
# 先起一个服务（默认 8022），然后写一份指向它的 procedo-conformance.json 跑：
uv run procedo conformance run -c procedo-conformance.json
```

仓库自带测试（无需手工起服务）：

```bash
uv run pytest -q tests/test_feishu_card.py
```
