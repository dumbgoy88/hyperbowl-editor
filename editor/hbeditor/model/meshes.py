"""Y-up viewport contract shared by procedural and native mesh providers."""
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from .stage import Record, Stage

Vec3 = tuple[float, float, float]
ZERO: Vec3 = (0., 0., 0.)
ONE: Vec3 = (1., 1., 1.)


@dataclass(frozen=True)
class Mesh:
    positions: NDArray[np.float32]  # N x 3
    indices: NDArray[np.uint32]     # triangle list
    uvs: NDArray[np.float32]        # N x 2, v=0 indexes the first texture row
    normals: NDArray[np.float32]    # N x 3
    texture: NDArray[np.uint8] | None = None  # H x W x RGB(A)
    color: Vec3 = ONE


class MeshProvider(Protocol):
    def names(self) -> tuple[str, ...]: ...
    def meshes(self, name: str) -> tuple[Mesh, ...]: ...


class EmptyMeshes:
    def __init__(self, reason: str = "Mesh pack provider unavailable") -> None:
        self.reason = reason

    def names(self) -> tuple[str, ...]:
        return ()

    def meshes(self, name: str) -> tuple[Mesh, ...]:
        return ()


def game_to_editor(positions: NDArray[np.float32]) -> NDArray[np.float32]:
    """Apply the native basis and units here once the original convention is known."""
    return positions


@dataclass(frozen=True)
class Instance:
    id: str
    model: str
    position: Vec3 = ZERO
    rotation: Vec3 = ZERO
    scale: Vec3 = ONE
    tint: Vec3 = ONE
    transformable: bool = False


def instance_for(record: Record) -> Instance | None:
    if record.command == "entity":
        try:
            _, model, _, position, rotation, scale, tint = [
                field.decode(tokens) for field, _, tokens in record.parameters()
            ]
        except ValueError:
            return None
        return Instance(record.id, model, position, rotation, scale, tint, True)
    if record.command == "load":
        try:
            _, model, index, scene, scale, *_ = record.tokens
            if int(index) == -1 or int(scene) >= 0:
                return Instance(record.id, model, scale=(float(scale.rstrip("fF")),) * 3)
        except ValueError:
            pass
    return None


def instances(stage: Stage) -> tuple[Instance, ...]:
    return tuple(instance for record in stage.records
                 if (instance := instance_for(record)) is not None)
