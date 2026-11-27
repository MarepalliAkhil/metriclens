"""Start MetricLens:  python run.py   ->  http://127.0.0.1:5000"""
import logging
import os

from backend.app import create_app

logging.basicConfig(level=logging.INFO)

if __name__ == "__main__":
    app = create_app()
    port = int(os.environ.get("PORT", 5000))
    print(f"\n  MetricLens running at http://127.0.0.1:{port}\n  Demo login: admin@metriclens.io / Admin@123\n")
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=port, debug=False, threaded=True)
