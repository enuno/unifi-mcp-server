"""UniFi InnerSpace API models (Phase 6).

InnerSpace (indoor location/analytics) is read-only via the Cloud Connector
proxy. Validate v1.3.23 wire records separately from legacy permissive models.
"""

from __future__ import annotations

from typing import Any, Literal, NotRequired

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from typing_extensions import TypedDict


class _Device(TypedDict):
    id: str
    name: str
    model: str
    mac: str | None
    serial: str | None


class _Placed(_Device):
    floor_plan_id: str
    x: float
    y: float
    status: Literal["online", "offline"]


class _AccessPoint(_Placed):
    height: float
    azimuth: float
    mount: Literal["ceiling", "wall", "rack", "floor"] | None


class _Switch(_Placed):
    type: Literal["switch"]


class _FloorPlan(TypedDict):
    id: str
    name: str
    floor_number: NotRequired[float]
    image_url: NotRequired[str]
    ppm: NotRequired[float]
    width: NotRequired[float]
    height: NotRequired[float]
    origin_x: NotRequired[float]
    origin_y: NotRequired[float]
    site_id: NotRequired[str]


class _Project(TypedDict):
    id: str
    title: str
    createdAt: str
    updatedAt: str


class _Location(TypedDict):
    longitude: float
    latitude: float
    zoom: float


class _Plan(_Project):
    type: Literal["real", "blank", "sample", "geo"]
    projectId: str
    siteId: NotRequired[str | None]
    ordering: float
    location: _Location | None
    attenuation: float | None


class _Product(TypedDict):
    id: str
    sku: NotRequired[str]


class _Material(TypedDict):
    id: str
    name: str
    projectId: str


class _Point(TypedDict):
    x: float
    y: float
    z: float


class _Shape(TypedDict):
    # Common fields only. Variant-specific geometry is passed through verbatim.
    id: str
    projectId: str
    planId: str | None
    type: str
    position: list[_Point]
    status: float


class _ProjectData(TypedDict):
    shapes: list[_Shape]
    plans: list[_Plan]
    products: list[_Product]
    wallTypes: list[_Material]
    attenuationObjectTypes: list[_Material]
    project: _Project


COLLECTION_SCHEMAS: dict[str, TypeAdapter[Any]] = {
    "devices": TypeAdapter(list[_Device]),
    "access_points": TypeAdapter(list[_AccessPoint]),
    "switches": TypeAdapter(list[_Switch]),
    "floor_plans": TypeAdapter(list[_FloorPlan]),
}
PROJECT_SCHEMA = TypeAdapter(_ProjectData)


class InnerSpaceAccessPoint(BaseModel):
    """Access point placed on an InnerSpace floor plan."""

    id: str | None = Field(None, description="Access point identifier")
    name: str | None = Field(None, description="Access point name")
    site_id: str | None = Field(None, alias="siteId", description="Associated site")

    model_config = ConfigDict(populate_by_name=True, extra="allow")


class InnerSpaceFloorPlan(BaseModel):
    """InnerSpace floor plan."""

    id: str | None = Field(None, description="Plan identifier")
    name: str | None = Field(None, description="Plan name")
    site_id: str | None = Field(None, alias="siteId", description="Associated site")

    model_config = ConfigDict(populate_by_name=True, extra="allow")


class InnerSpaceInventoryItem(BaseModel):
    """Unplaced device in InnerSpace inventory."""

    id: str | None = Field(None, description="Device identifier")
    name: str | None = Field(None, description="Device name")
    site_id: str | None = Field(None, alias="siteId", description="Associated site")

    model_config = ConfigDict(populate_by_name=True, extra="allow")


class InnerSpaceProject(BaseModel):
    """InnerSpace project data for integration."""

    id: str | None = Field(None, description="Project identifier")
    name: str | None = Field(None, description="Project name")

    model_config = ConfigDict(populate_by_name=True, extra="allow")


class InnerSpaceSwitch(BaseModel):
    """Switch placed on an InnerSpace floor plan."""

    id: str | None = Field(None, description="Switch identifier")
    name: str | None = Field(None, description="Switch name")
    site_id: str | None = Field(None, alias="siteId", description="Associated site")

    model_config = ConfigDict(populate_by_name=True, extra="allow")


__all__ = [
    "COLLECTION_SCHEMAS",
    "PROJECT_SCHEMA",
    "InnerSpaceAccessPoint",
    "InnerSpaceFloorPlan",
    "InnerSpaceInventoryItem",
    "InnerSpaceProject",
    "InnerSpaceSwitch",
]
