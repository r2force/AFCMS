from pathlib import Path
from typing import Literal

from pydantic import BaseModel


class Diagnostic(BaseModel):
    code: str
    severity: Literal["error", "warning"] = "error"
    file: str | None = None
    line: int | None = None
    message: str
    hint: str | None = None
    details: dict | None = None


class ProjectError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        file: Path | str | None = None,
        line: int | None = None,
        hint: str | None = None,
    ):
        super().__init__(message)
        self.diagnostic = Diagnostic(
            code=code,
            message=message,
            file=str(file) if file is not None else None,
            line=line,
            hint=hint,
        )
        self.diagnostics = [self.diagnostic]


class CheckError(ProjectError):
    def __init__(self, diagnostics: list[Diagnostic]):
        self.diagnostics = diagnostics
        self.diagnostic = next(item for item in diagnostics if item.severity == "error")
        Exception.__init__(self, self.diagnostic.message)


def apply_levels(diagnostics: list[Diagnostic], levels: dict) -> list[Diagnostic]:
    result = [
        item.model_copy(update={"severity": levels.get(item.code, item.severity)})
        for item in diagnostics
        if levels.get(item.code) != "off"
    ]
    if any(item.severity == "error" for item in result):
        raise CheckError(result)
    return result
