// 只保留本用例用到的 wx 类型，避免引入会联网下载的第三方类型包。
declare namespace WechatMiniprogram {
  interface UserInfo {}
}

declare const wx: {
  request(options: {
    url: string;
    method?: string;
    data?: Record<string, unknown>;
    header?: Record<string, string>;
    success?: (res: { statusCode: number; data: unknown }) => void;
    fail?: (err: { errMsg: string }) => void;
  }): void;
  navigateTo(options: { url: string }): void;
  showToast(options: { title: string; icon?: string; duration?: number }): void;
  setClipboardData(options: { data: string }): void;
  getStorageSync(key: string): unknown;
  setStorageSync(key: string, value: unknown): void;
  Page(options: Record<string, unknown>): void;
  App(options: Record<string, unknown>): void;
};
