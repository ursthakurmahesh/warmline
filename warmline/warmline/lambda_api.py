"""Lambda entry point for the API: the same FastAPI app, wrapped by Mangum."""
from mangum import Mangum

from .api import app

handler = Mangum(app, lifespan="off")
