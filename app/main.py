from pathlib import Path
from uuid import uuid4
from fastapi import FastAPI, Depends, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import func
from .config import settings
from .database import Base, engine, get_db, SessionLocal
from .models import User, Document
from .schemas import LoginRequest, UserOut, SearchRequest, ChatRequest
from .security import hash_password, verify_password, create_access_token, get_current_user, require_admin
from .documents import extract_chunks
from .rag import add_chunks, remove_document, retrieve, answer_question

app = FastAPI(title="WorkAssign AI API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin, "http://localhost:5173"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

@app.on_event("startup")
def startup():
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    Path(settings.chroma_dir).mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        email = settings.admin_email.lower()
        admin = db.query(User).filter(User.email == email).first()
        if not admin:
            db.add(User(email=email, password_hash=hash_password(settings.admin_password), role="admin"))
            db.commit()
    finally:
        db.close()

@app.get("/health")
def health():
    return {"status": "ok", "service": "workassign-ai"}

@app.post("/api/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {"access_token": create_access_token(user), "token_type": "bearer", "user": UserOut.model_validate(user)}

@app.post("/api/auth/register")
def register(payload: LoginRequest, db: Session = Depends(get_db)):
    # Public self-registration always creates a normal user; clients cannot choose a role.
    email = payload.email.lower()
    if len(payload.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(email=email, password_hash=hash_password(payload.password), role="user")
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"access_token": create_access_token(user), "token_type": "bearer", "user": UserOut.model_validate(user)}

@app.get("/api/auth/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user

@app.get("/api/documents")
def list_documents(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    docs = db.query(Document).order_by(Document.created_at.desc()).all()
    return [{"id": d.id, "filename": d.filename, "content_type": d.content_type, "file_size": d.file_size, "status": d.status, "error_message": d.error_message, "created_at": d.created_at, "uploaded_by": d.uploader.email if d.uploader else None} for d in docs]

@app.post("/api/documents")
async def upload_document(file: UploadFile = File(...), db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in [".pdf", ".docx", ".doc"]:
        raise HTTPException(status_code=400, detail="Only PDF and DOCX are supported. Legacy DOC is not supported.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds {settings.max_upload_mb} MB limit.")
    stored_name = f"{uuid4().hex}{ext}"
    path = Path(settings.upload_dir) / stored_name
    path.write_bytes(data)
    doc = Document(filename=Path(file.filename).name[:255], stored_name=stored_name, content_type=file.content_type or "application/octet-stream", file_size=len(data), status="processing", uploaded_by=admin.id)
    db.add(doc)
    db.commit()
    db.refresh(doc)
    try:
        chunks = extract_chunks(path, ext)
        add_chunks(doc.id, doc.filename, chunks)
        doc.status = "completed"
        doc.error_message = None
        db.commit()
    except Exception as exc:
        doc.status = "failed"
        doc.error_message = str(exc)[:500]
        db.commit()
        raise HTTPException(status_code=422, detail=f"Document processing failed: {exc}")
    return {"id": doc.id, "filename": doc.filename, "status": doc.status, "chunks": len(chunks)}

@app.delete("/api/documents/{document_id}")
def delete_document(document_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    try:
        remove_document(doc.id)
    except Exception:
        pass
    path = Path(settings.upload_dir) / doc.stored_name
    if path.exists():
        path.unlink()
    db.delete(doc)
    db.commit()
    return {"message": "Document deleted"}

@app.post("/api/search")
def search(payload: SearchRequest, user: User = Depends(get_current_user)):
    if not payload.query.strip():
        raise HTTPException(status_code=400, detail="Search query is required")
    return {"results": retrieve(payload.query.strip(), payload.limit)}

@app.post("/api/chat")
def chat(payload: ChatRequest, user: User = Depends(get_current_user)):
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question is required")
    hits = retrieve(question, 5)
    answer, sources = answer_question(question, hits)
    return {"answer": answer, "sources": sources}

@app.get("/api/reports/summary")
def report_summary(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    total = db.query(func.count(Document.id)).scalar() or 0
    completed = db.query(func.count(Document.id)).filter(Document.status == "completed").scalar() or 0
    failed = db.query(func.count(Document.id)).filter(Document.status == "failed").scalar() or 0
    processing = db.query(func.count(Document.id)).filter(Document.status == "processing").scalar() or 0
    users = db.query(func.count(User.id)).scalar() or 0
    return {"total_documents": total, "completed": completed, "failed": failed, "processing": processing, "users": users}
