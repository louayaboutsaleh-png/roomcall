"""RoomCall: hotel guests send simple requests; reception sees and closes them."""
import os

from flask import Flask

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def create_app(test_config=None):
    """Create the Flask app. Tests pass test_config to use a temporary database."""
    app = Flask(__name__)
    app.config["DATABASE"] = os.path.join(BASE_DIR, "roomcall.db")
    if test_config:
        app.config.update(test_config)
    return app


# Used by `flask --app app run` and by the PythonAnywhere WSGI file.
app = create_app()
