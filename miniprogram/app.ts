// 接口基地址不写死在代码里：从小程序 Storage 的 butler_config 读取，
// 具体写入方法见 README「本地联调配置」。仓库内不保存任何主机地址与端口。
App({
  globalData: {
    apiBase: "",
    memberId: "33333333-3333-4333-8333-333333333333",
    sessionId: ""
  },

  readConfig() {
    try {
      const cfg = wx.getStorageSync("butler_config") || {};
      // 接口地址变了就丢掉旧会话：旧会话在另一套后端里不存在，继续用会整串 404。
      if (cfg.apiBase && cfg.apiBase !== this.globalData.apiBase) {
        this.globalData.sessionId = "";
      }
      if (cfg.apiBase) this.globalData.apiBase = cfg.apiBase;
      if (cfg.memberId) this.globalData.memberId = cfg.memberId;
    } catch (err) {
      // 读缓存失败时保持空值，页面会提示先配置接口地址。
    }
    return this.globalData;
  },

  onLaunch() {
    this.readConfig();
  }
});
