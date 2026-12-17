"""Local inference receives text only. The compiler gets a fresh container."""

import json
import re

from app.isolation import MAX_BYTES, IsolationError, reconcile, supervised


def prompt(snapshot):
    profile = snapshot["employee"]
    task = snapshot["task"]
    plan = snapshot["runtime"] == "local-plan"
    instruction = (
        "Write three numbered steps for engineers to implement "
        "the requested React component in sequence. "
        "Each step must improve the same component. "
        "One short sentence per line. No code."
        if plan
        else "Write one complete standalone React TypeScript component. "
        "Use explicit prop types, JSX, default export and only React. "
        "No external dependencies or explanation."
    )
    if plan and snapshot.get("manifest"):
        instruction = (
            "Write three numbered steps for engineers to implement the task "
            "in this project. Name relevant files. One sentence per step. No code."
        )
    context = {
        "Project paths": snapshot.get("manifest", ""),
        "Role": profile["role"],
        "Style": profile["personality"][:200],
        "Instructions": profile["instructions"][:600],
        "Project": snapshot["project"][:350],
        "Prior work": snapshot.get("base", "")[:4000],
        "Task": task["title"],
        "Description": task["description"][:1200],
        "Acceptance": "; ".join(task["acceptance_criteria"])[:1200],
        "Retry": snapshot.get("retry_hint", ""),
        "Review feedback": snapshot.get("feedback", "")[:600],
    }
    body = "\n".join(f"{k}: {v}" for k, v in context.items() if v).replace("<|", "< |")
    prefix = "1. " if plan else "```tsx\n"
    return (
        f"<|im_start|>system\n{instruction}<|im_end|>\n"
        f"<|im_start|>user\n{body}<|im_end|>\n<|im_start|>assistant\n{prefix}"
    ).encode()


def extract(raw, plan):
    try:
        text = raw.decode().strip().removesuffix("[end of text]").strip()
    except UnicodeError:
        raise IsolationError("local_check") from None
    if "\x00" in text or not text:
        raise IsolationError("local_check")
    if plan:
        steps = []
        for line in text.splitlines():
            match = re.match(r"^\s*(?:\d+[.)]|[-*])\s+(.+)", line)
            if not match and steps:
                continue
            step = (match[1] if match else line).strip()
            if not 5 <= len(step) <= 400 or step in steps:
                raise IsolationError("local_check")
            steps.append(step)
        if not 2 <= len(steps) <= 5:
            raise IsolationError("local_check")
        result = json.dumps(steps, indent=2, ensure_ascii=False).encode()
    else:
        text = re.sub(r"^```(?:tsx|typescript|jsx)?\s*", "", text)
        result = (text.split("```")[0].strip() + "\n").encode()
    if len(result) > MAX_BYTES:
        raise IsolationError("local_check")
    return result


def generate(eid, owner, snapshot, pulse, record):
    if snapshot["runtime"] == "local-project":
        return project_run(eid, owner, snapshot, pulse, record)
    raw = supervised(eid, owner, pulse, stage="generate", payload=prompt(snapshot))
    if not reconcile(eid, owner):
        raise IsolationError("docker_error")
    plan = snapshot["runtime"] == "local-plan"
    output = extract(raw, plan)
    if plan:
        if not record(
            (
                "plan.checked",
                "Plan structure passed. Review assignments before creating tasks.",
            )
        ):
            raise IsolationError("worker_lost")
        return output
    if not record(
        (
            "check.started",
            "Running strict TypeScript and JSX checks in a fresh container.",
        )
    ):
        raise IsolationError("worker_lost")
    checked = supervised(eid, owner, pulse, stage="check", payload=output)
    if checked.strip() != b"PASS":
        match = re.fullmatch(rb"FAIL (\d{1,6}) (\d{1,6})", checked.strip())
        code = match[1].decode() if match else "0"
        record(
            (
                "check.failed",
                f"TypeScript TS{code}. Check types and props."
                if code != "0"
                else "Expected an exported JSX component using React only.",
            )
        )
        raise IsolationError("local_check")
    if not record(
        (
            "check.passed",
            "Strict TypeScript and JSX checks passed. Source was never executed.",
        )
    ):
        raise IsolationError("worker_lost")
    return output


def file_prompt(snapshot, path, outputs):
    copy = snapshot["copy"]
    profile = snapshot["employee"]
    task = snapshot["task"]
    context = copy["context"] | copy["before"] | outputs
    related = "\n".join(
        f"{p}: {code[:300]}" for p, code in context.items() if p != path
    )
    material = {
        "Project": snapshot["project"][:250],
        "Role": profile["role"],
        "Instructions": profile["instructions"][:350],
        "Project tree": ", ".join(dict.fromkeys(copy["targets"] + copy["tree"]))[:450],
        "Related": related[:1050],
        "Task": task["title"] + " " + task["description"][:650],
        "Checks": "; ".join(task["acceptance_criteria"])[:450],
        "Feedback": snapshot.get("feedback", "")[:350],
        "Retry": snapshot.get("retry_hint", ""),
        "File to write": path,
        "Current content": copy["before"].get(path, "New file"),
        "Output": f"Write ONLY {path}. No filename comments or related files.",
    }
    data = "\n".join(f"{key}: {v}" for key, v in material.items() if v).replace(
        "<|", "< |"
    )
    ext = path.rsplit(".", 1)[-1].lower()
    lang = {
        "py": "python",
        "ts": "typescript",
        "js": "javascript",
        "md": "markdown",
    }.get(ext, ext)
    return (
        f"<|im_start|>system\nReturn only the full updated {lang} file. "
        "Keep unrelated code intact. No other files or explanations.<|im_end|>\n"
        f"<|im_start|>user\n{data}<|im_end|>\n<|im_start|>assistant\n```{lang}\n"
    ).encode()


def separate_file(raw, path, targets):
    """Select an explicitly labelled block, or accept a single unlabelled file."""
    raw = re.sub(rb"^\s*```[a-zA-Z0-9]*\s*\n", b"", raw)
    text = extract(raw, False).decode()
    names = "|".join(re.escape(p) for p in targets)
    blocks = re.split(rf"(?m)^(?:#|//) +({names})[ \t]*\r?$", text)
    if len(blocks) > 1:
        pieces = [blocks[i + 1] for i in range(1, len(blocks), 2) if blocks[i] == path]
        if len(pieces) != 1 or blocks[0].strip():
            raise IsolationError("local_check")
        text = pieces[0].strip() + "\n"
    if not text.strip():
        raise IsolationError("local_check")
    return text


def project_run(eid, owner, snapshot, pulse, record):
    from app.project_files import validate

    copy = snapshot["copy"]
    outputs = {}

    def stage(name, data):
        try:
            value = supervised(eid, owner, pulse, stage=name, payload=data)
        except IsolationError as exc:
            if name != "generate" and str(exc) == "runtime_error":
                raise IsolationError("local_check") from None
            raise
        if not reconcile(eid, owner):
            raise IsolationError("docker_error")
        return value

    for path in copy["targets"]:
        if not record(("file.started", "Generating " + path)):
            raise IsolationError("worker_lost")
        raw = stage("generate", file_prompt(snapshot, path, outputs))
        code = separate_file(raw, path, copy["targets"])
        if code != copy["before"].get(path):
            outputs[path] = code
    try:
        validate(outputs)
    except ValueError:
        raise IsolationError("local_check") from None
    payload = json.dumps(outputs, ensure_ascii=False).encode()
    if len(payload) > 131072:
        raise IsolationError("local_check")
    py = [v for p, v in outputs.items() if p.lower().endswith(".py")]
    if py and stage("python", json.dumps(py).encode()).strip() != b"PASS":
        raise IsolationError("local_check")
    if stage("syntax", payload).strip() != b"PASS":
        raise IsolationError("local_check")
    if not record(
        (
            "project.checked",
            "Checked files. JS, TS, JSON and Python parsed. No scripts ran.",
        )
    ):
        raise IsolationError("worker_lost")
    return payload
