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
    try { const j = await res.json(); msg = j.detail || j.message || msg; } catch {}
    throw new Error(msg);
  }
  return res.json();
}
let CHAT_THREAD = "t" + Date.now();      // new thread per conversation
document.getElementById("clearChat")?.addEventListener("click", () => { CHAT_THREAD = "t" + Date.now(); });
const E = CONFIG.ENDPOINTS;

const nameFromEmail = e => e.split("@")[0].replace(/[._-]+/g, " ").replace(/\b\w/g, c => c.toUpperCase());
// Backend roles: employee, manager, boss, it_admin, ... The UI only has two views: IT admin, or normal user.
function toUiUser(u, name) {
  return { id: u.id, name: name || nameFromEmail(u.id), email: u.id, role: u.role === "it_admin" ? "admin" : "user", team: u.team || null };
}

// ---- Chat text cleanup: no markdown symbols, and (unless CONFIG.SHOW_SOURCES) no "Sources:" line ----
function cleanAnswer(text) {
  let t = String(text || "");
  if (!CONFIG.SHOW_SOURCES) {
    t = t.replace(/^[ \t]*(\*\*|__)?sources?(\*\*|__)?[ \t]*:.*$/gim, "");   // only that one line; the fixes below it stay
    t = t.replace(/[ \t]*[\[(][ \t]*(source|sources|ref)[^\])]*[\])]/gi, "");  // (Source: x) or [Source: x]
    t = t.replace(/[ \t]*\[\d+\]/g, "");                                     // [1]
  }
  t = t.replace(/\*\*|__|`/g, "").replace(/^[ \t]{0,3}#{1,6}[ \t]+/gm, "").replace(/^([ \t]*)[*\u2022][ \t]+/gm, "$1- ");
  t = t.replace(/(^|[^*\w])\*(?!\s)([^*\n]+?)\*(?=[^*\w]|$)/gm, "$1$2");   // single-star emphasis
  return t.replace(/\n{3,}/g, "\n\n").trim();
}

// ---- Ticket history: kept in this browser per user; the status of each ticket is read from Jira ----
const ticketKey = () => { const s = Session.get(); return "sd_tickets_" + (s && s.user ? s.user.id : "anon"); };
function loadTickets() { try { return JSON.parse(localStorage.getItem(ticketKey())) || []; } catch { return []; } }
function saveTickets(list) { try { localStorage.setItem(ticketKey(), JSON.stringify(list)); } catch {} }
function uiStatus(jira) {   // Jira status name -> the three statuses the UI knows
  const s = String(jira || "").toLowerCase();
  if (/done|resolved|closed|complete/.test(s)) return "Resolved";
  if (/progress|review/.test(s)) return "In Progress";
  return "Open";
}

let ticketsAt = 0, ticketsFor = "", ticketsPending = null;
async function fetchTickets(uid) {
  const cached = loadTickets();
  try {
    const slow = new Promise((_, no) => setTimeout(() => no(new Error("Jira is slow")), 8000));   // never wait longer than 8 s
    const jira = (await Promise.race([http(E.tickets), slow])).map(t => ({ ...t, status: uiStatus(t.status) }));
    const known = new Set(jira.map(t => t.id));
    const fresh = cached.filter(t => !known.has(t.id) && Date.now() - (t.ts || 0) < 600000);   // just created: Jira search can lag
    const all = [...fresh, ...jira];
    saveTickets(all); ticketsAt = Date.now(); ticketsFor = uid;
    return all;
  } catch { return cached; }   // Jira or the backend is down or slow: show what we saw last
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
    getTickets: async () => {
    const uid = (Session.get() || {}).user ? Session.get().user.id : "";
    if (ticketsFor === uid && Date.now() - ticketsAt < 20000) return loadTickets();   // seen a moment ago: open instantly
    if (!ticketsPending) ticketsPending = fetchTickets(uid).finally(() => { ticketsPending = null; });   // one Jira call at a time
    return ticketsPending;
  },
  updateTicketStatus: async () => { throw new Error("The status comes from Jira. Change it there."); },
  askAI: async question => {
    const s = Session.get(), uid = s && s.user ? s.user.id : "";
    // With AUTH_REQUIRED=1 the backend uses the token and ignores user_id; with 0 it trusts user_id.
    const r = await http(E.chat, "POST", { user_id: uid, message: question, thread_id: CHAT_THREAD });
    return { answer: cleanAnswer(r.response), sources: [] };
  },
      createTicket: async t => {
    const s = Session.get();
    const made = await http(E.tickets, "POST", { ...t, requester: s && s.user ? s.user.id : "u1" });
    saveTickets([{ id: made.key, title: t.title, category: t.category, priority: t.priority, status: "Open",
                   created: new Date().toISOString().slice(0, 10), description: t.description, ts: Date.now() }, ...loadTickets()]);
    ticketsAt = 0;   // look at Jira again next time
    return made;
  }
};
// Full mock: no backend at all. Real: login, chat, ticket creation and ticket status all use the backend.
const Api = CONFIG.USE_MOCK ? MockApi : RealApi;