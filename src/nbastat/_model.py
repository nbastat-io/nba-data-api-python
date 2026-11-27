from __future__ import annotations

from dataclasses import fields
from typing import Any, ClassVar, Dict, Mapping, Tuple, Type, TypeVar

M = TypeVar("M", bound="Model")


class Model:
    """Base for response models.

    Fields the API returns that this version of the library does not know about are
    ignored, so a newer API does not break older clients. The full JSON object is still
    available as `raw`.
    """

    _nested: ClassVar[Dict[str, Tuple[Type["Model"], bool]]] = {}

    @classmethod
    def from_dict(cls: Type[M], data: Mapping[str, Any]) -> M:
        """Build a model from an API JSON object. Missing fields become `None`."""
        values = {}
        for field in fields(cls):  # type: ignore[arg-type]
            value = data.get(field.name)
            nested = cls._nested.get(field.name)
            if nested is not None and value is not None:
                model, is_list = nested
                value = [model.from_dict(item) for item in value] if is_list else model.from_dict(value)
            values[field.name] = value
        instance = cls(**values)
        object.__setattr__(instance, "_raw", dict(data))
        return instance

    @property
    def raw(self) -> Dict[str, Any]:
        """The JSON object this model was built from, including unknown fields."""
        return dict(getattr(self, "_raw", {}))

    def to_dict(self) -> Dict[str, Any]:
        """Return the JSON object this model was built from (the same as `raw`)."""
        return self.raw
