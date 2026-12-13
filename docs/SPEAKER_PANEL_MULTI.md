## 多台音箱怎么配（不用 AI 也能照着做）

### 先说结论

**一台音箱 = 一份桥接实例。**

这套桥接启动时只读两个值：听哪台（`MA_DEVICE_ID`）、往哪台放（`MA_PLAYER_ID`），
它没有“设备→播放器”的对照表。所以两台音箱就要跑两份，互不干扰。

> 为什么 TrackFerry 一份就够？因为它不经过 MA 的播放器，而是把音频地址直接推给说话的那台音箱，
> 天然支持多台。这套走 MA，MA 里每台音箱是独立的播放器对象，所以只能一对一。

---

### 第 1 步：先把两台的 ID 查出来

打开面板 `http://<NAS>:18790`，或者用 MA 网页看「设置 → 播放器」，记下：

| 你要记的 | 在哪看 | 例子 |
|---|---|---|
| 音箱的设备 ID | 桥接面板/日志里 `device=xxxx` | `20e70c71-49fc-470e-...` |
| MA 里对应的播放器 ID | MA 播放器列表 | `up400bde4c` |

设备 ID 也可以从日志里抄：

```
[ConversationMonitor] Device added to monitoring: Redmi小爱触屏音箱Pro 8英寸 (1403731467:20e70c71-49fc-470e-8b6d-e3fc7e8a5977)
                                                                                    ↑ 冒号后面这段就是设备 ID
```

---

### 第 2 步：第一台（照原来的装法，不用改）

如果你已经有一台跑通了，**保持不动**。它的参数是：

```
MA_DEVICE_ID = 第一台的设备 ID
MA_PLAYER_ID = 第一台对应的 MA 播放器
MIOT_PORT    = 8776（默认）
```

---

### 第 3 步：第二台，复制一份

假设第一台的数据目录是 `/share/fnmusic-ma-isolated-20261129`，
第二台我们用 `/share/fnmusic-ma-redmi`：

```bash
# 1) 建目录
mkdir -p /share/fnmusic-ma-redmi/{data,admin}

# 2) 复制程序（只复制运行需要的，不要复制第一台的数据）
cp /share/fnmusic-ma-isolated-20261129/auth-host/*.mjs /share/fnmusic-ma-redmi/
cp /share/fnmusic-ma-isolated-20261129/takeover/main.js /share/fnmusic-ma-redmi/main.js

# 3) 复制账号（账号是共用的，数据要单独一份）
cp /share/fnmusic-ma-isolated-20261129/data/storage.json /share/fnmusic-ma-redmi/data/storage.json
cp -a /share/fnmusic-ma-isolated-20261129/admin/. /share/fnmusic-ma-redmi/admin/

# 4) 关键：目录权限必须是容器能写的
#    不设会报 EACCES: permission denied, open '/data/ma/storage.json.tmp'
#    然后账号加载失败，表现为“设备不存在或未启用管理”，消息全部被丢弃
chmod -R a+rwX /share/fnmusic-ma-redmi/data /share/fnmusic-ma-redmi/admin
```

**把第二台的 devices 改成只管理它自己**（这一步最容易漏）：

打开 `/share/fnmusic-ma-redmi/data/storage.json`，找到 `accounts` 里那个数组的 `devices`，
把第二台设成 `"managed": true`，其他台设成 `false`。改完长这样：

```json
"devices": [
  {"device_id": "20e70c71-...", "device_name": "Redmi小爱触屏音箱Pro 8英寸", "managed": true,  ...},
  {"device_id": "70ba5b78-...", "device_name": "Xiaomi 智能音箱 Pro",      "managed": false, ...}
]
```

---

### 第 4 步：起第二份容器

```bash
docker run -d --name fnmusic-ma-redmi --network host --restart unless-stopped \
  -v /share/fnmusic-ma-redmi/ma.mjs:/app/host/ma.mjs \
  -v /share/fnmusic-ma-redmi/launcher.mjs:/app/host/launcher.mjs \
  -v /share/fnmusic-ma-redmi/ma-admin.mjs:/app/host/ma-admin.mjs \
  -v /share/fnmusic-ma-redmi/main.js:/app/bundle/main.js:ro \
  -v /share/fnmusic-ma-redmi/data:/data/ma \
  -v /share/fnmusic-ma-redmi/admin:/data/admin \
  -e MIOT_TOKEN="<第一台容器里的 MIOT_TOKEN>" \
  -e MA_TOKEN="<第一台容器里的 MA_TOKEN>" \
  -e MA_DEVICE_ID=20e70c71-... \
  -e MA_PLAYER_ID=up400bde4c \
  -e MA_ACCOUNT_ID=<你的小米账号 id> \
  -e MA_WS_URL=ws://<NAS>:8095/ws \
  -e MUSIC_BACKEND=ma \
  -e MIOT_DATA_DIR=/data/ma \
  -e MIOT_PORT=8777 \
  -e MIOT_HOST=127.0.0.1 \
  local/fnmusic-ma-isolated:provider-search-20261129
```

**两个必须改的值**：

| 参数 | 说明 |
|---|---|
| `MA_DEVICE_ID` | 改成第二台的设备 ID |
| `MA_PLAYER_ID` | 改成第二台在 MA 里的播放器 ID |
| `MIOT_PORT` | 第二份要用 **8777**，不能和第一份的 8776 撞 |
| `--name` | 换个名字，别和第一份重名 |

两个令牌怎么取（不用打印出来，直接抄进命令即可）：

```bash
docker inspect fnmusic-ma-isolated-empty-20261129 --format '{{range .Config.Env}}{{println .}}{{end}}' | grep -E '^(MIOT_TOKEN|MA_TOKEN)='
```

---

### 第 5 步：确认它真的在听

```bash
docker logs --tail 12 fnmusic-ma-redmi | grep -E "Started|token login|Baseline"
```

正确的样子（`devices=1` 才对）：

```
[ConversationMonitor] Started, devices=1 callbacks=1 interval=2s
[auth] autoLoginAccount: token login succeeded, account=...
[ConversationMonitor] Baseline primed device=20e70c71-... name=Redmi小爱触屏音箱Pro 8英寸
```

然后对第二台说「播放稻香」，日志应该出现：

```
addMessage q="播放稻香"
[VoiceDispatcher] routing ... intent=song
[MA] search ...
```

MA 那边会看到 `Streaming to Redmi… via RAOP`。

---

### 第 6 步：让面板同时显示两份（可选）

面板的 `PANEL_BRIDGE_CONTAINER` 支持用**逗号分隔**写多个容器：

```bash
-e PANEL_BRIDGE_CONTAINER=fnmusic-ma-isolated-empty-20261129,fnmusic-ma-redmi
```

页面的「语音桥接」区块就会分别显示每份的登录/监听状态，以及最近说了什么。

---

### 常见错误对照表

| 现象 | 原因 | 处理 |
|---|---|---|
| `EACCES: permission denied, storage.json.tmp` | 数据目录容器写不了 | `chmod -R a+rwX <数据目录>` 后重启 |
| 说了话日志只有 `addMessage`，没有 `routing` | 这台在 devices 里 `managed` 是 false | 改成 true，重启 |
| `no valid login method` | 账号里缺 `services.micoapi` | 在面板重新扫码一次，会自动补 |
| `Queue ... is not available` | 那台在 MA 里掉线了 | 重启 MA 容器 |
| 提示 `ma_private_url_and_token_required` | 少了 `MA_TOKEN` | 从第一台容器抄过来 |
| 两份都收到同一句话 | 两台都在监听同一设备 | 检查各自的 devices managed 设置 |
