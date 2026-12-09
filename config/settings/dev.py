from .base import *  # noqa: F403
from .base import env

DEBUG = env.bool("DEBUG", default=True)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
ARCHIVOS_X_ACCEL = env.bool("ARCHIVOS_X_ACCEL", default=False)
CONFIAR_X_REAL_IP = env.bool("CONFIAR_X_REAL_IP", default=False)
STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}  # noqa: F405
