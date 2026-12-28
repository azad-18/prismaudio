"""Auto-register all built-in DSP processors and optional neural adapters."""

from . import (
    analysis,
    enhancement_dsp,
    mastering_dsp,
    neural_adapters,
    separation_dsp,
    source,
    surgical,
    transform_dsp,
)

_INITIALIZED = False


def register_all() -> None:
    global _INITIALIZED
    if _INITIALIZED:
        return
    source.register()
    separation_dsp.register()
    enhancement_dsp.register()
    surgical.register()
    mastering_dsp.register()
    transform_dsp.register()
    analysis.register()
    neural_adapters.register()
    _INITIALIZED = True
