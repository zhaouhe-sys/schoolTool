# 校园事务助手：开发中

当前交付为独立 SQLite 数据层、本地 HTTP API 和待办页面，不是完整首版。未连接真实 QQ、学习通或雨课堂。

## 启动、停止与重启

在本目录运行 `powershell -ExecutionPolicy Bypass -File .\start.ps1`，按提示输入自己生成的至少24字符本地令牌。浏览器打开 http://127.0.0.1:8765 ，填入相同令牌。令牌只保留在进程环境和页面内存，不写入数据库。关闭页面后须重新输入。

Ctrl+C 停止，再运行启动脚本即可重启，任务保存在本目录 local.sqlite。此阶段仅监听本机；页面布局适配手机，但尚未开放手机网络访问。无定时任务、无群发、无云端模型请求。

停止服务后，可手动删除本目录 local.sqlite 清空本地任务。当前尚未登录教学平台，因此没有平台登录态需要退出。不要删除现有 Aurabot 数据。

API 使用 Authorization: Bearer 本地令牌。GET /api/tasks、/api/sources、/api/history/任务ID；POST /api/ingest 接收 store.py 定义的结构化任务；POST /api/edit 接收 id 和 changes。当前没有开放不受控的原文自动导入。

页面支持今天、未来七天、全部未完成、待确认、已完成、课程与平台过滤、原始依据和修改历史、完成/忽略/恢复及修改截止。今天按北京时间计算。

## 本地验证

已用 Python 3.14.9；零第三方依赖。

```powershell
cd $PSScriptRoot
python -m unittest -v
```

支持结构化任务写入、来源维度去重、缺截止时间待确认、原始依据、修改历史、手工状态与同步值分离、同步失败保留原任务。测试使用临时数据库与明确模拟数据，不读取个人数据。

## 环境检查（2026-11-03）

- Windows 可访问；原工作目录没有已有源码。
- D:\Aurabot\snowluma 包版本 2.2.1，存在对应 Node 进程，本机 5099 监听。未验证登录、OneBot消息收发及历史覆盖。
- D:\DSH 存在 DeepSeek Harness 运行进程。version 文件为 44.7.0，尚未核对其是否为应用产品版本。
- 没有覆盖原配置，没有安装第二套机器人，没有发送群消息。

## 未完成

## QQ 扩展（未安装、未实群验证）

新增 `aurabot/campus-tasks/index.mjs`。使用本机已核对的扩展API：onebot原始事件监听与主人私聊工具。默认收集关闭、模型发送关闭、选群为空。配置并启用后，仅处理选定群；send钩子阻止向这些源群发送消息。私人查询工具只对配置的本人QQ且Aurabot认定的主人开放，修改工具执行时再次校验。

仅在确认测试群和模型数据发送范围后，将 campus-tasks 目录复制到 `%USERPROFILE%\.dsh\plugins-data\aurabot\modules\` 并在面板配置。本次没有自动安装，避免未选定群和未确认模型披露范围时开始采集。服务令牌与页面相同，插件使用现有DSH模型，无须另建会话或第二套机器人。

提取发送最多6000字符当前正文和最多5条内存上下文给当前模型；不发送附件内容。附件标记未解析并进入待确认。模型输出经过JSON字段与带时区日期校验。原始事件先落库，处理成功再标记，重复事件不重复建任务。后续通知只记录related_source_id候选关联，不自动覆盖旧任务。

GET /api/coverage 提供本地收集起点、最早观察消息及处理计数，绝不表示完整历史覆盖。尚未实现断线历史补采、积压事件自动重试、重启后上下文恢复。私聊工具可查询及修改，但未在真实Aurabot会话中验证挂载与工具调用。

测试：`python -m unittest -v`；`node --test aurabot.test.mjs`。模拟测试与真实平台结果分开。

QQ监听；AI提取；平台读取；MCP；提醒；匿名导出及完整验收。已定位本机 Aurabot 扩展接口并审查三个上游固定提交，详见 UPSTREAM.md。当前代码为原创，未复制上游代码，不对上游代码重新声明许可证。

下一步先完成现有链路和只读接口审查；用户仅需在实际接入时选择测试群、选定课程并亲自完成登录。不要在聊天中发送密码或密钥。
## 选课与手动刷新

本地工具 course_sync.py 读取选定班级的作业。学习通复用 ChaoxingClient，雨课堂复用区域登录态及上游业务接口。先按 UPSTREAM.md 检出对应提交。学习通的 Python 环境需要 requests 和 pycryptodome。雨课堂读取使用 Node 24.22.1，无需安装 MCP 服务依赖。登录由本人在对应上游客户端完成。凭据目录放在仓库外。

在项目目录执行以下 PowerShell 示例，把路径和课程编号换成本机实际值。若使用正在联调的服务，数据库路径须与该服务启动参数一致。

~~~powershell
$upstream = 'D:\1Codex\2026-11-03\qq-mooc-windows-aurabot-snowluma-deepseek\work'
$db = Join-Path $env:LOCALAPPDATA 'CampusTasks\tasks.sqlite'
python course_sync.py xxt --upstream "$upstream\xuexitong-cli" --credentials "D:\个人凭据\学习通" --list
python course_sync.py xxt --upstream "$upstream\xuexitong-cli" --credentials "D:\个人凭据\学习通" --classroom 班级ID --course 课程ID --db "$db"
python course_sync.py ykt --upstream "$upstream\yuketang-mcp" --credentials "$env:USERPROFILE\.yuketang-mcp" --region standard --list
python course_sync.py ykt --upstream "$upstream\yuketang-mcp" --credentials "$env:USERPROFILE\.yuketang-mcp" --region standard --classroom 班级ID --course 课程ID --db "$db"
~~~

学习通按班级和课程 ID 精确选择，签名链接只用于请求，不存入数据库。不能取得稳定作业 ID 时该课程报告读取失败。雨课堂只导入作业活动和作业类章节，保留原始平台状态；活动结束不能证明本人已交。两个来源的日期和标识独立保存。通知、自动定时刷新及真实账号对照仍待完成。

### Windows 项目环境

在项目目录运行以下命令创建和激活已验证的环境，再执行上面的同步命令。此项目用 Windows CPython 3.14 x64。

~~~powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\Activate.ps1
~~~
