import os
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from .routers import auth_admin, catalog, providers, stock, sales, reports, purchasing, accounting, subscription, assistant

app = FastAPI(title="Pharmetix API", version="0.1.0",
              description="Multi-tenant pharmacy ERP. Business logic lives here; every query is scoped to the caller's tenant.")
for r in (auth_admin, catalog, providers, stock, sales, reports, purchasing, accounting, subscription, assistant):
    app.include_router(r.router, prefix="/api")


@app.get("/api/health", tags=["system"])
def health():
    return {"status": "ok"}


@app.exception_handler(HTTPException)
async def http_exc(_, e: HTTPException):
    return JSONResponse({"error": e.detail}, status_code=e.status_code)


FRONT = os.getenv("FRONTEND_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "frontend"))
if os.path.isdir(FRONT):
    app.mount("/", StaticFiles(directory=FRONT, html=True), name="frontend")
