"""Review a single-file edit without granting the web server filesystem write access."""

import difflib
import hashlib
import re

from pydantic import BaseModel, Field

from app.agent import complete, source_for
from app.models import EditRequest, Proposal
from app.repository import SECRET, SourceError, allowed, snapshot


def fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest()


def safe_target(path):
    if not allowed(path) or any(
        re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)", p.split(".")[0], re.I)
        for p in path.split("/")
    ):
        raise SourceError("This path is not editable.", 422)


def diff(path: str, before: str, after: str) -> str:
    safe_target(path)
    if not after.strip() or "\0" in after or SECRET.search(after):
        raise SourceError("Empty, binary or potentially sensitive edits are excluded.", 422)
    if before == after:
        raise SourceError("Make a change before previewing the patch.", 422)
    if len(after.encode()) > 80000 or len(after.splitlines()) > 4000:
        raise SourceError("The proposed edit is too large.", 413)
    delta = difflib.unified_diff(
        before.splitlines(True), after.splitlines(True), fromfile="a/" + path, tofile="b/" + path
    )
    return "".join(
        line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in delta
    )


class Replacement(BaseModel):
    original: str = Field(min_length=1, max_length=8000)
    replacement: str = Field(max_length=12000)


async def propose(request: EditRequest):
    report = snapshot(request.snapshot_id).report
    before = source_for(request.snapshot_id, request.path)
    content = request.content
    if request.instruction:
        result, _ = await complete(
            "Propose one focused edit. Return original (a nonempty exact substring appearing "
            "once) and replacement (new substring). Preserve indentation. Do not add secrets.",
            {"task": request.instruction, "path": request.path, "source": before},
            Replacement,
            request.provider,
            accept=lambda edit: before.count(edit.original) == 1,
        )
        if not result:
            raise SourceError(
                "Could not match a unique model edit. Refine the task or edit manually.", 422
            )
        content = before.replace(result.original, result.replacement, 1)
    content = content.replace("\r\n", "\n")
    if re.search(r"[\x00-\x08\x0b-\x1f]", content):
        raise SourceError("Control characters are not allowed.", 422)
    return Proposal(
        repository=report.repository,
        revision=report.revision,
        path=request.path,
        before_sha256=fingerprint(before),
        content=content,
        diff=diff(request.path, before, content),
    )
