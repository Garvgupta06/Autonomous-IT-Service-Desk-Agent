import os
from fastapi import FastAPI, Header
from src.graph import graph
from pydantic import BaseModel
from fastapi import HTTPException
from src.jira.client import create_issue, JiraError
import threading

from src.auth import service as auth
from src.auth.security import read_token
from src.auth.store import find as find_user

from fastapi.middleware.cors import CORSMiddleware



app = FastAPI(title="desk-agent")

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["*"],
    allow_headers=["*"],
)


def auth_required() -> bool:
    return os.environ.get("AUTH_REQUIRED") == "1"


def current_user_id(authorization: str | None) -> str:
    """User id from 'Authorization: Bearer <token>'. 401 if missing or invalid."""
    token = (authorization or "").removeprefix("Bearer ").strip()
    uid = read_token(token) if token else None
    if not uid or not find_user(uid):
        raise HTTPException(status_code=401, detail="Please log in.")
    return uid


class ChatRequest(BaseModel):
    user_id: str = ""        # ignored when AUTH_REQUIRED=1 (the token decides)
    message: str
    thread_id:str="default"

class ChatResponse(BaseModel):
    response:str
    intent: str | None = None

@app.get("/health")
def health():
    return {"status":"ok"}

@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, authorization: str | None = Header(None)):
    user_id = current_user_id(authorization) if auth_required() else req.user_id
    if not user_id:
        raise HTTPException(status_code=400, detail="user_id is required.")
    out=graph.invoke({"user_id":user_id, "user_message":req.message}, {"configurable":{"thread_id":req.thread_id}})
    return ChatResponse(response=out["response"], intent=out.get("detected_intent"))

class Credentials(BaseModel):
    email: str
    password: str


class TeamAdd(BaseModel):
    email: str
    team: str | None = None


class RoleChange(BaseModel):
    email: str
    role: str


def _run(fn, *args):
    try:
        return fn(*args)
    except auth.Forbidden as e:
        raise HTTPException(status_code=403, detail=str(e))
    except auth.AuthError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/auth/register")
def register(c: Credentials):
    return _run(auth.register, c.email, c.password)       # always an employee


@app.post("/auth/login")
def login(c: Credentials):
    try:
        return auth.login(c.email, c.password)
    except auth.AuthError as e:
        raise HTTPException(status_code=401, detail=str(e))


@app.get("/auth/me")
def me(authorization: str | None = Header(None)):
    u = find_user(current_user_id(authorization))
    return {"id": u["id"], "role": u["role"], "team": u["team"]}


@app.post("/teams/members")
def add_team_member(t: TeamAdd, authorization: str | None = Header(None)):
    return _run(auth.add_to_team, current_user_id(authorization), t.email, t.team)


@app.post("/admin/role")
def change_role(r: RoleChange, authorization: str | None = Header(None)):
    return _run(auth.set_role, current_user_id(authorization), r.email, r.role)


class TicketRequest(BaseModel):
    title: str
    description: str
    category: str | None = None
    priority: str | None = None
    requester: str = "u1"


@app.post("/tickets")
def create_ticket(t: TicketRequest):
    labels = ["desk-agent"]
    if t.category:
        labels.append(t.category.replace(" ", "_"))     # Jira labels cannot contain spaces
    body = f"Category: {t.category}\nPriority: {t.priority}\n{t.description}"
    try:
        issue = create_issue(t.title, body, t.requester.replace(" ", "_"), labels)
    except JiraError:
        raise HTTPException(status_code=502, detail="Could not create the ticket in Jira.")
    return {"key": issue["key"]}

@app.on_event("startup")
def warm_rag():
    def _warm():
        try:
            from backend.rag.service import warm_up
            warm_up()
            print("RAG ready")
        except Exception as exc:
            print("RAG warm-up skipped:", exc)
    threading.Thread(target=_warm, daemon=True).start()