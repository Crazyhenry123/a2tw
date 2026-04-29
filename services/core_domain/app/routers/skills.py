"""Skill CRUD, approval, and marketplace routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.skill_frontmatter import FrontmatterError, parse_frontmatter

from app.dependencies import get_current_user, get_session, require_admin
from app.schemas.skills import (
    FrontmatterValidateRequest,
    FrontmatterValidateResponse,
    SkillApprovalAction,
    SkillCreate,
    SkillListResponse,
    SkillResponse,
    SkillUpdate,
)
from app.services.skill_service import SkillService

router = APIRouter(prefix="/skills", tags=["skills"])


def _apply_skill_md(body_dict: dict) -> dict:
    """If the request carries ``skill_md``, parse it and merge the
    validated frontmatter into the definition + description fields.

    Raises HTTPException(422) on parse failure so the UI shows the
    exact error from the runtime parser (e.g. "Frontmatter description
    too short (12 chars)"). This is the ONE place SKILL.md is
    validated before hitting the DB — keep the surface tiny.
    """
    skill_md = body_dict.pop("skill_md", None)
    if not skill_md:
        return body_dict

    try:
        fm = parse_frontmatter(skill_md)
    except FrontmatterError as e:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_frontmatter",
                "message": str(e),
                "hint": (
                    "SKILL.md must start with '---', contain name: + "
                    "description: fields (description >= 20 chars), "
                    "then '---', then the body."
                ),
            },
        )

    # Merge parsed frontmatter into the fields the service writes.
    definition = dict(body_dict.get("definition") or {})
    definition["skill_md"] = skill_md
    definition["frontmatter_name"] = fm.name
    definition["frontmatter_description"] = fm.description
    # Keep the raw body available so the package builder can emit
    # exactly what the author saw in the preview pane.
    definition["prompt_template"] = fm.body
    body_dict["definition"] = definition

    # Mirror the frontmatter description onto the skill row's
    # ``description`` column so search / listing UIs pick it up.
    # Only if the caller didn't provide one explicitly (explicit
    # wins).
    if not body_dict.get("description"):
        body_dict["description"] = fm.description

    return body_dict


@router.post("/validate-frontmatter", response_model=FrontmatterValidateResponse)
async def validate_frontmatter(body: FrontmatterValidateRequest):
    """Pure validator — no DB side effect. The authoring UI calls
    this as the user types (debounced) to render live error hints
    below the editor."""
    try:
        fm = parse_frontmatter(body.skill_md)
    except FrontmatterError as e:
        return FrontmatterValidateResponse(ok=False, error=str(e))
    preview = fm.body[:500]
    if len(fm.body) > 500:
        preview += "…"
    return FrontmatterValidateResponse(
        ok=True,
        name=fm.name,
        description=fm.description,
        body_preview=preview,
    )


@router.post("", status_code=201, response_model=SkillResponse)
async def create_skill(
    body: SkillCreate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = SkillService(session)
    payload = _apply_skill_md(body.model_dump())
    return await svc.create_skill(user["id"], payload)


@router.get("", response_model=SkillListResponse)
async def list_skills(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = SkillService(session)
    items, total = await svc.list_skills(user["id"], offset=offset, limit=limit)
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.get("/marketplace", response_model=SkillListResponse)
async def search_marketplace(
    category: str | None = None,
    role_type: str | None = None,
    source: str | None = None,
    query: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = SkillService(session)
    items, total = await svc.search_marketplace(
        department=user.get("department"),
        category=category,
        role_type=role_type,
        source=source,
        query=query,
        offset=offset,
        limit=limit,
    )
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.get("/{skill_id}", response_model=SkillResponse)
async def get_skill(
    skill_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = SkillService(session)
    skill = await svc.get_skill(skill_id)
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    return skill


@router.patch("/{skill_id}", response_model=SkillResponse)
async def update_skill(
    skill_id: str,
    body: SkillUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = SkillService(session)
    payload = _apply_skill_md(body.model_dump(exclude_none=True))
    updated = await svc.update_skill(skill_id, user["id"], payload)
    if not updated:
        raise HTTPException(status_code=404, detail="Skill not found")
    return updated


@router.post("/{skill_id}/submit", response_model=SkillResponse)
async def submit_for_approval(
    skill_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = SkillService(session)
    result = await svc.submit_for_approval(skill_id, user["id"])
    if not result:
        raise HTTPException(status_code=404, detail="Skill not found")
    return result


@router.post("/{skill_id}/approve", response_model=SkillResponse)
async def approve_skill(
    skill_id: str,
    body: SkillApprovalAction | None = None,
    session: AsyncSession = Depends(get_session),
    admin: dict = Depends(require_admin),
):
    svc = SkillService(session)

    # Re-parse the stored SKILL.md (if any) before approval — a skill
    # that passed validation at create-time can drift in DB if someone
    # PATCHed the raw ``definition`` JSON. Approving broken frontmatter
    # would propagate downstream to every package that picks up this
    # skill, so gate here.
    definition = await svc.get_current_definition(skill_id)
    if definition:
        stored_md = definition.get("skill_md")
        if stored_md:
            try:
                parse_frontmatter(stored_md)
            except FrontmatterError as e:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "error": "invalid_frontmatter",
                        "message": (
                            f"Cannot approve — stored SKILL.md fails "
                            f"validation: {e}"
                        ),
                        "hint": (
                            "Ask the skill owner to re-open the "
                            "skill in the authoring UI and save it "
                            "through the frontmatter-validated flow."
                        ),
                    },
                )

    comment = body.comment if body else None
    result = await svc.approve_skill(skill_id, admin["id"], comment)
    if not result:
        raise HTTPException(status_code=404, detail="Skill not found")
    return result


@router.post("/{skill_id}/reject", response_model=SkillResponse)
async def reject_skill(
    skill_id: str,
    body: SkillApprovalAction,
    session: AsyncSession = Depends(get_session),
    admin: dict = Depends(require_admin),
):
    svc = SkillService(session)
    result = await svc.reject_skill(skill_id, admin["id"], body.comment)
    if not result:
        raise HTTPException(status_code=404, detail="Skill not found")
    return result
