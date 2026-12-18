import ast
from pathlib import Path


def test_cli_logs_when_said_has_no_interactive_menu() -> None:
    """The CLI reports recognized appliance types without a menu."""
    cli_path = Path(__file__).parents[1] / "cli.py"
    cli = ast.parse(cli_path.read_text())
    start = next(
        node
        for node in cli.body
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "start"
    )
    messages: list[object] = []
    for node in ast.walk(start):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "LOGGER"
            and node.func.attr == "error"
            and node.args
        ):
            arg = node.args[0]
            if isinstance(arg, ast.Constant):
                messages.append(arg.value)

    assert "No interactive menu for appliance %s" in messages
