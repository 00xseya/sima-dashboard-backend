from datetime import datetime, timedelta
from jose import jwt
from werkzeug.security import generate_password_hash, check_password_hash

import os
from dotenv import load_dotenv
load_dotenv()

SECRET_KEY = os.getenv("JWT_SECRET_KEY", "fallback-secret-for-dev")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

# Fake user DB with werkzeug hashing
fake_users_db = {
    "operator1": {
        "username": "operator1",
        "hashed_password": generate_password_hash("password123"),
        "role": "qc"
    },
    "admin1": {
        "username": "admin1",
        "hashed_password": generate_password_hash("adminpass"),
        "role": "admin"
    }
}

def verify_password(plain_password, hashed_password):
    return check_password_hash(hashed_password, plain_password)

def authenticate_user(username: str, password: str):
    user = fake_users_db.get(username)
    if not user or not verify_password(password, user["hashed_password"]):
        return False
    return user

def create_access_token(data: dict, expires_delta: timedelta = None):
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)