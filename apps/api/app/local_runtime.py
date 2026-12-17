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
    context = {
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
