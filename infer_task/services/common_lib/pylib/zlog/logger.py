import logging
import logging.handlers
import os
import platform
import sys
import warnings
import json
from typing import Optional, Dict, Any, Union
from enum import Enum

handler = None
LOGDIR = "."

import socket

from pylib.fastapi import get_request_id, get_log_id, get_trace_code, get_uri, get_uber_trace_id, get_is_stress, get_stress_flag

LOGGING_CONFIG: dict = {
    "version": 1,
    "disable_existing_loggers": False,
    "loggers": {
        "uvicorn": {"level": "INFO"},
        "uvicorn.error": {"level": "ERROR"},
        "uvicorn.access": {"level": "INFO"},
    },
}

class RequestIdFilter(logging.Filter):
    def filter(self, record):
        record.log_id = get_log_id()
        record.request_id = get_request_id()
        record.trace_code = get_trace_code()
        record.uber_trace_id = get_uber_trace_id()
        record.uri = get_uri()
        record.stress_flag = get_stress_flag()
        return True

def get_local_ip():
    try:
        # 获取本地主机名
        host_name = socket.gethostname()
        # 获取本地主机的 IP 地址
        local_ip = socket.gethostbyname(host_name)
        return local_ip
    except socket.error as e:
        print(f"Error occurred while getting local IP: {e}")
        return None

class LogFormat(Enum):
    JSON = "json"
    TEXT = "text"

class CustomFormatter(logging.Formatter):
    """Enhanced formatter supporting dynamic format switching and better configuration."""

    def __init__(
        self,
        module: str,
        fmt: Optional[str] = None,
        datefmt: Optional[str] = None,
        style: str = '%',
        validate: bool = True,
        json_format: Union[bool, None] = None,
        extra_fields: Optional[Dict[str, Any]] = None
    ):
        super().__init__(fmt, datefmt, style, validate)
        self.module = module
        # Handle both boolean and string (from env var) inputs
        if json_format is None:
            # 尝试从环境变量中获取 json_format 的值，默认值为 True
            self.json_format = os.getenv('ZLOG_LOGGING_FORMAT_JSON', '1') == '1'
        else:
            self.json_format = json_format
        self.extra_fields = extra_fields or {}

    def _get_base_log_data(self, record: logging.LogRecord) -> Dict[str, Any]:
        """Get base log data that's common to all formats."""
        local_ip = get_local_ip()

        return {
            'time': self.formatTime(record),
            'level': record.levelname,
            'uri': getattr(record, 'uri', ''),
            'module': self.module,
            'file': f"{record.filename}:{record.lineno}",
            'message': record.getMessage(),
            'logId': getattr(record, 'log_id', ''),
            'requestId': getattr(record, 'request_id', ''),
            'tracecode': getattr(record, 'trace_code', ''),
            'uberTraceId': getattr(record, 'uber_trace_id', ''),
            'X-Zyb-Ctx-Stress-Flag': getattr(record, 'stress_flag', ''),
            'localIp': local_ip,
            **self.extra_fields
        }

    def _format_json(self, record: logging.LogRecord) -> str:
        """Format log record as JSON."""
        log_data = self._get_base_log_data(record)

        # Add exception info if present
        if record.exc_info:
            log_data['exception'] = self.formatException(record.exc_info).replace('\n', '\\n')

        # Add stack info if present
        if record.stack_info:
            log_data['stack_info'] = self.formatStack(record.stack_info).replace('\n', '\\n')

        # Handle UDA logging
        uda = getattr(record, 'uda', False)
        if get_is_stress() == "1":
            uda = False

        if uda:
            return f"tt=-notice.new tp=server.log {json.dumps(log_data)}"
        return json.dumps(log_data)

    def _format_text(self, record: logging.LogRecord) -> str:
        """Format log record as human-readable text."""
        log_data = self._get_base_log_data(record)

        # Create a readable format
        parts = [
            f"[{log_data['time']}]",
            f"[{log_data['level']}]",
            f"[{log_data['module']}]",
            f"[{log_data['file']}]"
        ]

        # Add message
        parts.append(log_data['message'])

        # Add context fields if they exist
        context_fields = ['logId', 'requestId', 'tracecode', 'uberTraceId', 'X-Zyb-Ctx-Stress-Flag']
        context = ' '.join(f"{k}={v}" for k, v in log_data.items()
                         if k in context_fields and v)
        if context:
            parts.append(f"[{context}]")

        # Add exception info if present
        if record.exc_info:
            parts.append(f"\nException:\n{self.formatException(record.exc_info)}")

        # Add stack info if present
        if record.stack_info:
            parts.append(f"\nStack:\n{self.formatStack(record.stack_info)}")

        return ' '.join(parts)

    def format(self, record: logging.LogRecord) -> str:
        """Format the log record according to the configured format."""
        if self.json_format:
            return self._format_json(record)
        return self._format_text(record)

def build_logger(
    module: str,
    logger_name: str,
    logger_filename: Optional[str] = None,
    json_format: Union[bool, None] = None,
    extra_fields: Optional[Dict[str, Any]] = None
) -> logging.Logger:
    """Build a logger with the specified configuration.

    Args:
        module: Name of the module
        logger_name: Name of the logger
        logger_filename: Optional filename for file handler
        json_format: Whether to use JSON format (True) or text format (False)
        extra_fields: Additional fields to include in log records
    """
    global handler

    formatter = CustomFormatter(module=module, json_format=json_format, extra_fields=extra_fields)

    # Set the format of root handlers
    if not logging.getLogger().handlers:
        if sys.version_info[1] >= 9:
            # This is for windows
            logging.basicConfig(level=logging.INFO, encoding="utf-8")
        else:
            if platform.system() == "Windows":
                warnings.warn(
                    "If you are running on Windows, "
                    "we recommend you use Python >= 3.9 for UTF-8 encoding."
                )
            logging.basicConfig(level=logging.INFO)
    logging.getLogger().handlers[0].setFormatter(formatter)
    logging.getLogger().handlers[0].addFilter(RequestIdFilter())

    # Redirect stdout and stderr to loggers
    stdout_logger = logging.getLogger("stdout")
    stdout_logger.setLevel(logging.INFO)
    sl = StreamToLogger(stdout_logger, logging.INFO)
    sys.stdout = sl

    stderr_logger = logging.getLogger("stderr")
    stderr_logger.setLevel(logging.ERROR)
    sl = StreamToLogger(stderr_logger, logging.ERROR)
    sys.stderr = sl

    # Get logger
    logger = logging.getLogger(logger_name)
    logger.setLevel(logging.INFO)

    # Add a file handler for all loggers
    if not (logger_filename is None or logger_filename.strip() == ""):
        if handler is None:
            os.makedirs(LOGDIR, exist_ok=True)
            filename = os.path.join(LOGDIR, logger_filename)
            handler = logging.handlers.TimedRotatingFileHandler(
                filename, when="D", utc=True, encoding="utf-8"
            )
            handler.setFormatter(formatter)

            handler.addFilter(RequestIdFilter())

            for name, item in logging.root.manager.loggerDict.items():
                if isinstance(item, logging.Logger):
                    item.addHandler(handler)

    return logger


class StreamToLogger(object):
    """
    Fake file-like stream object that redirects writes to a logger instance.
    """

    def __init__(self, logger, log_level=logging.INFO):
        self.terminal = sys.stdout
        self.logger = logger
        self.log_level = log_level
        self.linebuf = ""

    def __getattr__(self, attr):
        return getattr(self.terminal, attr)

    def write(self, buf):
        temp_linebuf = self.linebuf + buf
        self.linebuf = ""
        for line in temp_linebuf.splitlines(True):
            # From the io.TextIOWrapper docs:
            #   On output, if newline is None, any '\n' characters written
            #   are translated to the system default line separator.
            # By default sys.stdout.write() expects '\n' newlines and then
            # translates them so this is still cross platform.
            if line[-1] == "\n":
                encoded_message = line.encode("utf-8", "ignore").decode("utf-8")
                self.logger.log(self.log_level, encoded_message.rstrip())
            else:
                self.linebuf += line

    def flush(self):
        if self.linebuf != "":
            encoded_message = self.linebuf.encode("utf-8", "ignore").decode("utf-8")
            self.logger.log(self.log_level, encoded_message.rstrip())
        self.linebuf = ""
