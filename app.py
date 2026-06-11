from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Float, Text
from sqlalchemy.orm import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from jose import jwt
from passlib.context import CryptContext
from jose import jwt
from fastapi import HTTPException
from fastapi import UploadFile, File, Form
from fastapi.staticfiles import StaticFiles
import os
import shutil

# =====================================================
# CONFIG
# =====================================================

SECRET_KEY = "civiceye-secret-key"
ALGORITHM = "HS256"

pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto"
)

DATABASE_URL = "sqlite:///./civiceye.db"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False}
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()

# =====================================================
# FASTAPI
# =====================================================

app = FastAPI(
    title="CivicEye AI",
    description="AI Powered Civic Issue Reporting Platform",
    version="1.0.0"
)

UPLOAD_DIR = "uploads"

os.makedirs(UPLOAD_DIR, exist_ok=True)

app.mount(
    "/uploads",
    StaticFiles(directory=UPLOAD_DIR),
    name="uploads"
)

# =====================================================
# DATABASE MODELS
# =====================================================

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    name = Column(String(100))
    email = Column(String(100), unique=True)
    password = Column(String(100))
    role = Column(String(50), default="citizen")
    points = Column(Integer, default=0)


class Issue(Base):
    __tablename__ = "issues"

    id = Column(Integer, primary_key=True)

    title = Column(String(200))
    description = Column(Text)

    category = Column(String(100))

    latitude = Column(Float)
    longitude = Column(Float)

    status = Column(String(50), default="submitted")
    priority = Column(String(50), default="medium")
    image_url = Column(String(500), nullable=True)
    


Base.metadata.create_all(bind=engine)

# =====================================================
# DB DEPENDENCY
# =====================================================

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# =====================================================
# JWT
# =====================================================

security = HTTPBearer()

def create_token(user_id):
    return jwt.encode(
        {"user_id": user_id},
        SECRET_KEY,
        algorithm="HS256"
    )

def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    try:
        payload = jwt.decode(
            credentials.credentials,
            SECRET_KEY,
            algorithms=["HS256"]
        )

        return payload["sub"]

    except Exception as e:
        print("JWT ERROR:", e)

        raise HTTPException(
            status_code=401,
            detail="Invalid Token"
        )
        
def hash_password(password: str):
    return pwd_context.hash(password)


def verify_password(
    plain_password: str,
    hashed_password: str
):
    return pwd_context.verify(
        plain_password,
        hashed_password
    )


def create_access_token(user_id: int):

    payload = {
        "sub": str(user_id)
    }

    return jwt.encode(
        payload,
        SECRET_KEY,
        algorithm=ALGORITHM
    )

# =====================================================
# PYDANTIC MODELS
# =====================================================

class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str
    role: str = "citizen"


class LoginRequest(BaseModel):
    email: str
    password: str


class IssueRequest(BaseModel):
    title: str
    description: str
    category: str
    latitude: float
    longitude: float


class StatusRequest(BaseModel):
    status: str

# =====================================================
# ROOT
# =====================================================

@app.get("/")
def home():
    return {
        "project": "CivicEye AI",
        "swagger": "/docs"
    }

# =====================================================
# AUTH
# =====================================================

@app.post(
    "/api/v1/auth/register",
    tags=["Authentication"]
)
def register(
    data: RegisterRequest,
    db: Session = Depends(get_db)
):

    existing_user = db.query(User).filter(
        User.email == data.email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=400,
            detail="Email already exists"
        )

    # Allow only known roles
    allowed_roles = [
        "citizen",
        "officer",
        "admin"
    ]

    if data.role not in allowed_roles:
        raise HTTPException(
            status_code=400,
            detail=f"Role must be one of {allowed_roles}"
        )

    user = User(
        name=data.name,
        email=data.email,
        password=hash_password(
            data.password
        ),
        role=data.role,
        points=0
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return {
        "success": True,
        "message": "User registered successfully",
        "user_id": user.id,
        "role": user.role
    }
    
@app.post("/api/v1/auth/login", tags=["Authentication"])
def login(
    data: LoginRequest,
    db: Session = Depends(get_db)
):

    user = db.query(User).filter(
        User.email == data.email
    ).first()

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    if not verify_password(
        data.password,
        user.password
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    token = create_access_token(
        user.id
    )

    return {
        "access_token": token,
        "token_type": "bearer",
        "role": user.role
    }
# =====================================================
# ISSUES
# =====================================================

@app.post("/api/v1/issues", tags=["Issues"])
async def create_issue(
    title: str = Form(...),
    description: str = Form(...),
    category: str = Form(...),
    latitude: float = Form(...),
    longitude: float = Form(...),
    image: UploadFile = File(None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user)
):

    image_url = None

    if image:

        filename = f"{image.filename}"

        filepath = os.path.join(
            UPLOAD_DIR,
            filename
        )

        with open(filepath, "wb") as buffer:
            shutil.copyfileobj(
                image.file,
                buffer
            )

        image_url = (
            f"/uploads/{filename}"
        )

    issue = Issue(
        title=title,
        description=description,
        category=category,
        latitude=latitude,
        longitude=longitude,
        image_url=image_url
    )

    db.add(issue)
    db.commit()
    db.refresh(issue)

    return {
        "issueId": issue.id,
        "status": issue.status,
        "image_url": image_url
    }
@app.get("/api/v1/issues", tags=["Issues"])
def get_issues(
    db: Session = Depends(get_db)
):
    issues = db.query(Issue).all()

    return [
        {
            "id": i.id,
            "title": i.title,
            "description": i.description,
            "category": i.category,
            "status": i.status,
            "priority": i.priority,
            "latitude": i.latitude,
            "longitude": i.longitude,
            "image_url": i.image_url
        }
        for i in issues
    ]


@app.get("/api/v1/issues/{issue_id}", tags=["Issues"])
def get_issue(
    issue_id: int,
    db: Session = Depends(get_db)
):
    issue = db.query(Issue).filter(
        Issue.id == issue_id
    ).first()

    if not issue:
        raise HTTPException(
            status_code=404,
            detail="Issue Not Found"
        )

    return {
        "id": issue.id,
        "title": issue.title,
        "description": issue.description,
        "category": issue.category,
        "status": issue.status,
        "priority": issue.priority,
        "latitude": issue.latitude,
        "longitude": issue.longitude,
        "image_url": issue.image_url
    }
# =====================================================
# AI APIs
# =====================================================

@app.post("/api/v1/ai/classify-image", tags=["AI"])
def classify_image():

    return {
        "category": "Pothole",
        "confidence": 92
    }


@app.post("/api/v1/ai/check-duplicate", tags=["AI"])
def duplicate_detection():

    return {
        "duplicateFound": False
    }


@app.post("/api/v1/ai/priority-score", tags=["AI"])
def priority_score():

    return {
        "priority": "High",
        "score": 89
    }

# =====================================================
# REWARDS
# =====================================================

@app.get("/api/v1/rewards/leaderboard", tags=["Rewards"])
def leaderboard(
    db: Session = Depends(get_db)
):

    users = db.query(User).all()

    return [
        {
            "name": u.name,
            "points": u.points
        }
        for u in users
    ]

# =====================================================
# ADMIN
# =====================================================

@app.get("/api/v1/admin/dashboard", tags=["Admin"])
def dashboard(
    db: Session = Depends(get_db)
):

    total = db.query(Issue).count()

    active = db.query(Issue).filter(
        Issue.status != "resolved"
    ).count()

    resolved = db.query(Issue).filter(
        Issue.status == "resolved"
    ).count()

    return {
        "totalIssues": total,
        "activeIssues": active,
        "resolvedIssues": resolved
    }


@app.put("/api/v1/admin/issues/{issue_id}/status",
         tags=["Admin"])
def update_status(
    issue_id: int,
    data: StatusRequest,
    db: Session = Depends(get_db)
):

    issue = db.query(Issue).filter(
        Issue.id == issue_id
    ).first()

    if not issue:
        raise HTTPException(
            status_code=404,
            detail="Issue Not Found"
        )

    issue.status = data.status

    db.commit()

    return {
        "message": "Status Updated"
    }

# =====================================================
# PUBLIC STATS
# =====================================================

@app.get("/api/v1/public/stats",
         tags=["Public"])
def public_stats(
    db: Session = Depends(get_db)
):

    total = db.query(Issue).count()

    resolved = db.query(Issue).filter(
        Issue.status == "resolved"
    ).count()

    rate = 0

    if total > 0:
        rate = round((resolved / total) * 100, 2)

    return {
        "totalReports": total,
        "resolvedReports": resolved,
        "resolutionRate": rate
    }