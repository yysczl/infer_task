# log_config.py
import logging
import os

logger = logging.getLogger("auto_infer")

LOG_DIR = "logs"
os.makedirs(LOG_DIR, exist_ok=True)

class HeartbeatFilter(logging.Filter):
    """过滤包含 /heartbeat 的访问日志"""
    def filter(self, record):
        if hasattr(record, 'message') and '"POST /heartbeat' in record.message:
            return False
        return True

LOGGING_CONFIG = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {
            "()": "uvicorn.logging.DefaultFormatter",
            "fmt": "%(levelprefix)s %(message)s",
            "use_colors": None,
        },
        "access": {
            "()": "uvicorn.logging.AccessFormatter",
            "fmt": '%(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s',
        },
        "file": {
            "format": "%(asctime)s - %(name)s - %(filename)s:%(lineno)d - %(levelname)s - %(message)s",
            "datefmt": "%Y-%m-%d %H:%M:%S"
        }
    },
    "filters": {
        "heartbeat_filter": {
            "()": HeartbeatFilter
        }
    },
    "handlers": {
        "default": {
            "formatter": "default",
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stderr",
        },
        "access": {
            "formatter": "access",
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "filters": ["heartbeat_filter"]
        },
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": os.path.join(LOG_DIR, "app.log"),
            "maxBytes": 512 * 1024 * 1024,  # 5 MB
            "backupCount": 4,
            "encoding": "utf-8",
            "formatter": "file",
            "filters": ["heartbeat_filter"]
        }
    },
    "loggers": {
        "uvicorn": {"handlers": ["default", "file"], "level": "INFO"},
        "uvicorn.error": {"level": "INFO"},
        "uvicorn.access": {"handlers": ["access", "file"], "level": "INFO", "propagate": False},
        "auto_infer": {"handlers": ["file"], "level": "DEBUG", "propagate": False},
    },
}