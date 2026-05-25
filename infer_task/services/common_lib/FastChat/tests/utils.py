import logging
import os
import subprocess
import sys
import time
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

import openai
import requests

# from vllm.entrypoints.openai.cli_args import make_arg_parser
# from vllm.utils import FlexibleArgumentParser, get_open_port

# Configure logger
logger = logging.getLogger(__name__)


class BaseOpenAIServer(ABC):
    """
    Abstract base class for OpenAI-compatible servers.
    Provides common functionality for both remote and local server implementations.
    """

    DUMMY_API_KEY = "token-abc123"

    def __init__(
        self,
        host: str = "localhost",
        port: Optional[int] = None,
        max_wait_seconds: Optional[float] = None,
    ) -> None:
        """
        Initialize the base OpenAI server.

        Args:
            host: The host address to bind to.
            port: The port to bind to. If None, an available port will be found.
            max_wait_seconds: Maximum time to wait for the server to start.
        """
        self.host = host
        self.port = port if port is not None else get_open_port()
        self.max_wait_seconds = max_wait_seconds or 240
        self.proc = None

    @abstractmethod
    def start(self) -> None:
        """Start the server. Must be implemented by subclasses."""
        pass

    @abstractmethod
    def stop(self) -> None:
        """Stop the server. Must be implemented by subclasses."""
        pass

    def _wait_for_server(self, *, url: str, timeout: float) -> None:
        """
        Wait for the server to be ready by checking the health endpoint.

        Args:
            url: The health check URL.
            timeout: Maximum time to wait in seconds.
        """
        start = time.time()
        while True:
            try:
                if requests.get(url).status_code == 200:
                    break
            except Exception:
                if self.proc is not None:
                    result = self.proc.poll()
                    if result is not None and result != 0:
                        raise RuntimeError("Server exited unexpectedly.") from None

            time.sleep(0.5)
            if time.time() - start > timeout:
                raise RuntimeError("Server failed to start in time.") from None

    @property
    def url_root(self) -> str:
        """Get the root URL of the server."""
        return f"http://{self.host}:{self.port}"

    def url_for(self, *parts: str) -> str:
        """
        Build a URL for a specific endpoint.

        Args:
            *parts: URL path parts to join.

        Returns:
            The complete URL.
        """
        return self.url_root + "/" + "/".join(parts)

    def get_client(self, **kwargs) -> openai.OpenAI:
        """
        Get a synchronous OpenAI client for the server.

        Args:
            **kwargs: Additional arguments to pass to the OpenAI client.

        Returns:
            An OpenAI client configured to use this server.
        """
        if "timeout" not in kwargs:
            kwargs["timeout"] = 60
        return openai.OpenAI(
            base_url=self.url_for("v1"),
            api_key=self.DUMMY_API_KEY,
            max_retries=0,
            **kwargs,
        )

    def get_async_client(self, **kwargs) -> openai.AsyncOpenAI:
        """
        Get an asynchronous OpenAI client for the server.

        Args:
            **kwargs: Additional arguments to pass to the OpenAI client.

        Returns:
            An asynchronous OpenAI client configured to use this server.
        """
        if "timeout" not in kwargs:
            kwargs["timeout"] = 60
        return openai.AsyncOpenAI(
            base_url=self.url_for("v1"),
            api_key=self.DUMMY_API_KEY,
            max_retries=0,
            **kwargs,
        )

    def __enter__(self) -> "BaseOpenAIServer":
        """Start the server when entering the context."""
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        """Stop the server when exiting the context."""
        self.stop()


class RemoteOpenAIServer(BaseOpenAIServer):
    """
    A class to manage a remote OpenAI-compatible server using vLLM for testing purposes.
    """

    def __init__(
        self,
        model: str,
        vllm_serve_args: List[str],
        *,
        env_dict: Optional[Dict[str, str]] = None,
        auto_port: bool = True,
        max_wait_seconds: Optional[float] = None,
    ) -> None:
        """
        Initialize the RemoteOpenAIServer.

        Args:
            model: The model to load and serve.
            vllm_serve_args: Command line arguments for the vLLM server.
            env_dict: Optional environment variables to set for the server process.
            auto_port: Whether to automatically find an available port.
            max_wait_seconds: Maximum time to wait for the server to start.
        """
        if auto_port:
            if "-p" in vllm_serve_args or "--port" in vllm_serve_args:
                raise ValueError(
                    "You have manually specified the port when `auto_port=True`."
                )

        parser = FlexibleArgumentParser(description="vLLM's remote OpenAI server.")
        parser = make_arg_parser(parser)
        args = parser.parse_args(["--model", model, *vllm_serve_args])

        super().__init__(
            host=str(args.host or "localhost"),
            port=int(args.port) if not auto_port else None,
            max_wait_seconds=max_wait_seconds,
        )

        self.model = model
        self.vllm_serve_args = [*vllm_serve_args, "--port", str(self.port)]
        self.env_dict = env_dict

    def start(self) -> None:
        """Start the vLLM server process."""
        if self.proc is not None:
            return  # Already started

        env = os.environ.copy()
        env["VLLM_WORKER_MULTIPROC_METHOD"] = "spawn"
        if self.env_dict is not None:
            env.update(self.env_dict)

        logger.info(f"start server with env: {env}")

        self.proc = subprocess.Popen(
            ["vllm", "serve", self.model, *self.vllm_serve_args],
            env=env,
            stdout=sys.stdout,
            stderr=sys.stderr,
        )

        self._wait_for_server(url=self.url_for("health"), timeout=self.max_wait_seconds)

    def stop(self) -> None:
        """Stop the vLLM server process."""
        if self.proc is None:
            return  # Already stopped

        self.proc.terminate()
        try:
            self.proc.wait(8)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.proc = None


class LocalOpenAIServer(BaseOpenAIServer):
    """
    A class to manage a local OpenAI-compatible server for testing purposes.
    This implementation assumes the server is already running and only manages the connection.
    """

    def __init__(
        self,
        host: str = "localhost",
        port: Optional[int] = None,
        max_wait_seconds: Optional[float] = None,
    ) -> None:
        """
        Initialize the LocalOpenAIServer.

        Args:
            host: The host address where the server is running.
            port: The port where the server is running.
            max_wait_seconds: Maximum time to wait for server connection check.
        """
        super().__init__(host=host, port=port, max_wait_seconds=max_wait_seconds)

    def start(self) -> None:
        """Verify connection to the local server."""
        self._wait_for_server(url=self.url_for("ready"), timeout=self.max_wait_seconds)

    def stop(self) -> None:
        """No-op as we don't manage the server lifecycle."""
        pass
