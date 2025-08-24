from fastapi import FastAPI, APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional
import uuid
from datetime import datetime, timedelta, timezone
import jwt
from passlib.context import CryptContext
import re

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Create the main app without a prefix
app = FastAPI(title="PeerWise API")

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# Security
security = HTTPBearer()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
SECRET_KEY = os.environ.get("JWT_SECRET", "your-secret-key-change-in-production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

# Helper functions
def prepare_for_mongo(data):
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, datetime):
                data[key] = value.isoformat()
    return data

def parse_from_mongo(item):
    if isinstance(item, dict):
        for key, value in item.items():
            if isinstance(value, str) and key.endswith('_at'):
                try:
                    item[key] = datetime.fromisoformat(value)
                except:
                    pass
    return item

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise credentials_exception
    except jwt.PyJWTError:
        raise credentials_exception
    
    user = await db.users.find_one({"id": user_id})
    if user is None:
        raise credentials_exception
    return User(**user)

# Models
class User(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    username: str
    email: EmailStr
    credits: int = Field(default=0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class UserCreate(BaseModel):
    username: str
    email: EmailStr
    password: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str
    user: User

class Thread(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    title: str
    description: str
    author_id: str
    author_username: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    response_count: int = Field(default=0)

class ThreadCreate(BaseModel):
    title: str
    description: str

class Response(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    thread_id: str
    author_id: str
    author_username: str
    content: str
    is_youtube_link: bool = Field(default=False)
    youtube_url: Optional[str] = None
    thumbs_up: int = Field(default=0)
    thumbs_down: int = Field(default=0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class ResponseCreate(BaseModel):
    content: str

class Vote(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    response_id: str
    user_id: str
    vote_type: str  # "up" or "down"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class VoteCreate(BaseModel):
    vote_type: str

class Reward(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    description: str
    cost: int
    category: str

# Helper function to detect YouTube URLs
def is_youtube_url(url: str) -> bool:
    youtube_regex = re.compile(
        r'(https?://)?(www\.)?(youtube|youtu|youtube-nocookie)\.(com|be)/'
        r'(watch\?v=|embed/|v/|.+\?v=)?([^&=%\?]{11})'
    )
    return bool(youtube_regex.match(url))

def extract_youtube_url(content: str) -> Optional[str]:
    youtube_regex = re.compile(
        r'(https?://)?(www\.)?(youtube|youtu|youtube-nocookie)\.(com|be)/'
        r'(watch\?v=|embed/|v/|.+\?v=)?([^&=%\?]{11})'
    )
    match = youtube_regex.search(content)
    return match.group(0) if match else None

# Auth endpoints
@api_router.post("/auth/register", response_model=Token, status_code=status.HTTP_201_CREATED)
async def register(user_create: UserCreate):
    # Check if user already exists
    existing_user = await db.users.find_one({"email": user_create.email})
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    
    existing_username = await db.users.find_one({"username": user_create.username})
    if existing_username:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already taken"
        )
    
    # Create user
    user = User(
        username=user_create.username,
        email=user_create.email
    )
    
    # Store user with hashed password
    user_dict = prepare_for_mongo(user.dict())
    user_dict["password"] = hash_password(user_create.password)
    
    await db.users.insert_one(user_dict)
    
    # Create access token
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.id}, expires_delta=access_token_expires
    )
    
    return Token(access_token=access_token, token_type="Bearer", user=user)

@api_router.post("/auth/login", response_model=Token)
async def login(user_login: UserLogin):
    user_data = await db.users.find_one({"email": user_login.email})
    if not user_data or not verify_password(user_login.password, user_data["password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    user = User(**user_data)
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.id}, expires_delta=access_token_expires
    )
    
    return Token(access_token=access_token, token_type="Bearer", user=user)

# Thread endpoints
@api_router.get("/threads", response_model=List[Thread])
async def get_threads():
    threads = await db.threads.find().sort("created_at", -1).to_list(100)
    return [Thread(**parse_from_mongo(thread)) for thread in threads]

@api_router.post("/threads", response_model=Thread, status_code=status.HTTP_201_CREATED)
async def create_thread(thread_create: ThreadCreate, current_user: User = Depends(get_current_user)):
    thread = Thread(
        title=thread_create.title,
        description=thread_create.description,
        author_id=current_user.id,
        author_username=current_user.username
    )
    
    thread_dict = prepare_for_mongo(thread.dict())
    await db.threads.insert_one(thread_dict)
    
    return thread

@api_router.get("/threads/{thread_id}", response_model=Thread)
async def get_thread(thread_id: str):
    thread = await db.threads.find_one({"id": thread_id})
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    return Thread(**parse_from_mongo(thread))

# Response endpoints
@api_router.get("/threads/{thread_id}/responses", response_model=List[Response])
async def get_responses(thread_id: str):
    responses = await db.responses.find({"thread_id": thread_id}).sort("thumbs_up", -1).to_list(100)
    return [Response(**parse_from_mongo(response)) for response in responses]

@api_router.post("/threads/{thread_id}/responses", response_model=Response, status_code=status.HTTP_201_CREATED)
async def create_response(thread_id: str, response_create: ResponseCreate, current_user: User = Depends(get_current_user)):
    # Check if thread exists
    thread = await db.threads.find_one({"id": thread_id})
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    
    # Check if content contains YouTube URL
    youtube_url = extract_youtube_url(response_create.content)
    is_youtube = youtube_url is not None
    
    response = Response(
        thread_id=thread_id,
        author_id=current_user.id,
        author_username=current_user.username,
        content=response_create.content,
        is_youtube_link=is_youtube,
        youtube_url=youtube_url
    )
    
    response_dict = prepare_for_mongo(response.dict())
    await db.responses.insert_one(response_dict)
    
    # Update thread response count
    await db.threads.update_one(
        {"id": thread_id},
        {"$inc": {"response_count": 1}}
    )
    
    return response

# Voting endpoints
@api_router.post("/responses/{response_id}/vote", status_code=status.HTTP_200_OK)
async def vote_response(response_id: str, vote_create: VoteCreate, current_user: User = Depends(get_current_user)):
    if vote_create.vote_type not in ["up", "down"]:
        raise HTTPException(status_code=400, detail="Invalid vote type")
    
    # Check if response exists
    response = await db.responses.find_one({"id": response_id})
    if not response:
        raise HTTPException(status_code=404, detail="Response not found")
    
    # Check if user already voted on this response
    existing_vote = await db.votes.find_one({"response_id": response_id, "user_id": current_user.id})
    
    if existing_vote:
        # Update existing vote
        old_vote_type = existing_vote["vote_type"]
        if old_vote_type != vote_create.vote_type:
            await db.votes.update_one(
                {"id": existing_vote["id"]},
                {"$set": {"vote_type": vote_create.vote_type}}
            )
            
            # Update response vote counts
            if old_vote_type == "up":
                await db.responses.update_one({"id": response_id}, {"$inc": {"thumbs_up": -1}})
                if vote_create.vote_type == "down":
                    await db.responses.update_one({"id": response_id}, {"$inc": {"thumbs_down": 1}})
            else:  # old_vote_type == "down"
                await db.responses.update_one({"id": response_id}, {"$inc": {"thumbs_down": -1}})
                if vote_create.vote_type == "up":
                    await db.responses.update_one({"id": response_id}, {"$inc": {"thumbs_up": 1}})
            
            # Update credits for response author
            if vote_create.vote_type == "up" and old_vote_type == "down":
                await db.users.update_one({"id": response["author_id"]}, {"$inc": {"credits": 5}})
            elif vote_create.vote_type == "down" and old_vote_type == "up":
                await db.users.update_one({"id": response["author_id"]}, {"$inc": {"credits": -5}})
    else:
        # Create new vote
        vote = Vote(
            response_id=response_id,
            user_id=current_user.id,
            vote_type=vote_create.vote_type
        )
        
        vote_dict = prepare_for_mongo(vote.dict())
        await db.votes.insert_one(vote_dict)
        
        # Update response vote counts
        if vote_create.vote_type == "up":
            await db.responses.update_one({"id": response_id}, {"$inc": {"thumbs_up": 1}})
            # Award 5 credits to response author
            await db.users.update_one({"id": response["author_id"]}, {"$inc": {"credits": 5}})
        else:
            await db.responses.update_one({"id": response_id}, {"$inc": {"thumbs_down": 1}})
    
    return {"message": "Vote recorded successfully"}

# User profile endpoint
@api_router.get("/profile", response_model=User)
async def get_profile(current_user: User = Depends(get_current_user)):
    # Get updated user data with current credits
    user_data = await db.users.find_one({"id": current_user.id})
    return User(**user_data)

# Rewards endpoints
@api_router.get("/rewards", response_model=List[Reward])
async def get_rewards():
    # Return some placeholder rewards
    rewards = [
        Reward(id="1", name="Bronze Badge", description="A shiny bronze badge for your profile", cost=50, category="badges"),
        Reward(id="2", name="Silver Badge", description="A prestigious silver badge", cost=150, category="badges"),
        Reward(id="3", name="Gold Badge", description="The ultimate gold badge", cost=300, category="badges"),
        Reward(id="4", name="Helper Certificate", description="Digital certificate recognizing your help", cost=100, category="certificates"),
        Reward(id="5", name="Expert Certificate", description="Expert level certificate", cost=250, category="certificates"),
        Reward(id="6", name="PeerWise T-Shirt", description="Exclusive PeerWise branded t-shirt", cost=500, category="merchandise"),
    ]
    return rewards

@api_router.post("/rewards/{reward_id}/redeem", status_code=status.HTTP_200_OK)
async def redeem_reward(reward_id: str, current_user: User = Depends(get_current_user)):
    # Get reward details (in real app, this would be from database)
    rewards = {
        "1": {"cost": 50, "name": "Bronze Badge"},
        "2": {"cost": 150, "name": "Silver Badge"},
        "3": {"cost": 300, "name": "Gold Badge"},
        "4": {"cost": 100, "name": "Helper Certificate"},
        "5": {"cost": 250, "name": "Expert Certificate"},
        "6": {"cost": 500, "name": "PeerWise T-Shirt"},
    }
    
    if reward_id not in rewards:
        raise HTTPException(status_code=404, detail="Reward not found")
    
    reward = rewards[reward_id]
    
    # Check if user has enough credits
    user_data = await db.users.find_one({"id": current_user.id})
    if user_data["credits"] < reward["cost"]:
        raise HTTPException(status_code=400, detail="Insufficient credits")
    
    # Deduct credits
    await db.users.update_one(
        {"id": current_user.id},
        {"$inc": {"credits": -reward["cost"]}}
    )
    
    return {"message": f"Successfully redeemed {reward['name']}!"}

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()