// Central settings. Backend teammates: change these, not the UI code.
const CONFIG = {
  USE_MOCK: false,                        // true = everything fake, no backend needed. false = real login, chat and ticket creation.
  TICKET_LIST_READY: false,               // false = ticket list/status use sample data until the backend has GET /tickets and PATCH status
  // The backend serves this page on port 8000, so it can call itself. Otherwise call the backend directly.
  API_BASE: location.port === "8000" ? "" : "http://127.0.0.1:8000",
  ENDPOINTS: {                            // login, chat and POST tickets exist; GET tickets and status are not built yet
    login: "/auth/login",
    register: "/auth/register",
    tickets: "/tickets",
    ticketStatus: id => `/tickets/${encodeURIComponent(id)}/status`,
    chat: "/chat"
  }
};
const delay = ms => new Promise(r => setTimeout(r, ms));
