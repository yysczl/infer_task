import uvicorn
from fastapi import FastAPI

app = FastAPI()

@app.get('/ready')
def ready():
    return 'succ'

if __name__ == '__main__':
    uvicorn.run(app, host="0.0.0.0", port=8080, log_level="info")