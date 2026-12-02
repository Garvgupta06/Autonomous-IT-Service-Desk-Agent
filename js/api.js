// API service layer. The UI calls only Api.*; switching mock/real is CONFIG.USE_MOCK.
const Session = {   // real mode: store the token the backend returns
  get() { try { return JSON.parse(localStorage.getItem("sd_session")); } catch { return null; } },
  set(s) { localStorage.setItem("sd_session", JSON.stringify(s)); },
  clear() { localStorage.removeItem("sd_session"); }
};

async function http(path, method = "GET", body) {
  const s = Session.get(), headers = { "Content-Type": "application/json" };
  if (s && s.token) headers.Authorization = "Bearer " + s.token;   // backend reads the user from this token
  let res;
  try { res = await fetch(CONFIG.API_BASE + path, { method, headers, body: body && JSON.stringify(body) }); }
  catch { throw new Error("Cannot reach the server."); }
  if (res.status === 401 && s && path !== E.login) { Session.clear(); location.reload(); }   // expired or invalid session -> back to login
  if (!res.ok) {
    let msg = "Request failed (" + res.status + ")";
    try { const j = await res.json(); msg = j.detail || j.message || msg; } catch {}   // TODO: confirm error format
    throw new Error(msg);
  }
  return res.json();
}
let CHAT_THREAD = "t" + Date.now();      // new thread per conversation
document.getElementById("clearChat")?.addEventListener("click", () => { CHAT_THREAD = "t" + Date.now(); });
const E = CONFIG.ENDPOINTS;
// Expected shapes (to agree with backend):
//  login        -> backend returns { token, user: {id, role, team} }; toUiUser() turns it into { name, email, role: "user"|"admin" }
//  getTickets   -> [{ id, title, category, priority, status, created, description }]
//  askAI        -> { answer: string, sources: string[] }
const nameFromEmail = e => e.split("@")[0].replace(/[._-]+/g, " ").replace(/\b\w/g, c => c.toUpperCase());
// Backend roles: employee, manager, boss, it_admin, ... The UI only has two views: IT admin, or normal user.
function toUiUser(u, name) {
  return { id: u.id, name: name || nameFromEmail(u.id), email: u.id, role: u.role === "it_admin" ? "admin" : "user", team: u.team || null };
}
const RealApi = {
  login: async ({ email, password }) => {
    const r = await http(E.login, "POST", { email, password });
    return { token: r.token, user: toUiUser(r.user) };   // the backend stores no names, so the name comes from the email
  },
  signup: async ({ name, email, password }) => {
    await http(E.register, "POST", { email, password });          // always creates an employee
    const r = await RealApi.login({ email, password });
    r.user.name = name.trim() || r.user.name;   // shown until the next login
    return r;
  },
  getTickets: () => http(E.tickets),
  updateTicketStatus: (id, status) => http(E.ticketStatus(id), "PATCH", { status }),
  askAI: async question => {
    const s = Session.get(), uid = s && s.user ? s.user.id : "";
    // With AUTH_REQUIRED=1 the backend uses the token and ignores user_id; with 0 it trusts user_id.
    const r = await http(E.chat, "POST", { user_id: uid, message: question, thread_id: CHAT_THREAD });
    return { answer: r.response, sources: [] };
  },
  createTicket: t => {
    const s = Session.get();
    return http(E.tickets, "POST", { ...t, requester: s && s.user ? s.user.id : "u1" });
  }
};
// Full mock: no backend at all. Real: login, chat and ticket creation hit the backend;
// the ticket list stays on sample data until TICKET_LIST_READY is true.
const Api = CONFIG.USE_MOCK ? MockApi
  : CONFIG.TICKET_LIST_READY ? RealApi
  : { ...RealApi, getTickets: MockApi.getTickets, updateTicketStatus: MockApi.updateTicketStatus };
