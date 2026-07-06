from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from auth.dependencies import get_current_user
from config.templates import templates
from services.schedule_overview import ScheduleOverviewService
from views.zfs_replication import replication_service


router = APIRouter(tags=["schedules"], dependencies=[
                   Depends(get_current_user)])


@router.get("/", response_class=HTMLResponse)
async def schedules_index(request: Request) -> HTMLResponse:
    """Display a consolidated read-only overview of scheduled activities."""
    overview = ScheduleOverviewService().get_overview(
        replication_jobs=replication_service.list_replication_jobs()
    )

    return templates.TemplateResponse(
        "utils/schedules/index.jinja",
        {
            "request": request,
            "page_title": "Scheduling Overview",
            **overview,
        },
    )
