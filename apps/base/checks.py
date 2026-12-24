import ast
from pathlib import Path

from django.apps import apps
from django.core.checks import Error, register

# The only files that may write to the database. Tests and migrations may too.
WRITERS = {"services", "managers", "tests", "migrations"}

WRITE_METHODS = {
    "save",
    "delete",
    "hard_delete",
    "bulk_create",
    "bulk_update",
    "get_or_create",
    "update_or_create",
}
# Other objects have these names too (a dict has update), so only on a queryset.
QUERYSET_WRITE_METHODS = {"create", "update", "restore"}


@register
def check_only_services_write(app_configs, **kwargs):
    """Stop the project from starting if code outside a service writes to the database.

    Django runs it on check, runserver, migrate and test. Views, admin, tasks, signals
    and models must call a service instead of save(), create(), update() or delete().
    """

    errors = []
    for app_config in app_configs or apps.get_app_configs():
        if not app_config.name.startswith("apps."):
            continue

        folder = Path(app_config.path)
        for path in sorted(folder.rglob("*.py")):
            names = path.relative_to(folder).with_suffix("").parts
            # The soft delete of BaseModel is the one write a model may hold.
            is_base_model = app_config.name == "apps.base" and names == ("models",)
            if is_base_model or WRITERS.intersection(names):
                continue

            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call) or not isinstance(
                    node.func, ast.Attribute
                ):
                    continue

                method, target = node.func.attr, ast.unparse(node.func.value)
                is_queryset = "objects" in target or "queryset" in target
                if method in WRITE_METHODS or (
                    is_queryset and method in QUERYSET_WRITE_METHODS
                ):
                    errors.append(
                        Error(
                            f"{path}:{node.lineno} calls {method}() outside a service.",
                            hint="Move it to a method in services.py and call that.",
                            id="base.E001",
                        )
                    )
    return errors
