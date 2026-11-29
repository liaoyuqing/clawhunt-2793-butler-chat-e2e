// 知识条目详情：回答里的「跳转」落到这里，展示标题与正文。
Page({
  data: { code: "", title: "", body: "" },
  onLoad(query) {
    const code = query && query.code ? query.code : "";
    const app = getApp();
    app.readConfig();
    const base = app.globalData.apiBase;
    this.setData({ code });
    if (!base) return;
    wx.request({
      url: base + "/kb/entries",
      method: "GET",
      success: (res) => {
        const data = res.data || {};
        const items = data.items || [];
        const hit = items.filter((it) => it.code === code)[0];
        if (hit) {
          this.setData({ title: hit.title, body: hit.jump_path });
        }
      }
    });
  }
});
