from fastapi import FastAPI, BackgroundTasks, WebSocket, WebSocketDisconnect, Depends, Request, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI()

# Configure CORS - Allow specific origins
def get_allowed_origins():
    """
    Get allowed origins from environment variables or use defaults
    """
    # Check if ALLOWED_ORIGINS is set in environment
    env_origins = os.getenv("ALLOWED_ORIGINS")
    if env_origins:
        return [origin.strip() for origin in env_origins.split(",")]
    
    # Default origins for development and common deployments
    return [
        "http://localhost:3000",
    ]

allowed_origins = get_allowed_origins()

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["*"],
)
