import os, sys, tempfile
import pytest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["METRICLENS_AUTH"] = "on"          # the suite exercises login + RBAC; open mode is tested separately
from backend.app import create_app
from backend import seed
from backend.db import connect

@pytest.fixture(scope="session")
def app(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("db") / "t.db")
    app = create_app(db_path=path)
    c = connect(path); seed.load_sample_data(c, "base"); c.close()      # app starts empty; load data for the suite
    return app

@pytest.fixture()
def client(app):
    return app.test_client()

def _tok(client, email, pw):
    return {"Authorization": "Bearer " + client.post("/api/auth/login", json={"email": email, "password": pw}).json["token"]}

@pytest.fixture(scope="session")
def admin(app):
    return _tok(app.test_client(), "admin@metriclens.io", "Admin@123")
@pytest.fixture(scope="session")
def viewer(app):
    return _tok(app.test_client(), "viewer@metriclens.io", "Demo@1234")
@pytest.fixture(scope="session")
def analyst(app):
    return _tok(app.test_client(), "analyst@metriclens.io", "Demo@1234")
