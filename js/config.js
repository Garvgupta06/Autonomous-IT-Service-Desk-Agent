// Central settings. Backend teammates: change these, not the UI code.
const CONFIG = {
  USE_MOCK: false,                        // true = everything fake, no backend needed. false = real login, chat and tickets.
  SHOW_SOURCES: false,                    // false = hide the "Sources:" line and [1] style citations in chat answers
  // The backend serves this page on port 8000, so it can call itself. Otherwise call the backend directly.
  API_BASE: location.port === "8000" ? "" : "http://127.0.0.1:8000",
  ENDPOINTS: {
    login: "/auth/login",
    register: "/auth/register",
    tickets: "/tickets",
    chat: "/chat"
  }
};
const delay = ms => new Promise(r => setTimeout(r, ms));