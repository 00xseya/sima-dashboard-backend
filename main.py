from fastapi import FastAPI, File, UploadFile, Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials, OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.middleware.cors import CORSMiddleware
from datetime import datetime
import jwt
from PIL import Image
import io
from transformers import pipeline
from auth import authenticate_user, create_access_token, SECRET_KEY, ALGORITHM
from supabase import create_client, Client
import os
from dotenv import load_dotenv

load_dotenv()

# Supabase client
supabase_url = os.getenv("SUPABASE_URL")
supabase_key = os.getenv("SUPABASE_KEY")
supabase: Client = create_client(supabase_url, supabase_key)

app = FastAPI()

# CORS (allow your frontend origin)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "https://your-frontend.vercel.app"],  # add your deployed frontend URL later
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

security = HTTPBearer()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

# ----- AI setup -----
classifier = pipeline("zero-shot-image-classification", model="openai/clip-vit-base-patch32")
CANDIDATE_LABELS = ["fresh ripe fruit", "defective fruit with spots or rot", "foreign material", "overripe"]

def predict_defect(image_bytes):
    image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    result = classifier(image, candidate_labels=CANDIDATE_LABELS)
    defect_score = 1 - next(r['score'] for r in result if r['label'] == 'fresh ripe fruit')
    return {"defect_probability": round(defect_score, 2), "verdict": "REJECT" if defect_score > 0.3 else "PASS"}

def create_thumbnail(image_bytes, size=(80,80)):
    img = Image.open(io.BytesIO(image_bytes))
    img.thumbnail(size)
    buffered = io.BytesIO()
    img.save(buffered, format="JPEG")
    import base64
    return base64.b64encode(buffered.getvalue()).decode("utf-8")

# Dependency to get current user
def get_current_user(creds: HTTPAuthorizationCredentials = Depends(security)):
    token = creds.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload["sub"]
    except:
        raise HTTPException(401, "Invalid token")

# ----- API Endpoints (using Supabase) -----

@app.post("/token")
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = authenticate_user(form_data.username, form_data.password)
    if not user:
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    access_token = create_access_token(data={"sub": user["username"], "role": user["role"]})
    return {"access_token": access_token, "token_type": "bearer", "role": user["role"]}

@app.post("/api/qc/fruit")
async def fruit_qc(file: UploadFile = File(...), user=Depends(get_current_user)):
    image_bytes = await file.read()
    result = predict_defect(image_bytes)
    thumbnail = create_thumbnail(image_bytes)
    # Insert into Supabase
    supabase.table("audit_logs").insert({
        "user": user,
        "action": "fruit_qc",
        "result": result,
        "thumbnail": thumbnail,
        "timestamp": datetime.utcnow().isoformat()
    }).execute()
    return result

@app.get("/api/audit")
def get_audit(user=Depends(get_current_user)):
    response = supabase.table("audit_logs").select("*").order("timestamp", desc=True).execute()
    return response.data

@app.get("/api/warehouse/slots")
def get_warehouse_slots(user=Depends(get_current_user)):
    response = supabase.table("warehouse_slots").select("*").execute()
    slots = {row["slot_id"]: {"occupied": row["occupied"], "temperature": row["temperature"]} for row in response.data}
    return slots

@app.post("/api/warehouse/slot/{slot_id}")
async def update_slot(
    slot_id: str,
    occupied: bool = None,
    temperature: float = None,
    user=Depends(get_current_user)
):
    # Get current values for old state
    old_resp = supabase.table("warehouse_slots").select("*").eq("slot_id", slot_id).execute()
    if not old_resp.data:
        raise HTTPException(404, "Slot not found")
    old = old_resp.data[0]
    update_data = {}
    if occupied is not None:
        update_data["occupied"] = occupied
    if temperature is not None:
        update_data["temperature"] = temperature
    if not update_data:
        return old
    # Update the slot
    supabase.table("warehouse_slots").update(update_data).eq("slot_id", slot_id).execute()
    # Log to audit_logs
    supabase.table("audit_logs").insert({
        "user": user,
        "action": f"warehouse_update_{slot_id}",
        "result": {"old": old, "new": {**old, **update_data}},
        "timestamp": datetime.utcnow().isoformat()
    }).execute()
    # Return updated slot
    new_resp = supabase.table("warehouse_slots").select("*").eq("slot_id", slot_id).execute()
    return new_resp.data[0]

@app.post("/api/save-batch")
async def save_batch(batch_data: dict, user=Depends(get_current_user)):
    supabase.table("batches").insert({
        "user": user,
        "results": batch_data.get("results", []),
        "timestamp": datetime.utcnow().isoformat()
    }).execute()
    return {"message": "Batch saved"}

@app.get("/api/batches")
async def get_batches(user=Depends(get_current_user)):
    response = supabase.table("batches").select("*").order("timestamp", desc=True).execute()
    return response.data

@app.get("/api/batch/{batch_id}")
async def get_batch(batch_id: int, user=Depends(get_current_user)):
    response = supabase.table("batches").select("*").eq("id", batch_id).execute()
    if not response.data:
        raise HTTPException(404, "Batch not found")
    return response.data[0]

@app.get("/")
def root():
    return {"status": "ok", "message": "Sima Arome API with Supabase"}