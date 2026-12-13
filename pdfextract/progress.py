"""Terminal progress shared by both extraction workflows."""

from contextlib import contextmanager
import logging
from time import monotonic

from rich.console import Console
from rich.progress import BarColumn, Progress, ProgressColumn, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.progress_bar import ProgressBar
from rich.table import Table
from rich.text import Text


console = Console(stderr=True, highlight=False)


@contextmanager
def processor_notices(debug: bool):
    """Show the Transformers default-change advisory only in debug mode."""
    def keep_record(record):
        return not record.getMessage().startswith("Using a slow image processor as `use_fast` is unset")

    loggers = [] if debug else [
        logging.getLogger("transformers.models.auto.image_processing_auto"),
        logging.getLogger("transformers.processing_utils"),
    ]
    for logger in loggers:
        logger.addFilter(keep_record)
    try:
        yield
    finally:
        for logger in loggers:
            logger.removeFilter(keep_record)


def log_progress(step: str, message: str) -> None:
    line = Text()
    line.append(f"{step.upper():>7}  ", style="bold green" if step == "done" else "bold cyan")
    line.append(message)
    console.print(line, soft_wrap=True)


class LastUpdateColumn(ProgressColumn):
    def render(self, task):
        detail = task.fields["detail"]
        age = int(monotonic() - task.fields["updated"])
        if age >= 5:
            detail = f"{detail} · {age}s ago" if detail else f"waiting for first result · {age}s"
        return Text(detail, style="dim")


@contextmanager
def activity(title: str, total: int | None = None, unit: str = ""):
    """Show a live stage in a terminal or occasional plain milestones in a log."""
    started = monotonic()
    interactive = console.is_terminal and not console.is_dumb_terminal
    columns = [SpinnerColumn(spinner_name="line"), TextColumn("{task.description}", style="bold cyan", markup=False)]
    if total is not None:
        columns.extend([BarColumn(bar_width=None), TextColumn("{task.completed:.0f}/{task.total:.0f} " + unit)])
    columns.append(TimeElapsedColumn())
    if total is not None:
        columns.append(LastUpdateColumn())
    progress = Progress(*columns, console=console, transient=True, refresh_per_second=4, disable=not interactive)
    task = progress.add_task(title, total=total, detail="", updated=started)
    completed = 0
    last_logged = started
    if not interactive:
        log_progress("stage", title + (f" ({total} {unit})" if total is not None else ""))

    def advance(count: int = 1, detail: str = ""):
        nonlocal completed, last_logged
        completed += count
        now = monotonic()
        progress.update(task, advance=count, detail=detail, updated=now)
        if not interactive and completed != total and (completed == 1 or now - last_logged >= 10):
            log_progress("progress", f"{title} · {completed}/{total} {unit} · {detail}".rstrip(" ·"))
            last_logged = now

    try:
        with progress:
            yield advance
    except BaseException:
        log_progress("stopped", f"{title} · {monotonic() - started:.1f}s")
        raise
    elapsed = monotonic() - started
    if interactive and total is not None and total > 0:
        row = Table.grid(padding=(0, 1))
        row.add_row(
            Text(title, style="bold cyan"), ProgressBar(total=total, completed=completed, width=16),
            Text(f"{completed}/{total} {unit} · {elapsed:.1f}s"),
        )
        console.print(row)
    elif total is not None or elapsed >= 2:
        count_text = f" · {completed}/{total} {unit}" if total is not None else ""
        log_progress("stage", f"{title}{count_text} · {elapsed:.1f}s")
