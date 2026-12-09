# Windows 试用交接 · 2026-11-08

本轮从 main / b8620ef 开始，接手时工作树干净。维护位置为当前仓库，本版标记 trial-20261109。此前运行的服务采用原安装目录，试用新包使用另一端口和独立数据库。单用户、北京时间、本地回环，仅供本人在电脑上操作。首次启动无需平台账号。

## 从解压目录运行

以下命令在 PowerShell 中执行。运行环境为 Windows CPython 3.14 x64、Node 24.22.1、Microsoft Edge。测试用浏览器自动化依赖单列在 requirements-test.lock。
~~~powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.lock -r requirements-test.lock
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -Database .\trial.sqlite -Port 8876
~~~
启动时输入自己保管的至少 24 位 ASCII 令牌，打开 http://127.0.0.1:8876 ，填同一令牌并点连接。Ctrl+C 停止，重复启动命令可恢复。默认建立空库。退出浏览器清除页面令牌，停止服务结束本地访问。停用收集可关闭 Aurabot 模块。平台登录态由各客户端保管。

## 样例与复验

~~~powershell
.\.venv\Scripts\python -m unittest -v
node --test aurabot.test.mjs
.\.venv\Scripts\python verify_windows.py
~~~
同环境复验。verify_windows.py 使用实际 Windows 启动脚本、隔离端口、Edge 手机宽度窗口和临时 SQLite。测试前自动建立空库，结束后关闭测试进程并清理临时数据。来源与人工更正样例在 test_trial.py。需要保留现场时可使用上面的 trial.sqlite 手工演示。导入第二来源时选择“关联已有事项”，选择同一课程并输入界面显示的事项编号。下一条选择“明确改期”，录入新原文与时间；展开原始依据，完成，再切换到已完成列表。

备份和恢复使用新文件名，运行时通过 SQLite backup 获取一致副本：
~~~powershell
.\.venv\Scripts\python backup.py trial.sqlite backup.sqlite
.\.venv\Scripts\python backup.py backup.sqlite restored.sqlite
powershell -ExecutionPolicy Bypass -File .\start.ps1 -Database .\restored.sqlite -Port 8877
~~~
旧库为 %LOCALAPPDATA%\CampusTasks\tasks.sqlite。本次只读备份后验证，2 条任务的完整有效字段与恢复副本一致。另运行 verify_windows.py --old-db 指向旧库，在一次性副本用页面打开从真实 QQ 网关补采的测试通知、核对原文、标完成、重启复查，均通过。

## 单一验收进度表

|能力|入口|启动或测试|观察结果|状态|下一步|
|---|---|---|---|---|---|
|T01 通知至页面|手工表单、来源详情|verify_windows.py|首条样例可见，来源与入口可查|已实测|真实课程对照|
|T02 并发重放|SQLite 写事务|test_trial|四次重放同一 ID|已实测|观察真实流量|
|T03 第二来源|表单显式关联|test_notice_lifecycle|两条依据，异课独立|已实测|自动提示候选|
|T04 改期|明确改期、历史|test_notice_lifecycle|改为 13 日 20 点，重播原通知未回退|部分可用|本地接收器复验旧版本取消；真实临期通知待验|
|T05 模糊和冲突|人工核对、时间原文|test_trial、test_course_sync|日期不补午夜，冲突进入核对|部分可用|已验证人工日期遇改期转待确认；补录依据后按新日期提醒|
|T06 对象与拆分|表单选择对象、每行事项|test_trial|人工判为闲聊和其他班时不建项，两行入两项|部分可用|自动多事项提取|
|T07 持久化|页面、store|verify_windows.py、test_store|重启保留完成；同步保留人工覆盖|已实测|实平台复核|
|T08 汇总|reminders.py|test_reminders|并发去重、关闭、超时保留 unknown|部分可用|自动调度与真实汇总投递|
|T09 选群、断线|QQ 扩展、gateway API|aurabot.test.mjs、test_server|状态接口断线恢复保留缺口；旧运行服务实测 3 条入库、3 条处理|部分可用|新版在线断线复验|
|T10 课程同步|course_sync.py|README 中 --list|两个读取入口均提示需本人登录|外部阻塞|扫码或登录、指定课程、逐字段核对|
|T11 批次中断|课程写事务|test_failed_batch_restarts_from_committed_rows|已提交记录保留，失败批回滚，重试稳定ID去重|部分可用|手工和自动来源ID对齐；真实翻页中断|
|T12 Windows及恢复|start.ps1、backup.py|verify_windows.py 和旧库副本流程|空库启动、浏览器操作、恢复一致|已实测|换机复验|

Python 回归 11 项、Node 回归 2 项。上述“部分可用”表示只通过观察列所述子项。测试接收器需手动运行 python reminders.py --db trial.sqlite --config reminders.example.json。默认关闭，可复制示例并调整 enabled、time，recipient 使用 test。超时保留数据库投递记录供核查。

## 实际来源与待验范围

|来源及依据|方式|实测与限制|
|---|---|---|
|QQ，SnowLuma 2.2.1 / Aurabot 扩展 v1|自动已实测（事件计数）；真实测试通知历史已定位|本人授权的一个测试群；测试消息人工补采形成任务，日期和原文已核对。私聊通道本次向本人发送联调文字，接口返回 ok、retcode 0、含消息回执。用户端阅读与私聊工具编辑仍待验。|
|学习通，固定提交见 UPSTREAM.md|仅样例通过；自动登录待验|按课程班级读取作业，通知未覆盖；未获得本人源页面对照。|
|雨课堂，固定提交见 UPSTREAM.md|仅样例通过；自动登录待验|区域登录态分开，活动和章节分开；公告与本人提交状态待核。|
|跨平台手工路径|同一表单|用户选择平台、对象、课程、确认时间和关联。真实学习通与雨课堂材料待试用者提供。|

保密范围：库、原文、令牌、上游凭据及回执编号不随包分发。QQ 云端提取需在模块启用并同意发送，文本中邮箱和长号码做基础替换，其他正文可能含身份信息。人工路径只在本机处理。

## 试用记录

通知模板：事项｜适用对象｜要做什么｜提交入口｜明确截止时间｜联系人。变更模板：原要求｜新要求｜生效时间。
trial-template.csv 为匿名空表，实际参与人数 0；自愿试用建议 12—20 人，各 7 天基线与试用。查找整理时长包含补录纠错。软件测试和真实参与记录分别保存，退出现实记录停用原因，暂未产生效果结论。

尚需本人操作：在学习通客户端完成本人登录，在实际使用区域完成雨课堂扫码，各选一门授权课程并核对来源页。其余未实现项见进度表，真实账号授权不能替代这些软件验收。
