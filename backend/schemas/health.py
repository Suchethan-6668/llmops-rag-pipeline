from typing import Any

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    backend_url: str
    phoenix_ui_url: str
    index: dict[str, Any]
