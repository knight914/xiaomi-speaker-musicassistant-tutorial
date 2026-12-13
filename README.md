# 小米音箱 × Music Assistant 部署教程（非官方）

把小爱音箱的新对话请求转交给 Music Assistant（MA）搜索和播放。本项目不是 MA、小米、MiAir 或任何音源插件的官方项目，也不提供音乐资源、会员或版权绕过。

## 在 Home Assistant 应用商店安装（0.1.1 实验版）

[![打开 Home Assistant 并预填应用仓库](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fknight914%2Fxiaomi-speaker-musicassistant-tutorial)

本教程适用于带 Supervisor 的 Home Assistant OS（**amd64 / aarch64**）。**HA Container 没有 Supervisor，不能从应用商店安装此应用**；请用[独立 Docker 教程](docs/DEPLOYMENT.md)（独立运行桥接，不是在 HA 内安装应用）。新版 2026.11/2026.12 的逐屏安装、分支验收 URL、配置顺序和故障定位见[完整应用安装指南](docs/HA_APP_STORE_COMPLETE_INSTALL.md)。

### 添加仓库并安装

1. 在 **Home Assistant** 里打开 **设置 → 应用**（旧称「加载项」）**→ 安装应用 / 应用商店 → 右上角 ⋮ → 仓库**。旧版的商店可能叫「加载项商店」。
2. 粘贴下面的 **GitHub 仓库根 URL**，点击 **添加**：

   ```text
   https://github.com/knight914/xiaomi-speaker-musicassistant-tutorial
   ```

   也可以用官方 [My Home Assistant 一键打开添加仓库](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fknight914%2Fxiaomi-speaker-musicassistant-tutorial)：它只预填地址，你仍需在自己的 HA 里确认添加。
3. 添加成功后，Supervisor 会自动同步仓库列表。回到商店搜索 **Xiaomi Speaker Music Assistant**，打开详情，点击 **安装**。只有点击安装，Supervisor 才会按 `amd64` 或 `aarch64` 自动拉取对应的公开 GHCR 镜像；不用手动 `docker pull`，也不用登录 GHCR。添加仓库不会自动安装，安装也不会自动启用监听。

**别用 Marketplace 的「从 GitHub 链接添加」。** 如果截图中出现 `holds apps` 或 `Marketplace does not install apps`，说明进错入口；回到上面的 HA **应用商店 → ⋮ → 仓库**。

### 启动和配置

1. 先在 MA 手动向目标单独播放器播放，确认音箱实际出声；只有队列进度不算通过。安装完成后，手动点 **启动 → 打开 Web UI**。
2. 填写内网 MA WebSocket 地址，以及从 **MA 自己的用户菜单**创建的普通用户长期令牌（不是 HA 令牌）。用你自己的小米账号扫码确认，将一台实际发现的小米音箱映射到一个单独的 MA 播放器。
3. **首次安装及每次重启后，监听都是关闭的。** 核对单设备映射后，在 Web UI 中显式启用监听并应用。见[配置细节](xiaomi_speaker_ma/DOCS.md)。

**快速排查：** 如果在正确入口仍**添加仓库失败**，确认粘贴的是仓库根 URL、Supervisor 能访问 `github.com`，再看 Supervisor 日志；如果应用**已显示但点安装失败**，看 Supervisor 日志中的安装或镜像拉取错误，检查 Supervisor 到 `ghcr.io` 的网络以及架构是否为 `amd64` / `aarch64`。两种故障不要混在一起排查。

0.1.1 是实验版。双架构镜像构建和空配置容器测试不等于 HAOS 应用商店、Ingress、真实账号或音箱出声的端到端验收；不承诺全机型兼容。

## 思路来源与特别鸣谢

特别感谢以下项目与作者：

- [le5inioo/fnmusic-miot](https://github.com/le5inioo/fnmusic-miot)：本项目主要思路来源。感谢其“小爱语音监听/分流”的架构，本项目在此基础上改接 MA 后端；并非复制其全部功能。
- [songloft-org/songloft-plugin-miot](https://github.com/songloft-org/songloft-plugin-miot)：底层 MIOT 能力上游；其 Apache-2.0 归属按 [NOTICE.md](NOTICE.md) 和 `LICENSE.upstream` 保留。
- [Music Assistant 官方安装文档](https://www.music-assistant.io/installation/)：MA 本体请按官方文档安装。
- [MiAir Next](https://github.com/mrdeer1997/miair-next)：仅作为 MiAir 相关参考；链接当前返回 404，无法据此核实其机型或 SSH 要求，因此不宣称全部小爱兼容，也不宣称必须越狱或 SSH。
- 国内扩展参考：[GitHub releases 3.5.0](https://github.com/andychao2024/music-assistant-providers/releases/tag/3.5.0)、[Gitee 仓库](https://gitee.com/andychao2020/music-assistant-providers)。它们是可选的第三方 MA 音源插件，不是 MA 本体、不是本项目必需，也不是官方合作；请按原项目兼容版本安装。插件和音源的可用性、完整性、合法性由使用者自行确认。

## 前期准备（先看这部分）

1. **安装并验证 MA**：按 [MA 官方安装文档](https://www.music-assistant.io/installation/) 部署。先在 MA 界面手动向目标单独播放器播放，并由真人确认音箱实际出声，再接本项目。队列有进度不算通过。
2. **播放器/音源**：使用 MA 已配置的播放器与音源。国内音源插件仅在你确有需要时按其 3.5.0/原项目兼容说明安装；不要把插件当作 MA 安装步骤或本项目依赖，也不要把第三方宣传语当作兼容性保证。
3. **MiAir（仅特定场景需要）**：只有在目标小爱设备没有可用的 MA 原生输出/播放器接入时，才考虑可核实来源、适配对应型号的 MiAir 实现。上述历史参考链接不可用，不是可执行安装入口；未找到可用文档前停在这里。MiAir 的支持机型、硬件要求、是否需要 SSH 只能以该项目当前文档为准；本项目不声称所有“小爱”都支持，不要求越狱。小爱音箱 SSH 不是本项目必需，前期 SSH 仅用于排障。
4. **宿主机**：Linux Docker 示例需要 Node.js 22、npm、Git、Docker，以及能访问 MA WebSocket 和小米服务的网络。这里的宿主机要求与 MiAir 支持机型是两回事：不要用其中一方的要求替代另一方。
5. **认证**：从 **MA 自己的用户菜单**创建专用长期用户 JWT。它是 MA 普通用户令牌，不是 Home Assistant system token、HA 长期令牌或集成内部令牌。另准备可扫码登录目标音箱的小米账号。
6. **安全与网络**：服务只放在可信私网/本机，令牌和环境文件权限设为 600，不公网暴露。v1 只支持一台显式 mapping：`MA_ACCOUNT_ID`、`MA_DEVICE_ID`、`MA_PLAYER_ID` 三者分别来自本项目小米账号、设备和 MA 播放器，不能凭名称猜测。

## AI 部署入口

把本仓库地址交给其他 AI 时，先要求读取 [AGENTS.md](AGENTS.md)，然后在目标 Linux 宿主机运行 `sh scripts/preflight.sh`（只读检查，不安装、不控制 MA/HA、不读取 secret）。部署需要真人确认 MA 手动出声、提供本机认证和真实扫码，**不是无人值守一键完成**。

仓库：[knight914/xiaomi-speaker-musicassistant-tutorial](https://github.com/knight914/xiaomi-speaker-musicassistant-tutorial)。

## 本项目部署步骤

**从零操作请直接打开 [逐步部署教程](docs/DEPLOYMENT.md)**：每一步都有命令、预期结果和错误处理，按“MA 手动出声 → 默认仓库构建 → 独立目录/令牌 → Docker → 本地 HTTPS 扫码 → 停机单台映射 → 只读检查 → 最后开启监听”的顺序执行。

直接克隆本仓库默认首页对应的 **main**，无需切换文档分支；完整克隆与构建命令见教程第 2 节。本桥接使用**独立 Docker 容器**，不是 MA 本体或其音源插件。固定路径为 `/opt/fnmusic-miot-ma`（源码）和 `/srv/fnmusic-miot-ma`（全新私密数据），不会复用旧飞牛数据。

`ma-admin.mjs` 是需要单独启动的临时登录辅助进程，不是主服务自动启动的网页。教程给出证书、Basic 登录、普通 SSH 转发及关闭方法；设备管理不使用不存在的 HTTP API，而使用 `docs/helpers` 下的停机维护脚本。首次默认关闭监听和语音；真实单台 mapping 和只读检查完成后才启用。本文档更新未操作现网设备；也不声称全新 Docker 真机部署已实测。

## 可以尝试的语音

在监听已启用且 mapping 正确后，可说：

- “播放一首周杰伦的歌”
- “来首 [歌名]”
- “上一首 / 下一首 / 暂停 / 继续 / 停止”

搜索和播放由 MA 及其已配置音源决定。首次验证建议从明确歌名开始。

## 额外：独立端口的音箱控制面板

桥接负责「听 + 放」，但想临时换台音箱、点一首歌、看看队列，还得开 MA 页面。
`sppython` 这套面板（源码见 [`speaker-panel/`](speaker-panel)，说明见 [控制面板文档](docs/SPEAKER_PANEL.md)）补的正是这一块，
**并且把最容易失败的米家扫码也收进来了**：

```text
说一句 → miot-service（不动）→ MA → 音箱
打开 http://<NAS>:18790 → 面板：选音箱 / 点歌 / 扫码绑定
```

- 页面：播放器/分组、点歌搜索、暂停/继续/下一首/停止、队列与进度
- 米家扫码：服务端代取二维码 PNG、服务端后台长轮询、扫完自动把账号写进桥接并重启它
- 只用 Python 标准库，通过 MA 的 HTTP 接口工作，不需要额外组件
- 访问需要密码（`PANEL_PASSWORD`），会话 12 小时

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

已知限制：OH2P 型号的「试听版」播报压不住（固件行为）；MA 播放器音量偏低会出现
“进度在走但没声音”，面板点歌会自动抬到 45；淡入淡出是每台播放器各自设置。

### 多台音箱

**一台音箱 = 一份桥接实例**（桥接只读一个设备 ID 和一个播放器 ID，没有设备对照表）。
第二台的完整做法、必改参数、权限坑与错误对照表，见
[多台音箱配置说明](docs/SPEAKER_PANEL_MULTI.md)。



## 限制与安全边界

- 本项目只保证当前实现的单设备路径，不保证不同小爱型号、MiAir 机型、MA 版本、播放器、插件或音源都兼容；先按各自官方/原项目文档验证。
- 小爱可能先播原生试听或提示会员；本项目不能保证零延迟、消除原生提示或绕过会员/地区/版权限制。
- 不支持 AI 聊天、音量/定时、多房间自动编排等旧入口；网络、供应商和 MA API 变化可能影响结果。
- 不公开二维码、cookie、JWT、设备 ID、原始对话、日志或 `storage.json`。若凭据进入 Git 或日志，应立即吊销并更换；仅删除 README 不会清理 Git 历史。
- 源码、上游归属和许可证见 [NOTICE.md](NOTICE.md)、`LICENSE` 与 `LICENSE.upstream`。本项目为非官方适配，不能冒称与上述项目有官方合作。

## 接管策略与支持矩阵

`MA_TAKEOVER_MODE=none|stop_idle_play` 默认 `none`，普通播放直接交给 MA，不额外 stop。MiAir 若需要先释放连接，显式用 `stop_idle_play`；只映射目标单独设备，拒绝同步/分组播放器和共享队列，确认 idle 后才 replace；失败不重试 stop、不清队列。配置方法见教程。

| 环境/能力 | 验证状态 |
| --- | --- |
| Node.js 22 + npm 构建与隔离 fixture | 本轮实际版本与结果见 AUDIT |
| 不同 player ID 的 none / stop_idle_play | 合成 fixture 验证，不代表所有协议真机兼容 |
| Linux Docker Engine + host 网络 | 文档支持的部署目标；本轮未安装 Docker，未做 fresh Docker 验证 |
| Docker Desktop、Windows、macOS、iOS 容器部署 | 未验证，不宣称支持 |
| MA / MiAir / 音箱型号 / 第三方音源版本 | 不提供通用已测版本承诺；先由部署者在 MA 手动播放实际出声 |
| 小米扫码与真机端到端 | 需要真人操作，本轮未重新验证，不能从 fixture 推断成功 |

## 0.1.1：账号密码与原生扫码并存

在 Web UI 的「小米登录」可选择账号密码或原生扫码；密码登录仅在受信任的 HTTPS HA 页面启用，提交后清空输入且不保存明文密码。支持同一会话内的图形验证码（3 分钟有效）；短信、邮箱和风险验证未提供完整交互，遇到此类要求会明确显示未登录成功并停止认证 worker，请改用原生扫码在小米官方界面完成确认。不自动重试、不绕过风控。登录成功仍保持监听关闭，读取真实设备并核对单设备映射后才手动启用。

已有 0.1.0 用户需在 HA 应用商店刷新/检查更新、确认应用版本 0.1.1 后更新并重新打开 Web UI；仅添加仓库不自动更新运行中的应用。旧镜像标签 0.1.0 不会被覆盖。升级不等于真机验收；请先确认 MA 单独播放器真实出声，不要在聊天提交凭据。详情见[密码登录支持与安全限制](https://github.com/knight914/xiaomi-speaker-musicassistant-tutorial/blob/main/docs/HA_PASSWORD_LOGIN.md)。
