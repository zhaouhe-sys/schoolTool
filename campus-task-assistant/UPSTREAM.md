# 接口审查记录（2026-11-03）

已只读下载以下源码至工作目录，未安装或改动原机器人。

| 项目 | 审查提交 | 许可证 |
|---|---|---|
| https://github.com/aureth-labs/dsh-aurabot-qq | b3301f6b014016e141c07d266a716c0fea566aab | MIT |
| https://github.com/DanMo661/xuexitong-cli | 74b843ad4a3439a6ee5ba33f6a3288d9be6ed990 | MIT |
| https://github.com/powercess/yuketang-mcp | 1e161eb5d9fcc5d36e416fbbfa3de59418252eb8 | MIT |

上游 Aurabot package.json 为 1.1.24；本机生成的 modules/API.md 标注插件 v1.0.5、扩展接口 v1。二者不可视为同版本，安装模块前仍需运行验证。

本机扩展文档显示：onebot 事件可收到不受聊天白名单限制的原始事件；message 事件受总开关、白名单和其他处理限制。独立收集应使用 onebot 事件并另外执行选群过滤。api.ask 可调用无聊天人格的模型；api.tool 可按当前 chat 和 sessionId 挂载工具，必须限制主人私聊，并在执行时再次校验。api.sendText 支持 private:QQ号。暂无必须更换 AstrBot 的证据。

学习通 list_homework 返回人类可读文本；底层 fetch_homework、fetch_homework_detail 提供结构化数据。截止看板会过滤已完成项且有 horizon_days，因此不能把看板中缺失项认定为完成。稳定来源ID及详情字段仍需进一步核对。

雨课堂 ykt_activities 支持分页，输出 complete；活动 type=5 是试卷作业、9 公告、14 上课记录、19 章节作业。ykt_course_progress 的叶子类型包括视频、讨论、考试作业等，scoreDeadline 不能一律视为作业截止时间。上述是代码审查结果，不是账号实测。

未审查或未验证：DSH MCP 客户端、SnowLuma源码及历史接口、notice-hub、MOOC、真实登录及课程任务覆盖。不复制上述未经审查项目代码。
