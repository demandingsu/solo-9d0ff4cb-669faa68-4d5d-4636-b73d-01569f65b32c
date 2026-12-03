# 定格补拍台（Stop-Motion Pickup Desk）

摄影师补拍定格动画时，要照着**前后画面**接动作。本项目是一个基于 **Flask + SQLite** 的
**单镜头补拍页**：剪辑师上传 PNG 排成可播放画格，可增删、调序；勾选若干格开「补拍单」，
系统留存开单当时每个目标格及其**紧邻前后格**的照片；查单时实时标出与当前镜头对不上的参考；
逐格上传补拍照片、收齐后才能确认；确认时按**换图前的镜头（开单快照）整单核对**，
目标与邻格仍是原格、照片也没换，才把所有目标格**一起替换**；位置挪动无妨；
只要有一处对不上就指出冲突，当前镜头保持原样。

**粗剪还在改、外部制片要先看片段**时，剪辑师在镜头页勾选画格即可签发一条
**免登录看片链接**：打开链接只能播放签发时选中的照片，顺序也以签发时为准；
签发瞬间复制独立快照，之后镜头换图、调序或删格都不影响已发链接；
签发时若有选中格已被删，页面提示重新勾选、本次不发链接；每条链接可单独撤回，
撤回后它的看片页与图片地址立即失效。

**镜头管理、补拍单、看片链接管理及其 API 和图片，均须用工作室口令登录后才能访问**
（Docker Compose 通过 `STUDIO_PASSWORD` 配置口令）；免登录看片链接凭不可猜测的随机 token
公开访问，与工作室口令相互独立。

网页用 Docker Compose 启动。

---

## 1. 快速开始（Docker Compose，推荐）

```bash
# 在仓库根目录（本 README 所在目录）
docker compose up --build
# 浏览器打开
open http://localhost:8000
```

- 首次启动会构建镜像 `stopmotion-pickup:latest`（Python 3.11-slim + Flask + Pillow）。
- 所有数据（SQLite、当前画格图片、补拍单快照、看片链接快照）写入宿主机 `./data/`，
  以 bind mount 挂到容器 `/app/data`；`docker compose down` 后数据仍在，
  再次 `up` 即恢复（模拟容器重启的持久化已由自测 E/G 场景覆盖）。
- **工作室口令**由 `docker-compose.yml` 的 `STUDIO_PASSWORD` 配置，开箱默认值为
  `stopmotion-studio`（与 `app/config.py` 的默认值一致）。首次打开任意管理页都会跳到
  `/login`，输入口令后进入。
  - 改口令：直接编辑 `docker-compose.yml` 里的默认值；或在仓库根目录建 `.env`
    （可复制 `.env.example`）写入 `STUDIO_PASSWORD=你的口令`，Compose 会自动插值；
    也可 `STUDIO_PASSWORD=你的口令 docker compose up -d`。
  - 口令以 `secrets.compare_digest` 常量时间比较；登录态为 Flask 签名会话 Cookie
    （`SECRET_KEY` 不设则在 `data/secret_key` 自动生成并持久化）；`/logout` 退出。
- 端口默认 `8000`，可用 `docker-compose.yml` 的端口映射调整。
- 健康检查：`GET /healthz`（公开，容器内 HEALTHCHECK 也使用它）。

停止：

```bash
docker compose down          # 停止并删除容器，保留 ./data
docker compose down -v       # 如需连同匿名卷清理（本项目用 bind mount，主要是删 ./data）
```

> 本仓库在交付环境中**没有 Docker 守护进程 / docker CLI**（无 `docker`/`podman`、
> 无 `/var/run/docker.sock`、当前用户非 root 且无 sudo），因此未能在该沙箱内实际执行
> `docker compose build/up`；已做的等价验证见第 5 节「实测结果」：Compose YAML 解析与
> 结构/口令一致性校验、以及用 Dockerfile 中相同的入口 `python run.py` 和与 Compose
> 相同的环境变量在真实端口完成的完整 HTTP 走查（44 项检查全过）。

## 2. 本地直接运行（无 Docker 时）

需要 Python 3.11+：

```bash
python3 -m pip install -r requirements.txt   # Flask 3.1.3 / Pillow 13.0.0
STUDIO_PASSWORD=stopmotion-studio python3 run.py   # 监听 0.0.0.0:8000
# 或：DATA_DIR=./data STUDIO_PASSWORD=你的口令 python3 run.py
```

环境变量：`DATA_DIR`（默认 `<仓库>/data`）、`HOST`、`PORT`、`MAX_UPLOAD_MB`（默认 64）、
`SECRET_KEY`、`STUDIO_PASSWORD`（不设时用内置默认 `stopmotion-studio`，仅建议本机试用）。

## 3. 使用流程（对应需求）

### 3.0 工作室登录（管理功能的前置）

- 打开 `/`、`/orders`、`/shares` 或任意 `/api/...`、`/media/...`，未登录时：
  网页 302 跳到 `/login?next=<原路径>`，API 返回 401 `{"code":"login_required",...}`，
  管理图片 302 跳登录页（`<img>` 会加载失败而非泄露字节）。
- 在 `/login` 输入 `STUDIO_PASSWORD` 口令；错误口令返回 401 并提示「工作室口令不正确」。
  登录后按 `next` 回跳（仅允许站内相对路径，拒绝 `//host` 类开放重定向）。
- 顶栏「退出登录」（`POST /logout`）清除会话，所有管理路由与图片立即重新要求登录。
- 公开不受限的只有：`/healthz`、`/api/health`、`/static/*`、`/login`、`/logout`，
  以及免登录看片链接 `/view/<token>` 与 `/share/<token>/frames/<seq>`。

### 3.1 镜头与补拍单（原有能力）

1. **上传 PNG 画格**：首页拖拽/多选上传，仅接受合法 PNG（签名 + IHDR + Pillow 校验），
   按选择顺序追加到镜头末尾。
2. **排成可播放画格**：播放器支持播放/暂停、首末格、逐格、2–16 fps、循环；
   下方画格条与管理网格均显示序号、文件名、尺寸。
3. **增删 / 调序**：每格可 `← →` 相邻移动、「换图」（同 ID 更换照片）、「删」；
   也可直接拖拽卡片调序（JS 调 `POST /api/frames/reorder`，失败自动回退并提示用按钮）。
4. **勾几格开补拍单**：勾选目标格（可全选、可填单名）→「勾选格开补拍单」。
   开单瞬间为每个目标写入目标原格副本与紧邻前/后格副本，并记录稳定画格 ID、当时位置、
   SHA-256。
5. **查单 / 上传 / 确认接片**：`/orders` 列表与 `/orders/<id>` 详情实时核对
   `target_missing` / `target_changed` / `ref_missing` / `ref_changed`
   （位置不参与比对）；逐格上传补拍照，收齐后才能确认；确认时整单核对通过才在一个
   事务内把所有目标格一起替换，任一冲突则不落任何改动并返回 409 报告。
6. 已确认单可查看接片结果与永久保留的开单原片快照；也可删除订单记录（不影响当前镜头）。

### 3.2 签发免登录看片链接（本次新增）

1. 在镜头页用画格右上角的「勾选」选中要给外部制片看的格（与开补拍单共用同一组勾选；
   勾选计数、全选、卡片高亮同时驱动两个按钮）。可在「看片链接名称」框填名字（可选）。
2. 点青色的 **「发免登录看片链接」**（与琥珀色「勾选格开补拍单」并列；同一表单用
   `formaction` 提交到 `/shares/create`，无 JS 也能用）。
3. 签发时服务端：
   - 去重并按**签发时镜头位置顺序**排列所选格（网页勾选按 DOM/位置顺序提交）；
   - **先校验所有选中格仍存在**：若有任一选中格已被删，直接拒绝——页面回到镜头页并
     红色提示「勾选的画格中有 N 格已被删除……请返回镜头页重新勾选……（本次未生成看片链接）」，
     API 返回 `400 code=frames_missing` 与缺失 ID；**不写链接记录、不复制快照**；
   - 校验通过后生成 192 bit 随机 token（`secrets.token_urlsafe(24)`），把每张选中照片
     字节复制到 `data/images/shares/<share_id>/items/<item_id>/frame.png`，
     并在 `share_items` 记录 `seq`（0 起的签发顺序）、原画格 ID、文件名、SHA-256、尺寸。
4. 签发后 PRG 跳转到 **「看片链接」管理页 `/shares`**（顶栏新增同名入口），新链接高亮；
   每行展示完整 URL（`http://host/view/<token>`）、格数、签发时间、生效状态，提供
   「复制链接」（剪贴板 API + 旧浏览器 `execCommand` 兜底）、「打开看片页 ↗」与
   「撤回此链接」。成功 flash 也会说明已固化。
5. **外部制片打开 `/view/<token>`**：无需登录，看到与镜头页同款的播放器（播放/暂停、
   逐格、fps、循环、键盘快捷键），但播放器数据只来自该链接的 `share_items` 快照；
   页面明确提示「只能播放签发时勾选的 N 张照片，顺序以签发时为准；镜头之后的换图、
   调序或删格都不会改变本链接」。图片地址为
   `/share/<token>/frames/<seq>?v=<sha前12位>`，按 `seq` 取快照字节。
6. **镜头后续改动与链接隔离**：换图只改 `frames` 指针与新版本文件；调序只改 `position`；
   删格只删 `frames` 行并重排——都不触碰 `images/shares/` 快照与 `share_items`。
   自测 G 与 HTTP 走查均验证：签发后做完全反转调序、替换其中一格、删除另一选中格，
   链接三张图字节仍逐一等于签发时原图。
7. **单独撤回**：在 `/shares` 对某条链接点「撤回此链接」（带确认），或调
   `POST /api/shares/<id>/revoke`；服务端置 `revoked_at`（幂等）。随即：
   - `GET /view/<token>` → 404 渲染「看片链接已失效」独立页（`Cache-Control: no-store`）；
   - `GET /share/<token>/frames/<seq>` → 404（图片响应同样 `no-store`）；
   - 管理页该行变为「已撤回 · 时间」、URL 输入框禁用划线、不再有撤回按钮。
   撤回**只影响这一条**链接：走查中撤回第 1 条后第 2 条页面与图片仍 200，
   撤回第 2 条后才失效。撤回不删除快照文件（便于追溯），但路由以数据库撤回标志为准。

## 4. 代码结构与接口

```
/workspace
├── Dockerfile                 # python:3.11-slim，CMD python run.py，含 /healthz HEALTHCHECK
│                              #   ENV 内置 STUDIO_PASSWORD=stopmotion-studio（Compose 环境覆盖）
├── docker-compose.yml         # 服务 pickup-web，8000 端口，./data:/app/data，
│                              #   注入 STUDIO_PASSWORD（${STUDIO_PASSWORD:-stopmotion-studio}）
├── .env.example               # 口令/密钥的环境变量样例（复制为 .env 供 Compose 插值）
├── requirements.txt          # Flask==3.1.3, Pillow==13.0.0
├── run.py                    # 入口：create_app() + app.run
├── tests/
│   └── selftest.py           # 182 项端到端断言（Flask test client + 标准库造 PNG），A–G 七场景
└── app/
    ├── __init__.py           # 应用工厂、密钥持久化、★工作室口令 before_request 门禁、错误页
    ├── config.py             # DATA_DIR / 上传上限 / ★STUDIO_PASSWORD 读取与默认值、shares 目录
    ├── db.py                 # SQLite 连接、Schema（frames/orders/order_items/order_refs/
    │                         #   ★shares/★share_items）、外键、WAL
    ├── imaging.py            # PNG 签名/IHDR 解析 + Pillow 校验 + SHA-256 + 文件名清洗
    ├── util.py               # 时间戳、ID、原子写文件
    ├── services.py           # 全部领域逻辑：画格、补拍单快照/核对/确认，
    │                         #   ★看片链接签发快照/查看/取图/撤回（ShareSelectionError）
    ├── routes.py             # HTML 路由（PRG）+ 图片媒体 + ★/login /logout + ★/shares、
    │                         #   ★/view/<token>、★/share/<token>/frames/<seq> + /healthz
    ├── api.py                # JSON API（/api/...，与 HTML 共用 services），★/api/shares*
    ├── templates/            # base / index / orders / order_detail / error / _player
    │                         #   ★login（独立登录页）、★shares（链接管理）、
    │                         #   ★share_view（外部看片）、★share_closed（撤回/失效页）
    └── static/               # app.css（影棚暗色胶片风 + ★登录/链接管理/看片页样式）、
                              #   app.js（播放器/上传/拖拽/勾选计数 + ★双按钮启用/复制链接）
```

数据模型（SQLite，新增两张表，旧库启动时 `CREATE TABLE IF NOT EXISTS` 自动补齐）：

- `frames(id, position UNIQUE, orig_name, image_path, sha256, width, height, 时间戳)`
  —— 画格身份是稳定 `id`；调序只改 `position`（两阶段负值写入规避唯一约束冲突）；
  换图/确认替换产生新的版本文件并更新指针与哈希，不覆盖历史文件。
- `orders / order_items / order_refs` —— 补拍单与开单快照（详见 git 历史中的原设计）。
- **`shares(id, token UNIQUE, name, frame_count, created_at, revoked_at)`**
  —— 一条看片链接一行；`token` 是公开访问凭证；`revoked_at` 非空即撤回。
- **`share_items(id, share_id FK CASCADE, seq, frame_id, orig_name,
  snapshot_path, sha256, width, height, UNIQUE(share_id, seq))`**
  —— 签发时每个选中格一行，`seq` 固定签发顺序，`snapshot_path` 指向独立 PNG 副本。

路由与鉴权一览（★为本次新增）：

| 方法 | 路径 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| GET | `/healthz`、`/api/health` | 公开 | 健康检查 |
| GET/POST | `/login`、POST `/logout` | 公开 | 口令登录 / 退出（会话 Cookie） |
| GET | `/` | 口令 | 单镜头补拍页（上传、播放器、网格、勾选双动作条） |
| POST | `/frames/add`、`/frames/reorder`、`/frames/<id>/move\|replace\|delete` | 口令 | 画格管理 |
| GET | `/orders`、`/orders/<id>` | 口令 | 补拍单列表 / 详情 |
| POST | `/orders/create`、`/orders/<id>/items/<iid>/upload`、`/orders/<id>/confirm`、`/orders/<id>/delete` | 口令 | 开单、传补拍照、确认、删单 |
| GET | `/media/frame/<id>`、`/media/item/<iid>/target\|reshoot`、`/media/ref/<rid>/snapshot` | 口令 | 镜头/补拍单图片字节 |
| ★ GET | `/shares` | 口令 | 看片链接管理列表（复制/打开/撤回） |
| ★ POST | `/shares/create` | 口令 | 勾选格签发链接（表单 `frame_ids` 多值、`share_name`） |
| ★ POST | `/shares/<sid>/revoke` | 口令 | 单独撤回一条链接 |
| ★ GET | `/api/shares`、`POST /api/shares`、`GET /api/shares/<sid>`、`POST /api/shares/<sid>/revoke` | 口令 | 看片链接 JSON API（签发遇删格返回 400 `code=frames_missing`） |
| ★ GET | `/view/<token>` | **公开（凭 token）** | 外部免登录看片页；无效/撤回 → 404 失效页 |
| ★ GET | `/share/<token>/frames/<seq>` | **公开（凭 token+seq）** | 链接快照图片；无效/撤回/越界 → 404，`no-store` |
| GET | `/static/<file>` | 公开 | CSS/JS |

鉴权唯一入口是 `app/__init__.py` 的 `before_request` 白名单：除上表公开端点外，
所有页面 302 跳登录（带 `next`）、所有 `/api/` 返回 401 JSON、所有媒体路由同样被拦。
看片链接的快照正确性与补拍单核对一样，事实来源集中在 `services.py`
（`create_share / build_share_view / share_media_path / revoke_share`），
HTML 与 API 共用。

## 5. 自测与实测结果

### 5.1 自动化端到端自测（182 项断言，全部通过）

环境：Python 3.11.2，Flask 3.1.3，Pillow 13.0.0（依赖安装在 `/tmp/pylibs`）；
脚本用标准库 `zlib/struct` 现场生成合法 PNG，用 Flask test client 走完整路由与服务层，
每个场景使用独立临时 `DATA_DIR`；管理类客户端统一先 POST `/login`（固定自测口令），
另建匿名客户端验证门禁。

```bash
PYTHONPATH=/tmp/pylibs python3 tests/selftest.py   # 有正常装依赖的环境可直接 python3 tests/selftest.py
# 结果：exit=0
# 自测汇总：通过 182 项，失败 0 项
# 全部自测通过 ✅
```

七个场景（运行期断言数）：

- **A 顺利流程（47）**：原 96 项基线中的完整补拍顺利链路（上传/解析、开单快照、
  调序无妨、收齐门控、整单确认一起替换、快照留存、HTML 按钮状态等），登录态下全部保持通过。
- **B 邻格换图冲突（15）**、**C 目标格删除（5）**、**D 边界+调序（7）**、
  **E 持久化/重启（8）**、**F 纯 HTML 表单流程（14）**：原有场景在加入口令登录后
  全部仍通过（E 用同一 `DATA_DIR` 新建两个应用实例并各自登录）。
- **G 口令门禁 + 看片链接（86，本次新增）**，覆盖：
  - 未登录访问 `/`、`/orders`、`/shares` 均 302 带 `next`；`/api/state|orders|shares`
    与未授权上传/签发/撤回/开单均被拦（API 401 `login_required`）；
    `/healthz`、`/api/health`、静态资源、登录页公开；错误口令 401；
    正确口令 + `next=/orders` 回跳、`next=//evil` 被拒回首页；退出后 401；
  - 管理图片 `/media/frame/...` 与补拍单快照 `/media/item/.../target` 未登录 302、
    登录后 200 且字节一致；
  - API 故意乱序提交 `[ids[2],ids[0],ids[4]]` 签发 → 201，固化顺序归一为签发时镜头
    位置 `[ids[0],ids[2],ids[4]]`，token ≥32 字符，播放 JSON 恰为 3 格 seq 0..2；
  - 匿名客户端打开 `/view/<token>` 200、含名称与免登录标识；三张公开图片字节逐一等于
    签发时原图；未知 token / 越界 seq 404；
  - 签发后完全反转调序 + 替换 ids[0] + 删除 ids[4]，链接三张图字节仍全部等于原片，
    看片页仍 `1 / 3`；对照当前镜头已换成新图；
  - 含已删格签发：API 400 `code=frames_missing` 且回传 missing；HTML 跟随重定向后
    页面含「请返回镜头页重新勾选」「本次未生成看片链接」；两种方式后链接总数仍为 1；
    空勾选 / 非法 payload 均 400；
  - HTML 签发第二条 → `/shares` 管理页含 URL/复制/打开/撤回；第二条在调序删格之后
    签发，顺序按当时位置正确归一；
  - API 撤回第一条 → `active=false`+`revoked_at`；其页面 404「看片链接已失效」、
    三张图片全 404；第二条页面/图片不受影响；HTML 撤回第二条 → 302、管理页 flash、
    2 个已撤回徽章、无撤回按钮、第二条 404；撤回不存在 id（HTML/API）404；重复撤回幂等；
  - 同 `DATA_DIR` 新建 `create_app()` 模拟重启：门禁仍在、口令可登录、两条撤回状态持久、
    `images/shares/` 快照落盘；重启后新签发链接由新进程公开读盘播放成功且字节一致。

另外：`python -m compileall` 对 `app/`、`run.py`、`tests/selftest.py` 编译通过。

### 5.2 真实 WSGI 服务器 + curl 网页走查（44 项检查全过）

用与 Dockerfile 相同的入口启动，并使用与 Compose 相同的口令配置
（**不设 `STUDIO_PASSWORD`，即取 `docker-compose.yml` 插值后的同一默认口令
`stopmotion-studio`**；`DATA_DIR=/tmp/shot-final-data`）：

```bash
DATA_DIR=/tmp/shot-final-data python3 /workspace/run.py   # 监听 0.0.0.0:8000
bash /tmp/shot-scripts/final_walk.sh                      # 44 项 curl/字节比对检查
# 终验结果：PASS=44 FAIL=0（exit=0）
```

走查按用户视角完整覆盖「发链接 → 看片 → 撤回」：

1. `/healthz` 200；未登录 `/`、`/orders`、`/shares` 均 302 到 `/login?next=...`，
   `/api/state` 401；登录页含口令表单；错误口令 401；默认口令 `stopmotion-studio`
   登录 302 → `/` 200；
2. HTML 表单 `-F` 上传 6 张现场生成的 PNG → 302 回 `/`，`/api/state` 见 6 格；
   未登录取 `/media/frame/<id>` 302、登录后 200 且 `cmp` 字节一致；
3. 在镜头页用表单字段 `frame_ids`（第 1/3/5 格）+ `share_name` POST `/shares/create`
   → 302 `/shares?created=sh_5ace609368aa`；管理页解析出绝对 URL 与撤回表单；
4. **不带任何 Cookie** 的 curl 打开 `/view/<token>` → 200，页面含链接名与
   「免登录看片链接」；三张 `/share/<token>/frames/0..2` 图片与 `frame-1/3/5.png`
   逐一 `cmp` 一致；错误 token、越界 seq 均 404；
5. 随后真实执行反转调序（API 200）、第 1 格换图（200）、删除第 5 格（200），
   再取链接三张图，`cmp` 仍分别等于签发时的 `frame-1/3/5.png`；
6. 用含已删格的选择再次签发：API 返回 `400 {"code":"frames_missing","missing":[...]}`；
   HTML 流程跟随重定向后页面出现「请返回镜头页重新勾选」「本次未生成看片链接」；
   `/api/shares` 计数仍为 1；
7. 签发第二条（API 201，匿名可看）；HTML 表单撤回第一条 → 302 `/shares`，
   第一条 `/view` 与图片立即 404 且渲染「看片链接已失效」；第二条仍 200；
   API 撤回第二条后其页面/图片也 404；
8. `POST /logout` → 302 `?logged_out=1`；此后 `/api/state` 401、`/` 302。

服务器访问日志中 **0 条 Traceback、0 个 5xx**（预期的 401/400/404/405 均为被验证的
门禁或拒绝路径；其中一次 405 是 curl 显式 `-X POST -L` 强制对重定向后的 `/shares`
继续 POST 造成的测试工具现象，浏览器表单按 302→GET 正常，自测 G 的
`follow_redirects` 路径已覆盖）。

Compose 配置核对：`docker-compose.yml` 经 PyYAML 解析，服务 `pickup-web` 的
build/ports(`8000:8000`)/volumes(`./data:/app/data`)/environment 结构正确；
其中 `STUDIO_PASSWORD: "${STUDIO_PASSWORD:-stopmotion-studio}"` 的兜底值与
`app/config.py` 的 `DEFAULT_STUDIO_PASSWORD` 一致（脚本断言 `match: True`）；
Dockerfile 语法与指令保持可用并新增同名 ENV 默认值。

此外，开发期还做过一轮带独立口令（`STUDIO_PASSWORD=smoke-pass`）的人工 curl 走查，
覆盖了登录页 HTML、`/shares` 管理页渲染标记（`id="select-form"`、
`formaction="/shares/create"`、`id="create-share-btn"`、5 个 `form="select-form"`
勾选框等）与全部相同业务链路，结果与终验脚本一致。

## 6. 未完成的部分 / 已知限制（如实说明）

1. **未能在本沙箱实际运行 Docker Compose**：环境中没有 `docker`/`podman` CLI、
   没有 Docker 守护进程 socket，当前用户 uid 1001 且无 sudo/root，无法安装或启动。
   已完成的等价验证：Compose YAML 解析与结构/口令一致性校验、Dockerfile 指令审查、
   依赖版本与本地实测一致（Flask 3.1.3 / Pillow 13.0.0 / Python 3.11.2）、
   以及用容器内相同入口 `python run.py` 和相同环境变量在真实端口完成 44 项 HTTP 走查
   与 182 项 test-client 断言。**在有 Docker 的机器上执行
   `docker compose up --build` 应可直接运行；这一步本环境未执行。**
2. **前端 JS 未做真实浏览器自动化测试**（环境无 Chromium/Firefox/Playwright）：
   播放器、拖拽、复制链接等只做了代码实现、静态资源可达性与服务端渲染/HTTP 层验证；
   所有增强功能都有原生表单按钮兜底（发链接/开单共用勾选与 `formaction`，
   撤回/登录均为普通 POST 表单），业务正确性由 Flask test client 与 curl 覆盖。
3. **鉴权为单一口令、单会话角色**：一个工作室口令即可管理全部镜头/补拍单/链接，
   没有多用户账号、角色权限、操作审计、登录失败限速/锁定与口令修改界面；
   口令通过环境变量/Compose 配置注入，适合本机或可信内网小团队。
   会话为 Flask 签名 Cookie（服务端不存 session），重启进程且 `SECRET_KEY`
   持久化时会话仍有效；若更换 `SECRET_KEY` 需重新登录。
4. **看片链接安全模型**：token 为 ~192 bit 随机值，持有链接者即可看该快照；
   链接不可枚举、可单条撤回即失效。但 token 出现在 URL 中，可能经浏览器历史、
   代理日志、Referer 泄露；看片页与图片已加 `no-store`，未加 Referrer-Policy 等
   额外头。撤回保留快照文件（不做物理删除），仅靠数据库标志封路由。
5. **仅支持 PNG**：不接受 JPEG/视频；单次请求总体上限约 72MB、单图默认 64MB
   （`MAX_UPLOAD_MB` 可调）。
6. **不做磁盘 GC**：画格换图/确认替换的旧版本文件、补拍单快照、看片链接快照都保留
   （订单删除会清理该单目录；看片链接撤回/删除目前不清理 `images/shares/<id>`），
   长期使用需自行清理或加 GC。
7. 查单核对为**打开页面/点击确认时实时计算**，没有 WebSocket 自动推送或定时轮询。
8. 未实现视频/帧序列导出、洋葱皮、绘图标注、协作锁等超出本次需求的功能。

## 7. 交付文件核对

本次在原项目基础上新增/修改（仓库 git 索引处于基准归档的特殊状态：原文件在索引中为
已删除、工作区为重新落盘的未跟踪副本；以下均为 `/workspace` 工作区中的实际文件，
**未代为 git 提交**）：

- 工程配置：
  - 修改 `docker-compose.yml`（新增 `STUDIO_PASSWORD` 注入与说明注释）；
  - 修改 `Dockerfile`（ENV 增加 `STUDIO_PASSWORD=stopmotion-studio`）；
  - 新增 `.env.example`（口令/密钥环境变量样例）；
  - `requirements.txt`、`run.py`、`.dockerignore`、`.gitignore` 保持可用。
- 应用后端：
  - 修改 `app/__init__.py`（建 `images/shares` 目录、装载口令配置、
    `before_request` 工作室口令门禁白名单）；
  - 修改 `app/config.py`（`DEFAULT_STUDIO_PASSWORD` / `studio_password()`、
    `SHARES_DIR`）；
  - 修改 `app/db.py`（Schema 增加 `shares`、`share_items` 两表与索引）；
  - 修改 `app/services.py`（新增 `ShareSelectionError` 与看片链接签发/列表/详情/
    查看/取图/撤回全部领域逻辑）；
  - 修改 `app/routes.py`（新增 `/login`、`/logout`、`/shares`、
    `/shares/create`、`/shares/<id>/revoke`、`/view/<token>`、
    `/share/<token>/frames/<seq>`；`_is_safe_next` 等）；
  - 修改 `app/api.py`（新增 `/api/shares*` 四个端点，签发拒发返回 `frames_missing`）。
- 模板与静态：
  - 修改 `app/templates/base.html`（顶栏增加「看片链接」入口与「退出登录」表单、
    页脚口令提示）；
  - 修改 `app/templates/index.html`（勾选条改为单表单双动作：开补拍单 /
    `formaction` 发看片链接，新增看片名称框与管理入口，勾选框关联 `select-form`）；
  - 新增 `app/templates/login.html`（独立工作室登录页）；
  - 新增 `app/templates/shares.html`（链接列表、完整 URL、复制、打开、单条撤回）；
  - 新增 `app/templates/share_view.html`（外部免登录播放器页，复用 `_player.html`）；
  - 新增 `app/templates/share_closed.html`（撤回/不存在的 404 失效页）；
  - 修改 `app/static/app.js`（勾选计数同时启用两个按钮、复制链接带兜底）；
  - 修改 `app/static/app.css`（登录页、链接管理行、`btn-share`、看片页/失效页、
    响应式样式）。
- 测试与文档：
  - 修改 `tests/selftest.py`（固定自测口令与登录辅助；A–F 场景接入登录；
    新增场景 G 共 86 项运行期断言；总计 **182 项全部通过**）；
  - 修改 `README.md`（本文件）。

运行期数据：终验 HTTP 走查使用 `/tmp/shot-final-data`，开发期走查使用
`/tmp/shot-review-smoke-data`，自测全部使用 `tempfile` 临时目录，均未在仓库内留下
运行数据；`/workspace/data` 不存在（`.gitignore` 已忽略 `data/` 与 `__pycache__/`）。
