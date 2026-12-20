from fastapi import FastAPI
from app.routes.routes import router

app = FastAPI(title='Debenture AI Multiagentes',version='1.0.0')
app.include_router(router)
