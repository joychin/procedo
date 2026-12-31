# 飞书卡片 + 移动审批 H5 参考实现（feishu_card@0.4.0）

> 定位：辅助层参考实现，**不进 wheel、随 sdist 分发**（用 `procedo assets fetch` 取回）。
> 拷进你的工程再改，保留文件首行 `# procedo-reference: feishu_card@x.y.z` 版本戳。

> **安全警示（务必先读）**：默认 `create_app()` 是安全口径——强制非空 `encrypt_key` 验签并校验
> `timestamp` ±5 分钟时间窗，默认 `allow_unmapped_passthrough=False`（未绑定 `open_id` 一律拒绝，
> 不把外部字符串直接当引擎用户）。未传 `encrypt_key` 且未显式 `demo_mode=True` 会直接抛 `ValueError`。
> `demo_mode=True` 仅供本地无凭证演示；演示参数下未配密钥的回调**不含签名鉴权**，严禁把演示服务原样
> 暴露到公网或生产网络。

## 跑起来（仓库根目录）

```bash
# 本地演示（显式 demo_mode=True）：
uv run python -c "import uvicorn; from examples.feishu_card.feishu_card import create_app; uvicorn.run(create_app(demo_mode=True), host='127.0.0.1', port=8022)"
# 接真租户安全配置（必填 encrypt_key，推荐同时传 verification_token）：
#   create_app(encrypt_key="<Encrypt Key>", verification_token="<Verification Token>", sender=my_sender)
# 移动待办页（H5）：http://127.0.0.1:8022/m
# 详情页示例（演示身份通过 ?as=<user> 切换）：
#   http://127.0.0.1:8022/task/<task_id>?as=u_bob
# 卡片回调 webhook（配到飞书开放平台后台的事件订阅地址）：
#   POST http://<公网域名>/api/cards/callback
```

- 默认演示身份映射：`ou_<user>` ↔ `<user>`（例如 `ou_u_bob` → `u_bob`）。
  生产请传 `create_app(encrypt_key=..., verification_token=..., open_id_to_user={...}, user_to_open_id={...})`，
  并在宿主登录体系里完成绑定（演示环境用 `?as=` 或 `X-Actor` 头只为对齐契约套件）。
- 本参考实现同时提供 `/api/todos`、`/api/todos/{task_id}/{action}`、`/api/done`、
  `/api/done/{task_id}/withdraw`、`/api/evidence/{instance_id}`、`POST /api/claims`——
  因此可直接跑满 conformance **14 条判例零豁免**（C13 使用真实 v2 `schema="2.0"` 回调与并发双击）。

## 接到真实飞书租户（三步）

1. `create_app(encrypt_key="<Encrypt Key>", verification_token="<Verification Token>", sender=my_sender, ...)`
   校验规则（非 `demo_mode`）：
   - 回调签名：`sha256((timestamp + nonce + encrypt_key).encode() + raw_body).hexdigest()`（**公式正确，勿改**）；
   - `X-Lark-Request-Timestamp` 距当前时间超过 ±5 分钟（含缺头/非数字）→ 401 防重放；
   - 配置了 `verification_token` 时校验 v2 `header.token` / v1 `body.token`（常量时间比较）→ 不符 401；
   - 上述任一不通过直接返回 401，不触碰引擎。
   - **加密信封解密**：配了 Encrypt Key 后，飞书推送的回调（含 URL 配置挑战）是
     `{"encrypt": "<base64>"}` 信封而非明文 JSON。适配器先对密文原文验签（飞书原样签名），
     再做 AES-256-CBC 解密（key = sha256(encrypt_key)，密文前 16 字节为 IV，PKCS7 去填充），
     明文才是事件 JSON。解密依赖宿主安装 `cryptography`（`pip install cryptography`）；
     未安装或缺信封返回原因码 `missing_crypto_dependency` / `bad_envelope` → 401，不 5xx。
2. 回调协议解析（同时兼容 v2 与 v1）：
   - v2 `card.action.trigger`：`open_id` 取 `event.operator.open_id`，消息 id 取 `event.context.open_message_id`，
     单卡更新 token 取 `event.token`；v1 平铺回退 `open_id` / `open_message_id`（或 `message_id`）。
   - **更新 token 频控**：v2 频控 key 用单次 `event.token`；v1 没有单卡更新 token，频控 key 用 `msg_id`。
     应用级 Verification Token（v1 `body.token` / v2 `header.token`）**绝不**当更新 token 或频控 key。
3. `my_sender(kind, record)` 里调飞书开放平台 API（需要你自己申请 `im:message` 权限并换
   `tenant_access_token`，本仓库不内置凭证）：
   - `kind == "send_card"`：`POST /open-apis/im/v1/messages?receive_id_type=open_id`，body
     `{"receive_id": record["open_id"], "msg_type": "interactive", "content": json.dumps(record["card"])}`。
     **把返回的真实 `message_id` 作为 `sender` 返回值交回**（适配器会用它登记发卡时间，用于 14 天有效期）。
   - `kind == "update_card"`：
     - 若 `record["update_token"]` 非空（v2）：可按飞书卡片更新接口凭该单次 token 更新；
     - 否则（v1 或回退）：走 `PATCH /open-apis/im/v1/messages/{record["msg_id"]}`，body
       `{"content": json.dumps(record["card"])}`。
     - `record["token"]` 为兼容字段（优先 `update_token`，回退 `msg_id`），绝不含应用 Verification Token。
     - 更新由 FastAPI `BackgroundTasks` 在回执发出后执行；回调的 `adapter.pump()` 推卡泵同样放进
       `BackgroundTasks`，不在返回 `JSONResponse` 前同步执行。
4. 推卡去重与有效期持久化：
   - `create_app` 默认在数据目录建独立轻量 SQLite 文件 `card_delivery.db`（`DeliveryStore`，不动引擎 schema），
     按 `(task_id, recipient)` 持久去重并保存 `sent_at` 与 `msg_id`——进程重启重放 `task_created` 不会重复推卡，
     部分收件人发送失败后重试只补发未发成功的收件人。
5. 卡片按钮只放轻动作（`complete` / 池任务 `claim`）；池任务 `claim` 成功回执与卡片标题写
   「已认领，待办理」（不误标「已办理」）；驳回等复杂动作回执里给 H5 详情页链接。

## H5 详情页与实例状态口径

- 详情页按钮与参数输入框来自引擎 `available_actions` 经 `describe_actions` 返回的 `requires` / `policy`
  （如 `transfer` 的 `to`、`assist`/`consult`/`add_countersigner` 的 `users`），提交 JSON 带对应键名与 `comment`。
- `GET /api/tasks/{task_id}` 按实例 id 精确查实例状态：任务已办结行删除时从 `TaskHistory` 反查实例 id；
  查不到实例时返回 `"unknown"`（绝不硬编码 `"finished"`）。

## 已实测与未实测边界

- 已实测：outbox 推卡（直派 + 候选池展开 + 持久去重 + 部分失败补发 + 重启重放不重发）、v2 `schema="2.0"`
  回调解析与 `defer` 实际更新对应消息、v1 平铺兼容与共享 Verification Token 不触发频控、challenge 验证
  （明文与加密信封两形态）、加密信封解密（本地按官方方案构造密文：验签→解密→办结全链，破损密文 401）、
  签名/时间窗/Verification Token 鉴权（正确过，错签/无签/错 Token/超时时间戳均 401）、默认拒绝未绑定直通、
  `ou_`→`u_` 身份映射、`may_act` 越权拒绝、迟到/并发双击幂等回执、过期与复杂动作引导 H5、claim 文案、
  先回执后更新与 token 频控、全套 14 判例零豁免（C13 为真实 v2 + 并发双击）。
- 未实测：真实飞书租户公网收发卡片（沙箱无租户凭证，`sender=None` 时走本地台账记录卡片 JSON；
  解密/验签按官方文档算法本地构造密文验证，真实租户的信封格式以官方为准）；
  浏览器实机点击 H5（H5 JS 参数渲染以 HTML/JS 结构与 JSON API 集成测试覆盖）。

## 跑契约套件

```bash
# 先起一个服务（默认 8022），然后写一份指向它的 procedo-conformance.json 跑：
uv run procedo conformance run -c procedo-conformance.json
```

仓库自带测试（无需手工起服务）：

```bash
uv run pytest -q tests/test_feishu_card.py
```
