"""rcstruct – RC structural analysis, design and detailing (Phase 1 core).

Results produced by this software must be checked and approved by a
qualified, licensed structural engineer.
"""

__version__ = "0.2.0"

DISCLAIMER = (
    "Results produced by this software must be checked and approved by a qualified, "
    "licensed structural engineer before use."
)

from . import units  # noqa: E402
from .model import *  # noqa: E402,F401,F403
from .codes import CodeSet, CodeProfile, default_registry, CombinationOptions  # noqa: E402,F401
from .materials import ConcreteMaterial, RebarMaterial, MaterialLibrary, bar, BAR_SETS  # noqa: E402,F401
from .modeller import Modeller  # noqa: E402,F401
