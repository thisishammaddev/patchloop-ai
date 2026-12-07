"""Parse and apply unified diffs produced by the Developer agent."""
import re


class PatchError(RuntimeError):
    pass


def extract_diff(text: str) -> str:
    """Return the unified diff inside model output, or an empty string."""
    if not text:
        return ""
    fenced = re.search(r"```(?:diff)?\n(.*?)```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else text
    lines = candidate.splitlines()
    start = next(
        (i for i, line in enumerate(lines) if line.startswith(("--- ", "+++ ", "diff --git"))),
        None,
    )
    if start is None:
        return ""
    return "\n".join(lines[start:])


def parse_full_file(text: str) -> tuple[str, str] | None:
    """Parse 'FILE: <path>' followed by a fenced code block with full file content."""
    if not text:
        return None
    match = re.search(r"FILE:\s*(\S+)\s*\n```[a-zA-Z]*\n(.*?)```", text, re.DOTALL)
    if not match:
        return None
    path = match.group(1).strip().strip("`")
    content = match.group(2)
    if not path or not content.strip():
        return None
    return path, content if content.endswith("\n") else content + "\n"


def parse_patch(text: str) -> dict[str, list[dict]]:
    """Group hunks by target file path."""
    diff = extract_diff(text)
    files: dict[str, list[dict]] = {}
    current_file = None
    current_hunk = None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4:
                current_file = parts[3][2:] if parts[3].startswith("b/") else parts[3]
                files.setdefault(current_file, [])
            current_hunk = None
        elif line.startswith("+++ "):
            path = line[4:].strip()
            current_file = path[2:] if path.startswith("b/") else path
            files.setdefault(current_file, [])
            current_hunk = None
        elif line.startswith("@@"):
            match = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            if current_file is None:
                continue
            if match:
                old_start = int(match.group(1))
            elif line.strip() == "@@":
                old_start = 1  # tolerate a bare @@ hunk header from the model
            else:
                continue
            current_hunk = {"old_start": old_start, "lines": []}
            files[current_file].append(current_hunk)
        elif current_hunk is not None and line[:1] in (" ", "+", "-"):
            current_hunk["lines"].append(line)
    return {path: hunks for path, hunks in files.items() if hunks}


def _hunk_old_lines(hunk: dict) -> list[str]:
    return [line[1:] for line in hunk["lines"] if line[:1] in (" ", "-")]


def _hunk_new_lines(hunk: dict) -> list[str]:
    return [line[1:] for line in hunk["lines"] if line[:1] in (" ", "+")]


def _norm(line: str) -> str:
    return line.strip()


def apply_hunks(content: str, hunks: list[dict]) -> str:
    """Apply hunks to file content. Raises PatchError when context does not match."""
    lines = content.splitlines()
    offset = 0
    for hunk in hunks:
        old = _hunk_old_lines(hunk)
        new = _hunk_new_lines(hunk)
        expected = max(hunk["old_start"] - 1 + offset, 0)
        position = None
        # Exact match near the expected position first.
        for candidate in [expected] + [expected + d for d in range(-25, 26) if d != 0]:
            if candidate < 0 or candidate + len(old) > len(lines):
                continue
            if lines[candidate:candidate + len(old)] == old:
                position = candidate
                break
        # Fuzzy match: ignore leading/trailing whitespace, search the whole file.
        if position is None and old:
            old_norm = [_norm(line) for line in old]
            best = None
            for candidate in range(0, len(lines) - len(old) + 1):
                if [_norm(line) for line in lines[candidate:candidate + len(old)]] == old_norm:
                    distance = abs(candidate - expected)
                    if best is None or distance < best[0]:
                        best = (distance, candidate)
            if best is not None:
                position = best[1]
                # Preserve the file's original indentation for context lines.
                fixed = []
                old_idx = 0
                for line in hunk["lines"]:
                    if line[:1] == " ":
                        fixed.append(lines[position + old_idx])
                        old_idx += 1
                    elif line[:1] == "-":
                        old_idx += 1
                    elif line[:1] == "+":
                        fixed.append(line[1:])
                new = fixed
        if position is None:
            raise PatchError("Patch context does not match the current file content.")
        lines[position:position + len(old)] = new
        offset += len(new) - len(old)
    result = "\n".join(lines)
    if content.endswith("\n") and not result.endswith("\n"):
        result += "\n"
    return result
