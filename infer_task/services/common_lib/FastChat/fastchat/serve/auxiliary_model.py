import dataclasses
from dataclasses import dataclass, make_dataclass, fields
from typing import Any, Union, Mapping
from enum import Enum

class FieldSource(Enum):
    DEFAULT = "default"
    REQUEST = "request"
    ENVIRONMENT = "environment"
    INFER_PARAMS_FILE = "infer_params_file"

@dataclass
class TrackedSourceFields():
    temperature: float = 1.0
    top_p: float = 1.0
    top_k: int = -1
    presence_penalty: float = 0.0
    frequency_penalty: float = 0.0
    repetition_penalty: float = 1.0

    temperature_source: FieldSource = FieldSource.DEFAULT
    top_p_source: FieldSource = FieldSource.DEFAULT
    top_k_source: FieldSource = FieldSource.DEFAULT
    presence_penalty_source: FieldSource = FieldSource.DEFAULT
    frequency_penalty_source: FieldSource = FieldSource.DEFAULT
    repetition_penalty_source: FieldSource = FieldSource.DEFAULT

    def update_with_source(self, updates: Mapping[str, Any], source: Union[FieldSource, Mapping[str, FieldSource]]) -> None:
        if isinstance(source, FieldSource):
            source_map = {k: source for k in updates}
        elif isinstance(source, dict):
            missing = set(updates) - set(source)
            if missing:
                raise ValueError(f"Missing sources for fields: {missing}")
            source_map = source
        else:
            raise TypeError("source must be FieldSource or dict")

        for field_name, value in updates.items():
            if not hasattr(self, field_name):
                raise AttributeError(f"Unknown field: {field_name}")
            if not hasattr(self, f"{field_name}_source"):
                raise AttributeError(f"Source field missing (should not happen): {field_name}_source")
            setattr(self, field_name, value)
            setattr(self, f"{field_name}_source", source_map[field_name])
    
    def __repr__(self) -> str:
        parts = []
        field_names = {f.name for f in fields(self)}
    
        for name in field_names:
            val = getattr(self, name)
            if name.endswith('_source'):
                parts.append(f"{name}={val.name!r}")
            else:
                parts.append(f"{name}={val!r}")
        
        return f"{', '.join(parts)}"