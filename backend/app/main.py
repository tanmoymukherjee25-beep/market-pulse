from fastapi import FastAPI

app = FastAPI(
    title="MARKET PULSE API",
    version="0.1.0",
    description="India-focused market data and sentiment intelligence API.",
)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "market-pulse-api"}
