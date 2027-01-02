"""Loads a video's sim from its own folder.

The sims stay in the episode folders, outside the simulator's. Whatever plays
one, or reads its numbers, loads it here.

Typical use:

    engine = sim_loader.load("curve", "curve")   # curve/curve.py
    engine.COST["rock"]                          # 2
"""

import importlib.util
import os
import sys
import types

import modules


def load(folder: str, module_name: str) -> types.ModuleType:
    """Imports <folder>/<module_name>.py once, with its folder on the path.

    Args:
        folder: The episode folder, relative to the project folder.
        module_name: The sim's file name without ".py".

    Returns:
        The module.

    Raises:
        SystemExit: There's no such file: the simulator's folder was copied
            without the project around it.
        ImportError: A different module of that name is already loaded
            (such as the curve/ folder itself, which a plain "import curve"
            from the project folder finds).
    """
    path = os.path.join(modules.PROJECT_ROOT, folder, module_name + ".py")
    loaded = sys.modules.get(module_name)
    if loaded is not None:
        where = getattr(loaded, "__file__", None)
        if where and _same_file(where, path):
            return loaded
        raise ImportError(
            f"a different '{module_name}' is already loaded "
            f"({where or 'a folder, not a file'}), not {folder}/"
            f"{module_name}.py"
        )
    if not os.path.isfile(path):
        raise SystemExit(
            f"There's no {folder}/{module_name}.py in {modules.PROJECT_ROOT}. "
            "The simulator plays the sims in the folders around its own, so "
            "it needs the whole project: download it again and keep them "
            "together."
        )
    sys.path.insert(0, os.path.join(modules.PROJECT_ROOT, folder))
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"no sim at {folder}/{module_name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        # A half-run module would be handed to every later batch.
        del sys.modules[module_name]
        raise
    return module


def _same_file(first: str, second: str) -> bool:
    """Says whether two paths name the same file, however they're written."""
    return os.path.normcase(os.path.realpath(first)) == os.path.normcase(
        os.path.realpath(second)
    )
