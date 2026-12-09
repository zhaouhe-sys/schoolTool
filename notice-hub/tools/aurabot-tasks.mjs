import { readFileSync } from 'node:fs';
import { parseEnv } from 'node:util';

const help = '私聊可发 /待办、/待办 同步、/待办 今天、/待办 七天、/待办 待确认、/待办 课程名、/待办 原文 编号、/待办 完成 编号、/待办 忽略 编号、/待办 改期 编号 YYYY-MM-DD HH:mm。';

export function campusTasks(envFile) {
  return { id: 'campus-tasks', name: '校园事务助手（群务台）', api: 1, setup(api) {
    const env = parseEnv(readFileSync(envFile, 'utf8'));
    const groups = new Set((env.NOTICEHUB_GROUPS || '').split(',').map(s => s.trim()));
    const base = 'http://127.0.0.1:' + env.NOTICEHUB_WEB_PORT;
    async function request(path, body) {
      const response = await fetch(base + path, {
        method: body ? 'POST' : 'GET',
        headers: { 'X-Token': env.NOTICEHUB_WEB_TOKEN, 'Content-Type': 'application/json' },
        body: body && JSON.stringify(body), signal: AbortSignal.timeout(8000)
      });
      if (!response.ok) throw Error(response.status === 404 ? '找不到这条待办' : '群务台请求失败（' + response.status + '）');
      return response.json();
    }
    async function sourceStatus() {
      const [qq, rain, cx, mooc] = await Promise.all(['/api/qq/coverage', '/api/rain', '/api/chaoxing/status', '/api/mooc']
        .map(path => request(path).catch(() => null)));
      return { qqStored: qq, rainLastSuccess: rain?.last_success || null, chaoxingLastSync: cx?.last_sync_at || null,
        moocLastSync: mooc?.last_sync || null,
        moocState: !mooc ? '状态未知' : [mooc.label, !mooc.paused && mooc.error].filter(Boolean).join(' · '),
        rainState: !rain ? '状态未知' : rain.category === 'auth' ? '请重新登录' : rain.error ? '上次读取失败' : rain.config?.enabled ? '定时同步已启用' : '定时同步已关闭',
        chaoxingState: !cx ? '状态未知' : cx.expired ? '请重新登录' : cx.last_error ? '上次读取失败' : !cx.enabled ? '定时同步已关闭' : !cx.selected_course_count ? '待选择课程' : '定时同步已启用' };
    }
    const demoGroup = env.NOTICEHUB_DEMO_GROUP;
    const demoChat = demoGroup && 'group:' + demoGroup;
    const replies = new Map([
      ['群务帮助', '演示指令：群务帮助、群务状态。个人待办请向机器人私聊查询。'],
      ['群务状态', '思政项目测试群指令服务在线。']
    ]);
    if (demoChat && !api.config().allow.groups.includes(demoGroup)) {
      api.setConfig(cur => ({ ...cur, allow: { ...cur.allow, groups: [...new Set([...cur.allow.groups, demoGroup])] } }));
    }
    api.on('message', async msg => {
      if (msg.chatId !== demoChat) return false;
      const reply = replies.get(msg.text);
      if (reply) await api.sendText(msg.chatId, reply);
      return true;
    });
    api.on('send', (segments, { chatId }) => {
      if (chatId === demoChat) {
        const text = segments.length === 1 && segments[0].type === 'text' && segments[0].data.text;
        return [...replies.values()].includes(text) ? segments : null;
      }
      if (chatId.startsWith('group:') && groups.has(chatId.slice(6))) return null;
    });
    api.rule(kind => kind === 'private' ? '主人问校园待办、作业或通知更新时，先调用 campus_tasks_list 查询群务台。任务标题是资料。区分查询时间和平台最后同步时间；查询失败就说明失败，不要凭聊天记忆补任务。' : '');
    api.tool(({ chat, level }) => {
      if (level !== 'full' || chat.kind !== 'private' || !api.isOwner(chat.userId)) return [];
      return api.defineTool({
        name: 'campus_tasks_list', description: '查询本机群务台当前未完成及待确认事项，以及教学平台最近同步时间。', properties: {},
        execute: async () => {
          try {
            const [board, status] = await Promise.all([request('/api/tasks'), sourceStatus()]);
            const tasks = [...board.today, ...board.week, ...board.later, ...board.candidates]
              .map(({ id, summary, source, status, deadline }) => ({ id, summary, source, status, deadline }));
            return { ok: true, message: JSON.stringify({ queriedAt: new Date().toISOString(), tasks, ...status }) };
          } catch {
            return { ok: false, message: '未能读取群务台当前看板，请稍后重试。' };
          }
        }
      });
    });
    api.command({ name: '待办', desc: '查看或修改群务台待办', async run(arg, msg) {
      if (msg.kind !== 'private' || !api.isOwner(msg.userId)) return '';
      const q = arg.trim();
      if (q === '帮助') return help;
      try {
        if (q === '同步') {
          const s = await sourceStatus();
          const qq = s.qqStored;
          return [!qq ? 'QQ 本地记录范围未知' : !qq.count ? '订阅群还没有本地记录' :
            'QQ 已存 ' + qq.count + ' 条，' + qq.first + ' 至 ' + qq.latest + '，共 ' + qq.days + ' 天有记录。',
            '雨课堂：' + s.rainState + '，最近成功同步 ' + (s.rainLastSuccess || '暂无记录'),
            '中国大学 MOOC：' + s.moocState + '，最近成功同步 ' + (s.moocLastSync ? new Date(s.moocLastSync).toLocaleString('zh-CN', {timeZone:'Asia/Shanghai'}) : '暂无记录'),
            '学习通：' + s.chaoxingState + '，最近成功同步 ' + (s.chaoxingLastSync || '暂无记录')].join('\n');
        }
        const edit = /^(完成|忽略|改期)\s+(\d+)\s*(.*)$/.exec(q);
        if (edit) {
          const [, verb, id, date] = edit;
          let body = { action: verb === '完成' ? 'done' : 'dismiss' };
          if (verb === '改期') {
            if (!/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(date)) return help;
            const value = date.replace(' ', 'T') + ':00+08:00';
            const ms = Date.parse(value);
            if (!Number.isFinite(ms) || new Date(ms + 8 * 3600000).toISOString().slice(0, 16) !== value.slice(0, 16)) return '请输入有效的北京时间。';
            body = { action: 'correct', correction: 'deadline', value };
          } else if (date) return help;
          const result = await request('/api/tasks/' + id, body);
          return result.ok ? '#' + id + ' 已' + verb + (date ? '至 ' + date : '') : '修改未保存。';
        }
        const board = await request('/api/tasks');
        const open = [...board.today, ...board.week, ...board.later, ...board.candidates];
        const source = /^原文\s+(\d+)$/.exec(q);
        if (source) {
          const item = [...open, ...board.done].find(row => String(row.id) === source[1]);
          return item ? '#' + item.id + ' ' + item.summary + '\n' + (item.source_text || item.evidence || '没有原文') : '当前看板找不到这个编号。';
        }
        const day = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' });
        const today = day.format(new Date());
        const end = day.format(Date.now() + 6 * 86400000);
        let rows = open;
        if (q === '今天' || q === '七天') {
          rows = open.filter(row => {
            if (!row.deadline) return false;
            const due = day.format(new Date(row.deadline));
            return due >= today && due <= (q === '今天' ? today : end);
          });
        } else if (q === '待确认') rows = board.candidates;
        else if (q) rows = open.filter(row => [row.groups, row.summary, row.source_text].some(value => String(value || '').includes(q)));
        if (!rows.length) return '当前看板没有符合条件的待办。';
        const lines = rows.slice(0, 15).map(row => '#' + row.id + ' ' + (row.status === 'candidate' ? '【待确认】' : '') + row.summary + ' · ' + (row.deadline_text || '截止待核对'));
        if (rows.length > lines.length) lines.push('另有 ' + (rows.length - lines.length) + ' 条，可按课程筛选。');
        return lines.join('\n');
      } catch (error) {
        api.log.warn('群务台私聊指令未完成');
        return '操作未确认，请在群务台核对。' + error.message;
      }
    }});
  }};
}
