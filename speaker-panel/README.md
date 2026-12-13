# 音箱控制面板（speaker-panel）

一个独立端口的网页，用来**操作**小爱音箱和 Music Assistant。

- 语音那条链路（听小爱 → 找歌 → 放歌）仍然由 **miot-service 桥接**负责，本面板不动它
- 面板通过 Music Assistant 的 **HTTP JSON-RPC 接口**工作，只用 Python 标准库，没有额外依赖
- **扫码绑定也在面板里做**，扫完会自动把账号写进桥接并重启桥接，桥接直接可用

```
说「小爱同学，播放稻香」
        ↓
  miot-service（听 + 判定 + 调 MA）        ← 不动
        ↓
     MA → AirPlay → 音箱

打开 http://<NAS>:18790
        ↓
  speaker-panel（本目录）
      ├── 读桥接的账号（显示已绑定，不用重复扫）
      ├── 扫码绑定（扫完写回桥接并重启它）
      └── 直连 MA：播放器 / 点歌 / 队列 / 控制
```

## 目录

| 文件 | 作用 |
|---|---|
| `server.py` | 页面服务：登录会话、静态页、MA 接口代理、米家扫码、账号交接 |
| `xiaomi_qr.py` | 米家扫码：申请二维码 / 后台长轮询 / 换 serviceToken |
| `index.html` | 页面本体（深色，移动端优先） |
| `login.html` | 访问密码页 |

## 依赖

- Python 3.12（**只用标准库**）
- Music Assistant（HTTP 接口 + 一个长期令牌）
- miot-service 桥接容器（负责语音；本面板会读写它的 `storage.json` 并重启它）
- Docker socket（用于重启桥接容器）

## 环境变量

| 变量 | 必填 | 说明 |
|---|---|---|
| `PANEL_PASSWORD` | ✅ | 页面访问密码，至少 8 位 |
| `PANEL_STATIC` | ✅ | 静态文件目录（通常是 `/s`） |
| `PANEL_MA_URL` | ✅ | MA 地址，如 `http://127.0.0.1:8095` |
| `PANEL_MA_TOKEN_FILE` | ✅ | 存放 MA 长期令牌的文件 |
| `PANEL_FN_STORAGE` | | 桥接的 `storage.json`，默认 `/fn-data/storage.json` |
| `PANEL_BRIDGE_CONTAINER` | | 桥接容器名；填了才会在扫码后自动写回并重启 |
| `PANEL_VOLUME` | | 点歌前把音量抬到多少，默认 `45` |

## 启动

```bash
docker run -d --name speaker-panel --network host \
  -v /share/speaker-panel:/s \
  -v /share/fnmusic-ma-isolated-20261129/data:/fn-data \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -e PANEL_PASSWORD='换成你自己的密码' -e PANEL_STATIC=/s \
  -e PANEL_MA_URL=http://127.0.0.1:8095 -e PANEL_MA_TOKEN_FILE=/s/ma-token \
  -e PANEL_BRIDGE_CONTAINER=fnmusic-ma-isolated-20261129 \
  -w /s python:3.12-slim python3 /s/server.py --port 18790
```

MA 的长期令牌放在 `/share/speaker-panel/ma-token`（文件内容就是令牌本身）。

## 扫码绑定的正确做法

面板把三件事都放在服务端做，这是别人反馈“扫不上”的三个真实原因：

1. **二维码图片由服务端代取**
   小米返回的 `qr` 是图片地址，浏览器直接 `<img src>` 容易变成破图。
   服务端带 Cookie 取回字节、校验 `\x89PNG` 头后再吐给前端。

2. **长轮询只能有一个在飞**
   页面每 2 秒问一次，而小米的 `lp` 会挂住约 30 秒；两次叠在一起会被判“二维码已过期”。
   本服务用**后台线程自己轮询**，页面只读内存状态。

3. **必须有“查当前扫码状态”的接口**
   否则扫完页面永远停在 pending，最后自己判定超时。

### 扫码用哪个 SID
```
取二维码：sid=mijia
换 token：sid=micoapi
```
两个不能混，这是最容易错的地方。

### 扫完之后账号怎么交给桥接
```
面板拿到 pass_token / user_id
   ↓
停掉桥接容器（避免它退出时把自己的旧状态写回去）
   ↓
改写 storage.json 里的 accounts[0]
   ↓
启动桥接容器
```
所以只要 `PANEL_BRIDGE_CONTAINER` 填对，**扫一次码，桥接就能直接开始工作**，不用再在桥接里扫第二次。


## 页面上的「语音桥接」

面板会读桥接容器的日志（通过 docker.sock），把状态直接显示在页面上：

- **账号是否已登录**（`token login succeeded` / `no valid login method`）
- **监听是否在跑**、轮询间隔几秒
- **最近 5 条语音**（`addMessage q="..."`）

所以打开一个页面就能判断：是没登录、没在听、还是听到了但没找到歌。

## 页面能做什么

| 区块 | 功能 |
|---|---|
| 小爱账号 | 显示是否已绑定（来自桥接）；可扫码 / 重新扫码 |
| 目标 | MA 的播放器与分组，显示在线状态，点选即切换 |
| 控制 | 继续 / 暂停 / 下一首 / 停止 |
| 点歌 | 搜 MA 曲库，点结果直接播放（会先把音量抬到 45） |
| 队列 | 当前队列 80 首，当前曲目高亮 |

## 已知限制

- **「试听版…」这句话压不住**：小米智能音箱 Pro（OH2P）的固件行为，只有实体键能停
- **MA 播放器音量会被保存**，长期偏低（我遇到过 4–10）会出现「进度条走但没声音」；
  面板点歌时会自动抬到 45，手动播放时请在 MA 里调高
- **淡入淡出是每台播放器各自的设置**，新加的音箱默认关闭
- MA 搜索会等最慢的音源；某个源接口挂了（日志持续 5xx）会拖到数秒，把它关掉

## 安全

- 页面需要密码，Cookie 为 HttpOnly + SameSite=Strict，会话 12 小时
- 挂载了 `docker.sock` 才能重启桥接；不需要自动交接的话可以去掉这个挂载
- 不建议直接暴露到公网
