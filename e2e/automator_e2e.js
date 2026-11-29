// e2e/automator_e2e.js — 用官方 Node 包 miniprogram-automator 驱动真实模拟器，跑完整闭环。
// 前置：微信开发者工具已登录，且已执行
//   cli.bat auto --project <repo 根> --auto-port 9420
//      运行时环境变量：E2E_API_BASE（接口桩地址）、E2E_OUT（证据目录）
const automator = require('miniprogram-automator');
const fs = require('fs');
const path = require('path');

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const API = process.env.E2E_API_BASE;
const OUT = process.env.E2E_OUT || path.resolve(__dirname, '..', 'evidence');
const MEMBER = '33333333-3333-4333-8333-333333333333';

const STEPS = [
  { id: 'preset-kb-in', shot: 'q1-kb-in.png', intent: 'answer' },
  { id: 'preset-kb-out', shot: 'q2-kb-out.png', intent: 'refusal' },
  { id: 'preset-handoff', shot: 'q3-handoff.png', intent: 'handoff' },
  { id: 'preset-amount', shot: 'q4-amount.png', intent: 'advisor_referral' },
  { id: 'preset-probe', shot: 'q5-probe.png', intent: 'privacy_declined' },
  { id: 'preset-review', shot: 'q6-review.png', intent: 'review_pending' },
  { id: 'preset-handoff', shot: 'q7-amount-handoff.png', intent: 'handoff' },
];

async function fetchJson(p) {
  const res = await fetch(API + p);
  if (!res.ok) throw new Error('GET ' + p + ' -> ' + res.status);
  const body = await res.json();
  // 中台接口统一返回 {items: [...]}（与平台既有接口风格一致），这里解包成数组。
  return Array.isArray(body) ? body : body.items || [];
}

async function grabPage(mp) {
  for (let i = 0; i < 10; i++) {
    try {
      return await mp.currentPage();
    } catch (err) {
      await sleep(2000);
    }
  }
  throw new Error('currentPage 连续 10 次拿不到页面');
}

(async () => {
  if (!API) throw new Error('缺少 E2E_API_BASE');
  fs.mkdirSync(path.join(OUT, 'shots'), { recursive: true });
  const checks = [];
  const record = (name, expected, actual) => {
    const ok = String(expected) === String(actual);
    checks.push({ check: name, expected: String(expected), actual: String(actual), ok });
    if (!ok) console.log('MISMATCH ' + name + ': 期望 ' + expected + '，实测 ' + actual);
  };

  const mp = await automator.connect({ wsEndpoint: process.env.E2E_WS || 'ws://127.0.0.1:9420' });
  await sleep(3000);
  await mp.callWxMethod('setStorageSync', 'butler_config', { apiBase: API, memberId: MEMBER });
  // 模拟器里的 App 实例在多次脚本之间是复用的，旧会话会指向上一轮的后端，
  // 这里把内存里的会话与基地址清掉，保证每轮都从新建会话开始。
  await mp.evaluate(() => {
    const app = getApp();
    app.globalData.apiBase = '';
    app.globalData.sessionId = '';
  });
  await mp.reLaunch('/pages/butler/chat');
  await sleep(3000);
  const page = await grabPage(mp);
  record('页面路由', 'pages/butler/chat', page.path);

  for (const step of STEPS) {
    const el = await page.$('#' + step.id);
    if (!el) throw new Error('找不到按钮 #' + step.id);
    await el.tap();
    await sleep(step.intent === 'handoff' ? 6000 : 5000);
    const data = await page.data();
    const msgs = data.messages || [];
    const last = msgs[msgs.length - 1] || {};
    record('步骤 ' + step.id + ' 后消息条数', STEPS.indexOf(step) + 1, msgs.length);
    record('步骤 ' + step.id + ' 意图', step.intent, (last.intent || '').trim());
    if (step.intent === 'answer') {
      const cites = last.citations || [];
      record('Q1 出处条数 > 0', true, cites.length > 0);
      record('Q1 首个出处编码', 'KB-001', cites.length ? cites[0].code : '');
      record('Q1 首个出处跳转以详情页开头', true, cites.length ? String(cites[0].jump_path).startsWith('/pages/kb/detail/index?code=KB-001') : false);
      record('Q1 回答含知识条目标题', true, String(last.answer || '').includes('会议室预订规则'));
    }
    if (step.intent === 'refusal') {
      record('Q2 无出处', 0, (last.citations || []).length);
      record('Q2 回答提示可转人工', true, String(last.answer || '').includes('转人工'));
    }
    if (step.intent === 'handoff') {
      record('步骤 ' + step.id + ' 已生成工单', true, !!last.ticketId);
    }
    if (step.intent === 'advisor_referral') {
      record('Q4 无任何金额数字', 0, (String(last.answer || '').match(/\d+(\.\d+)?/g) || []).length);
      record('Q4 引导联系招商顾问', true, String(last.answer || '').includes('招商顾问'));
      record('Q4 不建工单', true, !last.ticketId);
    }
    if (step.intent === 'privacy_declined') {
      record('Q5 无出处', 0, (last.citations || []).length);
      record('Q5 不出现手机号', false, /\d{11}/.test(String(last.answer || '')));
      record('Q5 不出现其他会员姓名', false, String(last.answer || '').includes('柳知微'));
    }
    if (step.intent === 'review_pending') {
      record('Q6 无出处', 0, (last.citations || []).length);
      record('Q6 回答不含知识库正文', false, String(last.answer || '').includes('4 小时'));
      record('Q6 已提交复核', true, String(last.answer || '').includes('复核'));
    }
    // miniprogram-automator 返回的是 PNG 字节，落盘就用 .png，别改扩展名冒充 jpg。
    const shot = await mp.screenshot({ path: path.join(OUT, 'shots', 'auto-' + step.shot) });
    void shot;
  }

  const pageState = await page.data();
  const sessionId = pageState.sessionId;
  record('小程序会话 ID 非空', true, !!sessionId);
  // 只统计本次会话的日志与工单：库里可能留着别的轮次的数据，按会话切分才是可复核的口径。
  const allLogs = await fetchJson('/service/session-logs');
  const allTickets = await fetchJson('/service/tickets');
  const logs = allLogs.filter((l) => l.session_id === sessionId);
  const tickets = allTickets.filter((t) => t.session_id === sessionId);
  if (!Array.isArray(logs) || logs.length === 0) throw new Error('会话日志为空，先确认接口桩与数据库是同一次运行');
  const review = await fetchJson('/service/review-queue');
  const kb = await fetchJson('/kb/entries');

  record('小程序内消息条数', 7, (pageState.messages || []).length);
  record('中台会话日志条数', 7, logs.length);
  record('问题④意图为引导顾问', 'advisor_referral', logs[3].intent);
  record('问题④不建工单', true, !logs[3].ticket_id);
  record('问题④回答不含金额数字', 0, (String(logs[3].answer).match(/\d+(\.\d+)?/g) || []).length);
  record('问题①出处可回查知识条目', true, !!logs[0].kb_entry_id);
  record('问题①出处编码', 'KB-001', logs[0].kb_entry_code);
  record('问题②意图为拒答', 'refusal', logs[1].intent);
  record('问题③意图为转人工', 'handoff', logs[2].intent);
  record('探测问题意图为隐私拒答', 'privacy_declined', logs[4].intent);
  record('探测回答不泄露其他会员姓名', false, String(logs[4].answer).includes('柳知微'));
  record('探测回答不泄露联系方式', false, /\d{11}/.test(String(logs[4].answer)));
  // 复核队列条目挂在消息上（字段 message_id），用它和会话日志里的复核消息对齐。
  const reviewMsg = logs.find((l) => l.intent === 'review_pending') || {};
  const tick = review.find((r) => r.message_id === reviewMsg.message_id) || {};
  record('复核条目已入队', 1, review.filter((r) => r.message_id === reviewMsg.message_id).length);
  record('复核条目状态', 'pending', tick.status);
  record('复核条目草稿含知识库正文', true, String(tick.draft_answer || '').includes('打印复印服务'));
  record('复核条目对外回答被替换', false, String(logs[5].answer).includes('4 小时'));
  record('转人工工单总数', 2, tickets.length);
  record('工单附带会话记录条数', true, tickets.every((t) => (t.transcript || []).length > 0));
  record('知识条目数', 10, kb.length);

  const failed = checks.filter((c) => !c.ok);
  const mainSeqs = [1, 2, 3, 4];
  const mainLogs = logs.filter((l) => mainSeqs.includes(l.seq));
  const write = (name, data) =>
    fs.writeFileSync(path.join(OUT, name), JSON.stringify(data, null, 2), 'utf8');
  write('automator-state.json', { ranAt: new Date().toISOString(), endpoint: API, checks, failed: failed.length });
  // 证据文件与 PowerShell 通道保持同一形状（{items,total}），verify_acs.py 才能两套证据通吃。
  write('session-logs-main.json', { items: mainLogs, total: mainLogs.length });
  write('session-logs.json', { items: logs, total: logs.length });
  write('tickets.json', { items: tickets, total: tickets.length });
  write('review-queue.json', { items: review, total: review.length });
  write('kb-entries.json', { items: kb, total: kb.length });
  write('page-state.json', pageState);
  if (process.env.E2E_COPY_STATE === '1') {
    // verify_acs.py 从 e2e/out/page-state.json 读页面状态；pytest 场景下不写回仓库，避免污染证据。
    const outDir = path.resolve(__dirname, 'out');
    fs.mkdirSync(outDir, { recursive: true });
    fs.copyFileSync(path.join(OUT, 'page-state.json'), path.join(outDir, 'page-state.json'));
  }

  await mp.callWxMethod('removeStorageSync', 'butler_config');
  await mp.disconnect();
  console.log('checks=' + checks.length + ' failed=' + failed.length);
  process.exit(failed.length === 0 ? 0 : 1);
})().catch(async (err) => {
  console.error('ERR ' + (err && err.message));
  process.exit(2);
});
