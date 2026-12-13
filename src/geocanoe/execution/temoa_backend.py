"""Narrow integration boundary for the installed TEMOA v4 package."""

from __future__ import annotations

import json
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from typing import Any

from temoa import TemoaConfig, TemoaSequencer
from temoa.cli import setup_logging as setup_temoa_logging


def distribution_record() -> dict[str, Any]:
    """Describe the active TEMOA installation for reproducible run manifests.

    Return distribution version and available direct-URL/editable/VCS metadata.
    Unavailable provenance fields are ``None`` rather than guessed from the
    declared dependency pin. An absent distribution raises ``RuntimeError``.
    Reading an editable install does not establish its working-tree cleanliness.
    This inspects package metadata only and does not launch a model.
    """

    try:
        installed = distribution("temoa")
    except PackageNotFoundError as exc:
        raise RuntimeError(
            "TEMOA v4 is not installed. Install GeoCANOE from pyproject.toml "
            "with `python -m pip install -e .`."
        ) from exc

    record: dict[str, Any] = {
        "distribution": "temoa",
        "version": installed.version,
        "source_url": None,
        "editable": False,
        "vcs": None,
        "requested_revision": None,
        "commit": None,
    }

    direct_url_text = installed.read_text("direct_url.json")
    if direct_url_text is None:
        return record

    try:
        direct_url = json.loads(direct_url_text)
    except json.JSONDecodeError:
        return record

    vcs_info = direct_url.get("vcs_info", {})
    dir_info = direct_url.get("dir_info", {})
    record.update(
        {
            "source_url": direct_url.get("url"),
            "editable": dir_info.get("editable", False),
            "vcs": vcs_info.get("vcs"),
            "requested_revision": vcs_info.get("requested_revision"),
            "commit": vcs_info.get("commit_id"),
        }
    )
    return record


def run_temoa(
    config_path: Path,
    output_path: Path,
    *,
    silent: bool,
) -> None:
    """Invoke the installed TEMOA v4 API for an already prepared run database.

    ``config_path`` supplies solver/model execution options; ``output_path``
    receives TEMOA's logs and outputs. Configure package logging, build
    ``TemoaConfig`` and execute ``TemoaSequencer``. With ``silent=False``, show
    the config and require an explicit terminal confirmation; rejection raises
    ``RuntimeError``. Solver/model errors otherwise propagate to the run wrapper.

    This is the GeoCANOE-to-optimizer boundary. It does not construct Gold or
    make the input database copy: ``execution.run`` owns isolation, effective
    paths, diagnostics, provenance and failure retention around this call.
    """

    setup_temoa_logging(output_path, silent=silent)

    config = TemoaConfig.build_config(
        config_file=config_path,
        output_path=output_path,
        silent=silent,
    )

    if not silent:
        print(config)
        confirmation = input("\nContinue with this TEMOA configuration? [y/N]: ").strip()
        if confirmation.casefold() not in {"y", "yes"}:
            raise RuntimeError("TEMOA run cancelled by user.")

    sequencer = TemoaSequencer(config=config)
    sequencer.start()
