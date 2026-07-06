from dataclasses import dataclass
from typing import Any

from fastapi.templating import Jinja2Templates
from config.settings import BASE_DIR, settings
from services.theme import get_theme_css_path, get_active_theme
from services.corner_style import get_active_corner_style, get_corner_styles_css_version


@dataclass
class Tab:
    id: str
    label: str
    url: str


class WebZFSJinja2Templates(Jinja2Templates):
    """Support both TemplateResponse call styles used across WebZFS."""

    def TemplateResponse(self, *args: Any, **kwargs: Any) -> Any:
        if args and isinstance(args[0], str):
            name = args[0]
            context = args[1] if len(args) > 1 else kwargs.pop("context", None)
            if context is None:
                context = {}

            request = context.get("request")
            if request is None:
                raise ValueError(
                    "TemplateResponse context must include request")

            return super().TemplateResponse(request, name, context, *args[2:], **kwargs)

        if (
            not args
            and "request" not in kwargs
            and isinstance(kwargs.get("name"), str)
            and "context" in kwargs
        ):
            name = kwargs.pop("name")
            context = kwargs.pop("context") or {}
            request = context.get("request")
            if request is None:
                raise ValueError(
                    "TemplateResponse context must include request")

            return super().TemplateResponse(request, name, context, **kwargs)

        return super().TemplateResponse(*args, **kwargs)


# Hardcoded navigation tabs - all tabs are now always visible
NAV_TABS = [
    Tab(id="dashboard", label="Dashboard", url="/"),
    Tab(id="zfs_pools", label="Pools", url="/zfs/pools/"),
    Tab(id="zfs_datasets", label="Datasets", url="/zfs/datasets/"),
    Tab(id="zfs_snapshots", label="Snapshots", url="/zfs/snapshots/"),
    Tab(id="zfs_replication", label="Replication", url="/zfs/replication/"),
    Tab(id="zfs_observability", label="Observability", url="/zfs/observability/"),
    Tab(id="utils", label="Utilities", url="/utils/"),
    Tab(id="fleet", label="Fleet View", url="/fleet/"),
]

templates = WebZFSJinja2Templates(BASE_DIR / "templates")
templates.env.globals["settings"] = settings
templates.env.globals["NAV_TABS"] = NAV_TABS
templates.env.globals["get_theme_css_path"] = get_theme_css_path
templates.env.globals["get_active_theme"] = get_active_theme
templates.env.globals["get_active_corner_style"] = get_active_corner_style
templates.env.globals["get_corner_styles_css_version"] = get_corner_styles_css_version
