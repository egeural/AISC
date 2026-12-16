"""Deterministic, side-effect-free steps. All input strings remain inert data."""


def steps(snapshot: dict) -> tuple[tuple[str, str], ...]:
    count = len(snapshot["task"]["acceptance_criteria"])
    return (
        ("execution.started", "Fake runtime started. No AI provider is connected."),
        ("simulation.input", f"Loaded the assignment and {count} acceptance checks."),
        (
            "simulation.progress",
            "Simulated work in progress. No files or commands used.",
        ),
        ("execution.succeeded", "Simulation complete. Acceptance checks were not run."),
    )
