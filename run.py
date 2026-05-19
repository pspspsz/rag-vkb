"""启动入口"""
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from app.core.config_loader import ConfigLoader

if __name__ == "__main__":
    import uvicorn
    cfg = ConfigLoader()
    app_cfg = cfg.settings["app"]
    print(f"Starting RAG-VKB on http://{app_cfg['host']}:{app_cfg['port']}")
    print(f"Demo mode: {app_cfg['demo_mode']}")
    print(f"API docs: http://{app_cfg['host']}:{app_cfg['port']}/docs")
    uvicorn.run("app.main:app", host=app_cfg["host"], port=app_cfg["port"], reload=app_cfg.get("debug", False))
