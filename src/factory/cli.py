import typer

from factory.doctor import run_checks
from factory.logging import setup_logging
from factory.settings import get_settings

app = typer.Typer(help="YouTube AI Factory", no_args_is_help=True)


@app.callback()
def main() -> None:
    s = get_settings()
    setup_logging(s.log_file, s.secret_values)


@app.command()
def doctor() -> None:
    """Muhit va sozlamalarni tekshiradi (qiymatlarni ko'rsatmaydi)."""
    checks = run_checks(get_settings())
    failed = False
    for c in checks:
        if c.ok:
            mark = "\033[32m✔\033[0m"
        elif c.required:
            mark = "\033[31m✘\033[0m"
        else:
            mark = "\033[33m!\033[0m"
        typer.echo(f" {mark} {c.name}" + (f"  ({c.detail})" if c.detail else ""))
        failed |= (not c.ok) and c.required
    raise typer.Exit(1 if failed else 0)
