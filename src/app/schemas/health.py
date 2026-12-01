from typing import Literal

from pydantic import BaseModel


class Health(BaseModel):
    status: Literal["ok", "degraded", "down"]
    model: Literal["ok", "unavailable"]
