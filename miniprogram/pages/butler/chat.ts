// 管家会话页：发送问题 → 展示回答 / 出处 / 拒答 / 转人工结果。
// 页面只做展示与编排，判定逻辑在后端与 app/policy.py，两边不重复实现规则。
Page({
  data: {
    inputValue: "",
    messages: [],
    sending: false,
    sessionId: "",
    lastIntent: "",
    lastTicketId: "",
    scrollInto: "",
    scrollTop: 0
  },

  onLoad() {
    this.openSession();
  },

  openSession() {
    const app = getApp();
    const that = this;
    app.readConfig();
    if (!app.globalData.apiBase) {
      wx.showToast({ title: "请先配置接口地址", icon: "none" });
      return;
    }
    if (app.globalData.sessionId) {
      this.setData({ sessionId: app.globalData.sessionId });
      return;
    }
    wx.request({
      url: app.globalData.apiBase + "/api/v1/butler/sessions",
      method: "POST",
      header: { "content-type": "application/json" },
      data: { member_id: app.globalData.memberId, channel: "miniprogram" },
      success(res) {
        const data = res.data || {};
        if (data.session_id) {
          app.globalData.sessionId = data.session_id;
          that.setData({ sessionId: data.session_id });
        }
      },
      fail() {
        wx.showToast({ title: "会话创建失败", icon: "none" });
      }
    });
  },

  onInput(e) {
    this.setData({ inputValue: e.detail.value });
  },

  // 供自动化直接指定问题文本，走与手动输入相同的发送路径。
  onSendPreset(e) {
    const question = e.currentTarget.dataset.question;
    this.setData({ inputValue: question });
    this.send(question);
  },

  onSend() {
    const q = (this.data.inputValue || "").trim();
    if (!q) {
      wx.showToast({ title: "请输入问题", icon: "none" });
      return;
    }
    this.send(q);
  },

  send(question) {
    const app = getApp();
    const that = this;
    const sid = this.data.sessionId || app.globalData.sessionId;
    if (!sid) {
      wx.showToast({ title: "会话未就绪", icon: "none" });
      return;
    }
    if (this.data.sending) return;
    this.setData({ sending: true, inputValue: "" });
    const pending = {
      seq: this.data.messages.length + 1,
      question: question,
      answer: "",
      intent: "pending",
      citations: [],
      ticketId: ""
    };
    const next = this.data.messages.concat([pending]);
    this.setData({ messages: next });

    wx.request({
      url: app.globalData.apiBase + "/api/v1/butler/sessions/" + sid + "/messages",
      method: "POST",
      header: { "content-type": "application/json" },
      data: { question: question },
      success(res) {
        const data = res.data || {};
        const rows = that.data.messages.slice();
        const idx = rows.length - 1;
        rows[idx] = {
          seq: data.seq || pending.seq,
          question: question,
          answer: data.answer || "",
          intent: data.intent || "unknown",
          confidence: data.confidence,
          reviewStatus: data.review_status,
          citations: data.citations || [],
          ticketId: data.ticket_id || ""
        };
        that.setData({
          messages: rows,
          sending: false,
          lastIntent: data.intent || "",
          lastTicketId: data.ticket_id || "",
          // 新回答到达后滚到底部，保证长会话里最新一条始终可见。
          // 等一次渲染再滚动，否则 scroll-into-view 拿不到刚插入的节点。
          scrollInto: ""
        });
        setTimeout(function () {
          that.setData({
            scrollInto: "a-" + (rows[idx].seq || idx + 1),
            // 兜底：scroll-into-view 在某些渲染时序下不生效，同时给一个足够大的 scroll-top。
            scrollTop: 999999
          });
        }, 150);
      },
      fail() {
        that.setData({ sending: false });
        wx.showToast({ title: "网络异常", icon: "none" });
      }
    });
  },

  onOpenCitation(e) {
    const url = e.currentTarget.dataset.jump;
    if (url) {
      wx.navigateTo({ url: url });
    }
  },

  onCopyTicket() {
    if (this.data.lastTicketId) {
      wx.setClipboardData({ data: this.data.lastTicketId });
    }
  }
});
