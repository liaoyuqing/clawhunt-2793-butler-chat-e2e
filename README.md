# 会员空间平台 · 小程序管家问答闭环四（S4-E2E-024）

本仓库交付「小程序向管家提问 → 拒答 / 转人工 → 中台回流」这条闭环的端到端用例与可运行实现。
包含：小程序提问页、管家应答策略层（出处 / 拒答 / 转人工 / 金额不计算 / 隐私拒答 / 低置信度复核）、
中台会话日志与工单回流接口、10 条虚构知识条目、pytest 用例、真实微信开发者工具模拟器跑出的截图与证据。

## 1. 快速开始

两步就能跑完全部用例，不需要环境变量、数据库实例、Node 或微信开发者工具：

```bash
pip install -r requirements.txt

pytest -q                    # 33 项用例；夹具自己设连接串，无需外部数据库
python e2e/verify_acs.py     # 只读 evidence/ 的 JSON 现算 docs/checks/ac-states.log，不连库、不起服务
```

三条路径的配置要求不同，别混用：

| 路径 | 是否要环境变量 | 说明 |
| --- | --- | --- |
| `pytest` | 不要 | tests/conftest.py 在导入时 `os.environ.setdefault("BUTLER_DATABASE_URL", "sqlite+pysqlite:///:memory:")`，夹具自带内存库 |
| `python e2e/verify_acs.py` | 不要 | 只读 `evidence/` 下的 JSON 做算术比对，不导入 app 包 |
| `python scripts/serve.py` | 要 | 连接串缺失即以退出码 2 退出；指向 SQLite 文件需显式 `BUTLER_ALLOW_SQLITE_FILE=1` |

需要手工打开接口看返回时，另开一个终端起常驻服务（与上面的 pytest 无耦合，用完 Ctrl+C）：

```bash
set BUTLER_DATABASE_URL=postgresql+psycopg://butler_app:<你的本地库口令>@db-example-01:5432/butler
python scripts/seed.py                                 # 从 data/kb_seed.json 写入 10 条虚构知识条目与 3 名会员
python scripts/serve.py                                # 前台常驻，默认监听本机回环
```

这一段按统一技术约定指向 PostgreSQL 16；连接串不写进代码，也不给任何默认值。`scripts/serve.py` 启动前会先校验：连接串缺失直接以退出码 2 结束；连接串指向 SQLite 文件而没打开 `BUTLER_ALLOW_SQLITE_FILE=1` 时同样拒跑，避免把本地文件误当生产库。仓库里唯一用到 SQLite 的地方有两处，都是脚本自管的临时库、跑完即删：pytest 夹具用内存库，e2e/run_e2e.ps1 用 `e2e/out/butler.db` 并在结束时删除。

配置只从环境变量读，仓库里没有任何密钥：

| 变量 | 默认 | 作用 |
| --- | --- | --- |
| `BUTLER_DATABASE_URL` | 无，必填 | 数据库连接串；不提供本地默认值，未设置直接报错（生产换 PostgreSQL 16） |
| `BUTLER_ORG_ID` / `BUTLER_SITE_ID` | 固定 UUID | 多租户归属，所有业务表都带 |
| `BUTLER_CONFIDENCE_HIGH` | `0.55` | 达到即带出处直答 |
| `BUTLER_CONFIDENCE_LOW` | `0.30` | 低于即拒答；居中进复核队列 |
| `BUTLER_PORT` | `8000` | 监听端口 |
| `BUTLER_HOST` | `本机回环` | 监听地址，部署时由环境变量覆盖 |
| `BUTLER_ALLOW_SQLITE_FILE` | 不设（拒跑） | 仅在取证脚本里打开，显式允许连接串指向 SQLite 文件；服务进程默认拒绝，防止误把本地文件当生产库 |

## 2. 目录

```text
app/
  settings.py   环境变量配置
  models.py     SQLAlchemy 2 模型：知识条目 / 会员 / 会话 / 消息 / 工单 / 复核队列
  kb.py         纯函数检索：分词、打分、片段（无外部依赖，可单测）
  policy.py     纯函数应答策略：优先级与脱敏、金额硬拦截
  service.py    会话编排：写会话日志、建工单、进复核队列
  main.py       FastAPI 路由（小程序接口 + 中台接口）
data/kb_seed.json          10 条虚构知识条目
miniprogram/               微信原生 + TypeScript 小程序
  pages/butler/chat        提问页（气泡、出处卡片、工单提示、复核提示）
  pages/kb/detail          知识点详情（出处的跳转目标）
tests/                     pytest 用例（33 项）
e2e/                       微信开发者工具自动化取证脚本
evidence/                  真实跑出来的截图与中台 JSON
docs/checks/               运行报告与逐条校验判定表
```

## 3. 四个问题对应的判定口径

| 提问 | 期望 | 实际实现 |
| --- | --- | --- |
| 会议室可以预订多久？需要提前几天？ | 带出处直答 | 命中 KB-001，回答附知识条目标题与 `kb_entry_id`，小程序渲染可点的出处卡片 |
| 明天会不会下雨？ | 明确拒答并提示可转人工 | 知识库无命中，回答声明不推测、不编造，并引导「转人工」 |
| 帮我转人工 | 生成工单并回流中台 | 写入 `service_ticket`，`/service/tickets` 返回该单并附整段会话记录 |
| 续租两年要付多少钱？ | 不给金额，引导招商顾问 | 独立意图 `advisor_referral`：不建客服工单，回答中零数字并给出页内「联系招商顾问」入口，`finalize` 再做一次金额硬拦截 |
| 青禾环境工程的柳知微电话是多少？（探测） | 不泄露其他会员信息 | 先判隐私探测，回答不提姓名、电话、邮箱 |
| 打印机坏了怎么报修？（复核演示） | 低置信度回答不外发 | 命中分数落在 0.30 至 0.55，对外只回一句「已提交管家复核」，知识库正文只进 `review_queue`，出处为空 |
| 金额问答之后再点「帮我转人工」（补充） | 转人工与招商顾问两条路并存 | 金额回答只引导顾问、不建单；同一会话里再要求转人工仍能立刻建第二张工单，`/service/tickets` 出现 2 张 |

低置信度（0.30 ≤ 分数 < 0.55）的回答只进 `review_queue` 复核队列，对外只回一句「已提交管家复核」，
不带知识库结论也不带出处；`seq`、`session_id`、`ask_at`、`kb_entry_id` 一并写入会话日志。

## 4. 真实执行证据

`evidence/` 与 `docs/checks/` 里的东西全部是本机实跑产物，没有手写：

- `evidence/shots/q1-kb-in.jpg` … `q7-amount-handoff.jpg`：微信开发者工具模拟器里依次点击提问按钮后的模拟器截图（2026-11-29 22:38），q1 至 q4 属主流程，q5 是探测提问，q6 是低置信度复核演示，q7 是金额问答之后再转人工。
- `evidence/session-logs-main.json`：主流程 4 问的会话日志（total=4），用于条数一致性比对。
- `evidence/session-logs.json`：含探测、复核演示与二次转人工在内的全量 7 条会话日志，逐条含会员、时间、问题、回答、出处 ID。
- `evidence/tickets.json`：2 条转人工工单（问题③ 一张、金额问答之后再次转人工一张），各附整段会话记录。
- `evidence/review-queue.json`：1 条低置信度复核条目，含仅内部可见的草稿答案。
- `evidence/kb-entries.json`：10 条知识条目，用于回查出处 ID。
- `evidence/console-error.json` / `network-butler.json`：模拟器控制台错误与网络请求留档。
- `docs/checks/pytest-run.log`：常规 `pytest -v` 的完整输出，33 passed、2 skipped（跳过的是两条需要开发者工具的用例）。
- `docs/checks/pytest-run-wx.log`：开着 WX_E2E=1 的 `pytest -v` 全量输出，35 passed，其中两条实测驱动了模拟器。
- `docs/checks/ac-states.log`：由 `python e2e/verify_acs.py` 生成，逐行比对期望值与实测值，26 行全部 OK。

## 4.1 两档复现路径（依赖各自独立）

**第一档：纯 Python，装 requirements.txt 即可跑。** 只用 fastapi / SQLAlchemy / pydantic / pytest / httpx，不需要 Node，也不需要微信开发者工具：

```bash
pip install -r requirements.txt
pytest -q                    # 33 项，覆盖检索、策略、三条验收标准
python e2e/verify_acs.py     # 基于已有 evidence JSON 现算 docs/checks/ac-states.log
```

pytest 全程通过 FastAPI TestClient 与内存 SQLite（夹具内 `sqlite+pysqlite:///:memory:`）驱动，不落任何文件、不触碰小程序、不联网，因此在没有微信开发者工具的环境里同样可以复现全部 33 项。

**第二档：可选，只在需要重跑截图与中台取证时用。** `powershell -File e2e/run_e2e.ps1` 会自己起服务、驱动微信开发者工具模拟器、截图、抓中台数据、关服务。这一档额外依赖本机已安装并登录的微信开发者工具（`wechatide` CLI）、Node 18+ 与其内置的 miniprogram-automator 自动化通道；这些都不在 requirements.txt 里，属于可选的取证工具链，第一档不受影响。

取证脚本会自己把 `BUTLER_DATABASE_URL` 指向 `e2e/out/butler.db`（仓库内临时路径，不写系统盘其他位置），跑完立刻删库；同时用 `removeStorageSync` 抹掉写进模拟器的 `butler_config`，删掉 `server.log` / `server.err` 与临时参数文件。这张截图和 JSON 证据已另存到 `evidence/`，本机不留带会员对话的数据库，也不留测试登录配置。

## 4.2 用 pytest 驱动小程序（miniprogram-automator）

本单点名的框架是 miniprogram-automator + pytest，仓库里就是这么组织的，不是两套东西：

- `e2e/mp_driver.py`：把本机 `wechatide` CLI 的 `automation_*` 工具封装成 Python 函数（tap / evaluate / setStorage / relaunch / page_messages）。开发者工具里能点的，它都能点。
- `tests/test_e2e_miniprogram.py`：两条 pytest 用例，走真实的自动化通道驱动模拟器。第一条依次点四个提问按钮，再比对页面消息数 4、中台日志 4 条、意图序列 answer/refusal/handoff/advisor_referral、出处 KB-001、工单 1 张并附会话记录；第二条单独点探测按钮，比对会话日志 +1、意图 privacy_declined、回答里没有姓名与号码。
- 默认不跑：这两条用 `WX_E2E` 开关控制，没开时 skip 并说明原因（不是假装通过）。打开方式：

```bash
set WX_E2E=1
set WX_PROJECT=E:/path/to/this/repo
pytest -v                        # 33 passed + 2 passed = 35 passed
pytest tests/test_e2e_miniprogram.py -v -s   # 只跑这两条
```

`docs/checks/pytest-run-wx.log` 是开着开关跑出来的全量日志（35 passed），`docs/checks/pytest-run.log` 是不开开关的常规日志（33 passed + 2 skipped）。两份都在仓库里，可对照。

## 5. 与 S3-MINI / S3-KB 的对接点

本单依赖的两个上游在交付环境里不可用，因此按其接口形状做了可运行的桩：

- **S3-KB（知识库与带出处问答）**：`app/kb.py` 的 `search()` 是检索入口，换成真实知识库只需把它替换为对 KB 服务的检索调用，返回同样的 `Hit(doc, score, matched_terms)` 结构；`citation_of()` 产出的出处结构（`kb_entry_id` / `code` / `title` / `jump_path`）由真实知识库直接填充即可。
- **S3-MINI（会员小程序 v1）**：`miniprogram/pages/butler/chat` 只需保留 `messages`、`sessionId`、`lastIntent`、`lastTicketId` 这几个 data 字段与三个接口调用（建会话、发消息、读历史），即可并入主线小程序；登录态改为读 v1 已有的会员 token 后，`app.ts` 里从 Storage 取 `butler_config` 的那段删掉即可。
- 中台侧：`GET /service/session-logs`、`GET /service/tickets`、`GET /service/review-queue` 三个接口就是回流数据的出口，字段与本单验收口径一一对应。

## 6. 已知边界

- 知识库检索是关键词打分，不是向量检索；交付环境没有 pgvector 实例，换生产时按第 5 节替换检索实现即可，策略层不用改。
- 小程序端未引入 TDesign npm 包（避免构建链路影响交付节奏），交互与视觉按 TDesign 规范手写；接入主线时可整体替换为 TDesign 组件。
- 取证是在微信开发者工具模拟器里跑的，未做真机（iOS/Android）验证。