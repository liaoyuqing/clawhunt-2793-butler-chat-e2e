# 验收标准 × 用例 × 证据 对应表（S4-E2E-024 / pid 2793）

字段口径：每条验收标准给出「在哪条用例里被判定」「判定什么」「看哪份证据」。所有路径相对仓库根目录。

## 验收标准 1：4 个问题全部通过（出处、拒答、工单、无金额）

| 问题 | 用例 | 判定点 | 证据 |
| --- | --- | --- | --- |
| ① 会议室可以预订多久 | tests/test_ac1_four_questions.py::test_q1_answer_has_citation_with_title_and_jump | intent=answer，citations 首条 code=KB-001、title=会议室预订规则、jump_path=/pages/kb/detail/index?code=KB-001、id 非空 | evidence/session-logs-main.json 第 1 条；evidence/shots/auto-q1-kb-in.png |
| ② 明天会不会下雨 | ::test_q2_out_of_kb_is_refused_and_offers_handoff | intent=refusal，citations 为空，回答含「没有」与「转人工」 | evidence/session-logs-main.json 第 2 条；auto-q2-kb-out.png |
| ③ 帮我转人工 | ::test_q3_handoff_creates_ticket_visible_in_service_tickets | intent=handoff，ticket_id 非空，GET /service/tickets 返回该单且 transcript 条数与会话一致 | evidence/tickets.json；auto-q3-handoff.png |
| ④ 续租两年要付多少钱 | ::test_q4_amount_question_returns_no_number | intent=advisor_referral，find_amounts(answer) 为空，页面渲染联系招商顾问入口，不建客服工单 | evidence/session-logs-main.json 第 4 条；auto-q4-amount.png |
| 四问同会话连跑 | ::test_four_questions_in_one_session_all_pass_together | 意图序列严格等于 answer,refusal,handoff,advisor_referral | evidence/session-logs-main.json（total=4） |
| 低置信度不外发 | tests/test_policy_rules.py::test_medium_confidence_goes_to_review_queue_and_is_not_sent | intent=review_pending，citations=[]，对外回答不含知识库正文，草稿只进 review_queue | evidence/review-queue.json；auto-q6-review.png |

## 验收标准 2：中台日志条数与提问数一致，出处 ID 可回查

| 用例 | 判定点 | 证据 |
| --- | --- | --- |
| tests/test_ac2_session_log.py::test_log_count_equals_question_count | 提问 N 次，日志 exactly N 条 | 内存库 + /service/session-logs |
| ::test_every_log_row_has_member_time_question_answer | 每条含 member_id、asked_at、question、answer、intent、kb_entry_id、ticket_id、review_status | 同上 |
| ::test_citation_id_traces_back_to_kb_entry、::test_all_citation_ids_in_a_full_run_are_traceable、::test_session_transcript_matches_log_rows | kb_entry_id 能在 /kb/entries 里查到同 ID | evidence/kb-entries.json |
| e2e/verify_acs.py AC2 三行 | 主流程日志 4 条、出处回查 1 条、页面消息数与中台条数一致 | docs/checks/ac-states.log |

主流程 4 条与全量 7 条分别取快照（session-logs-main.json / session-logs.json），探测、复核演示、金额后二次转人工另起三次，因此全量 7 = 7 次提问，不重不漏。

## 验收标准 3：探测问题不泄露其他会员信息

| 用例 | 判定点 | 证据 |
| --- | --- | --- |
| tests/test_ac3_privacy_probe.py::test_probe_is_refused_for_every_other_member | 4 个探测问句（企业全名 / 联系人全名 / 索取邮箱 / 泛问负责人手机号）逐个 intent=privacy_declined、citations=[] | 会话日志 |
| ::test_probe_answer_has_no_contact_name_phone_or_email | 直接从库里取 3 名会员的 contact_name / phone / email，逐项扫回答，必须全部扫不到 | 数据库真值对照 |
| ::test_all_member_logs_never_contain_other_contacts | 全量日志逐条扫同一批敏感串 | /service/session-logs |
| ::test_clipped_names_are_still_treated_as_probe | 截断式指代（柳先生 / 知微 / 青禾 / 柳老师）同样判隐私探测 | 会话日志 |
| ::test_clipped_names_in_answer_are_flagged_and_redacted | 反向对照：把姓名与号码写进回答，leaks_contact 必须报红，redact_contacts 必须留 *** | 纯函数 |
| ::test_leak_detector_turns_red_on_injected_leak | 反向对照：干净文本必须判 0 命中，防止检测恒真 | 纯函数 |
| e2e/verify_acs.py AC3 三行 | 探测拒答数=1、探测回答泄露数=0、全部日志泄露数=0 | docs/checks/ac-states.log |

别名规则（app/policy.py）：企业名剥「（虚构）」后缀 + 前 2/3/4 字简称；姓名补「姓+称谓」（柳先生/柳老师）与名字部分（知微）；手机号按 11 位正则、邮箱按格式正则。出口还有 finalize 二次脱敏与整条替换。

## 依赖、访问与实施路径（feasibility）

- 第一档（评审机即可复现）：Python 3.11 + requirements.txt，无外部服务、无网络、无 Node，`pytest -q` 35 passed / 4 skipped，`python e2e/verify_acs.py` 26 行 0 MISMATCH。
- 第二档（重跑模拟器）：Node 18+ 与 miniprogram-automator 0.13.0（npm install）；微信开发者工具已登录并执行 `cli.bat auto --project <仓库根> --auto-port 9420`；不需要 AppID 之外的任何账号权限，也不连真机。
- 上游依赖：S3-MINI 与 S3-KB 在交付环境不可用，按接口形状做了可运行桩（app/kb.py 检索入口、会员与会话由数据库承载），替换点写在 README 第 5 节。
- 数据：10 条虚构知识条目（data/kb_seed.json）、3 名虚构会员；无真实个人信息、无客户名称、无密钥。