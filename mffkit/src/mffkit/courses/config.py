"""Configuration defaults for public course point sources.

All values can be overridden through environment variables:

``LINEAR_ALGEBRA_SHEET_URL``
    Public Google Sheet CSV export for Linear Algebra.
``DISCRETE_MATHS_PDF_URL``
    Public weekly results PDF for Discrete Maths.
``STUDY_IDENTITY``
    Nickname used to select the single student row/line in each source.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

__all__ = [
    "DEFAULT_DISCRETE_MATHS_PDF_URL",
    "DEFAULT_LINEAR_ALGEBRA_SHEET_URL",
    "DEFAULT_STUDY_IDENTITY",
    "DISCRETE_MATHS_PDF_URL_ENV_VAR",
    "LINEAR_ALGEBRA_SHEET_URL_ENV_VAR",
    "STUDY_IDENTITY_ENV_VAR",
    "CoursesConfig",
]

LINEAR_ALGEBRA_SHEET_URL_ENV_VAR = "LINEAR_ALGEBRA_SHEET_URL"
DISCRETE_MATHS_PDF_URL_ENV_VAR = "DISCRETE_MATHS_PDF_URL"
STUDY_IDENTITY_ENV_VAR = "STUDY_IDENTITY"

#: Public read-only Google Sheet export (Linear Algebra points).
DEFAULT_LINEAR_ALGEBRA_SHEET_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "1POz_D69OJmi00aMQKqrAcpHZ4YcAHugbZJq9QqD_jgo/export?format=csv&gid=0"
)

#: Public weekly results PDF (Discrete Maths points).
DEFAULT_DISCRETE_MATHS_PDF_URL = "https://kam.mff.cuni.cz/~fiala/DM.CV/vysledky.pdf"

#: Default nickname whose row/line is read from the public sources.
DEFAULT_STUDY_IDENTITY = "mforgo"


@dataclass(frozen=True, slots=True)
class CoursesConfig:
    """Immutable course-source configuration."""

    linear_algebra_sheet_url: str = DEFAULT_LINEAR_ALGEBRA_SHEET_URL
    discrete_maths_pdf_url: str = DEFAULT_DISCRETE_MATHS_PDF_URL
    study_identity: str = DEFAULT_STUDY_IDENTITY

    def __post_init__(self) -> None:
        if not self.linear_algebra_sheet_url.strip():
            raise ValueError("linear_algebra_sheet_url must not be empty")
        if not self.discrete_maths_pdf_url.strip():
            raise ValueError("discrete_maths_pdf_url must not be empty")
        if not self.study_identity.strip():
            raise ValueError("study_identity must not be empty")

    @classmethod
    def from_env(
        cls,
        *,
        linear_algebra_sheet_url: str | None = None,
        discrete_maths_pdf_url: str | None = None,
        study_identity: str | None = None,
    ) -> CoursesConfig:
        """Resolve configuration from explicit values, env vars, then defaults."""
        sheet_url = (
            linear_algebra_sheet_url
            if linear_algebra_sheet_url is not None
            else os.environ.get(
                LINEAR_ALGEBRA_SHEET_URL_ENV_VAR,
                DEFAULT_LINEAR_ALGEBRA_SHEET_URL,
            )
        )
        pdf_url = (
            discrete_maths_pdf_url
            if discrete_maths_pdf_url is not None
            else os.environ.get(
                DISCRETE_MATHS_PDF_URL_ENV_VAR,
                DEFAULT_DISCRETE_MATHS_PDF_URL,
            )
        )
        identity = (
            study_identity
            if study_identity is not None
            else os.environ.get(STUDY_IDENTITY_ENV_VAR, DEFAULT_STUDY_IDENTITY)
        )
        return cls(
            linear_algebra_sheet_url=sheet_url,
            discrete_maths_pdf_url=pdf_url,
            study_identity=identity,
        )
