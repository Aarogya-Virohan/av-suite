"""
Module: exercises.py
Purpose: Exercise management API endpoints define karna
Yeh module exercise CRUD operations ke endpoints provide karta hai.
REST API endpoints jo exercise data ko manage aur serve karte hain.

API Endpoints:
- GET /api/v1/exercises - List exercises with filtering aur pagination
- POST /api/v1/exercises - Create new exercise (admin only)
- GET /api/v1/exercises/{id} - Get specific exercise details

Authorization:
- GET endpoints: All authenticated users (therapists, admins, front desk)
- POST endpoint: Admin users only
- Clinic + Global exercises: Clinic-specific aur global exercises visible

Features:
- Advanced filtering: Body part, free/paid, search
- Multi-clinic support: Clinic-specific aur global exercises
- Pagination support: Large exercise libraries handle
"""

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, List
import uuid
import logging
from app.enums.user import UserRole

from app.core.database import get_db
from app.core.dependencies import require_capability
from app.enums.permission import CapabilityScope
from app.schemas.exercise import (
    ExerciseCategoryRef,
    ExerciseCreate,
    ExerciseImages,
    ExercisePhotoInfo,
    ExerciseRead,
    ExerciseUpdate,
)
from app.schemas.envelope import ResponseEnvelope, MetaPagination
from app.schemas.common import PaginationParams
from app.dependencies.pagination import get_pagination_params
from app.services import exercise_category_service, exercise_images, exercise_photos, exercise_service

logger = logging.getLogger(__name__)

# APIRouter instance jo exercise endpoints organize karta hai
# Prefix: /api/v1/exercises (main router mein define hota hai)
router = APIRouter()


@router.get("", response_model=ResponseEnvelope[List[ExerciseRead]], tags=["Exercises"])
async def list_exercises(
    request: Request,
    body_part: Optional[str] = Query(None, description="Filter by body part"),
    is_free: Optional[bool] = Query(None, description="Filter by free/paid status"),
    search: Optional[str] = Query(None, description="Search in exercise title"),
    category: Optional[List[str]] = Query(
        None,
        description=(
            "Category ids from GET /exercises/categories (repeat the parameter "
            "or separate with commas). Inside one group any value matches; "
            "across groups every group must match."
        ),
    ),
    pagination: PaginationParams = Depends(get_pagination_params),
    db: AsyncSession = Depends(get_db),
    _: CapabilityScope = Depends(require_capability("exercises.view")),
):
    """
    Endpoint ka purpose: Exercises list karna advanced filtering aur pagination ke saath
    Yeh endpoint exercise listing handle karta hai jismein:
    1. Clinic-specific + global exercises fetch karte hain
    2. Multiple filters apply karte hain (body_part, is_free, search)
    3. Pagination apply karte hain
    4. Metadata ke saath results return karte hain
    
    HTTP Method: GET
    URL: /api/v1/exercises
    Status Code: 200 OK
    
    Query Parameters:
    - body_part (str, optional): Filter exercises by body part (e.g., "Shoulder", "Knee")
    - is_free (bool, optional): Filter by pricing (true = free, false = paid)
    - search (str, optional): Search in exercise title (case-insensitive substring)
    - page (int, default: 1): Page number for pagination
    - page_size (int, default: 10): Results per page (max: 100)
    
    Request Headers:
    Authorization: Bearer {jwt_token}
    
    Response (ResponseEnvelope[List[ExerciseRead]]):
    {
        "status": "success",
        "data": [
            {
                "id": "uuid",
                "clinic_id": "uuid or null",
                "title": "Shoulder Rotation",
                "description": "Detailed description",
                "body_part": "Shoulder",
                "is_free": true,
                "video_url": "https://cdn.example.com/exercise.mp4",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z"
            },
            ...
        ],
        "meta": {
            "total": 23,
            "page": 1,
            "page_size": 10
        }
    }
    
    Error Responses:
    - 401 UNAUTHORIZED: Missing or invalid JWT token
    - 400 BAD REQUEST: Invalid filter parameters or pagination
    - 500 INTERNAL_SERVER_ERROR: Database error
    
    Security:
    - JWT token required: All requests authenticated hone chahiye
    - Clinic isolation: Clinic-specific exercises visible + global exercises
    - No role restriction: All authenticated users can list
    
    Filtering Examples:
    - Body part filtering: GET /exercises?body_part=Shoulder
    - Free exercises only: GET /exercises?is_free=true
    - Search: GET /exercises?search=rotation
    - Combined: GET /exercises?body_part=Shoulder&is_free=true&search=rotation
    
    Pagination:
    - Server-side pagination: Large exercise libraries efficiently handle
    - Total count: Frontend pagination UI ke liye
    - Page size limit: DOS attack prevention
    
    Global Exercises:
    - clinic_id = null hote hain
    - Sab clinics ke users ko visible
    - Shared resource across platform
    
    Usage Example:
    curl -X GET "http://localhost:8000/api/v1/exercises?body_part=Shoulder&is_free=true&page=1" \\
      -H "Authorization: Bearer eyJhbGc..."
    """

    logger.info(
        f"List exercises - filters: body_part={body_part}, is_free={is_free}, search={search}"
    )

    try:
        # request.state se clinic_id extract karte hain
        # JWT token decode se clinic_id set hota hai middleware mein
        clinic_id = request.state.clinic_id
        logger.debug(f"Fetching exercises for clinic: {clinic_id}")
        try:
            category_conditions = await exercise_category_service.filter_conditions(
                db, exercise_category_service.parse_ids(category)
            )
        except exercise_category_service.CategoryError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
        # Service layer ko call karte hain
        # Exercises list aur total count return hota hai with filters applied
        exercises, total = await exercise_service.get_exercises(
            db, clinic_id, pagination, body_part, is_free, search, category_conditions
        )

        # Pagination metadata prepare karte hain
        # Frontend pagination UI ke liye total aur current page info
        meta = MetaPagination(
            total=total, page=pagination.page, page_size=pagination.page_size
        )

        logger.info(f"Retrieved {len(exercises)} exercises, total: {total}")
        return ResponseEnvelope(data=await _with_photos(db, clinic_id, exercises), meta=meta)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"List exercises error: {str(e)}")
        raise


@router.post(
    "",
    response_model=ResponseEnvelope[ExerciseRead],
    status_code=201,
    tags=["Exercises"],
)
async def create_exercise(
    request: Request,
    exercise_in: ExerciseCreate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_capability("exercises.create")),
):
    """
    Endpoint ka purpose: New exercise create karna clinic mein (admin only)
    Yeh endpoint exercise creation handle karta hai.
    
    HTTP Method: POST
    URL: /api/v1/exercises
    Status Code: 201 CREATED (new exercise created)
    
    Request Body (ExerciseCreate):
    {
        "title": "Shoulder Rotation",                      # Required
        "description": "Step by step instructions...",     # Optional
        "body_part": "Shoulder",                          # Optional
        "is_free": true,                                   # Optional (default: false)
        "video_url": "https://cdn.example.com/video.mp4"  # Optional
    }
    
    Request Headers:
    Authorization: Bearer {jwt_token}
    Content-Type: application/json
    
    Response (ResponseEnvelope[ExerciseRead]):
    {
        "status": "success",
        "data": {
            "id": "new-uuid",
            "clinic_id": "clinic-uuid",
            "title": "Shoulder Rotation",
            "description": "Step by step instructions...",
            "body_part": "Shoulder",
            "is_free": true,
            "video_url": "https://cdn.example.com/video.mp4",
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:00:00Z"
        }
    }
    
    Error Responses:
    - 401 UNAUTHORIZED: Missing or invalid JWT token
    - 403 FORBIDDEN: User role is not admin
    - 400 BAD REQUEST: Invalid request body or validation failure
    - 500 INTERNAL_SERVER_ERROR: Database error
    
    Security:
    - JWT token required: All requests authenticated
    - Admin only: Only admin role create kar sakte hain (no therapists, front desk)
    - Clinic isolation: Exercise automatically current clinic se associated
    - Input validation: Pydantic schema se strict validation
    
    Authorization:
    - Admin: Can create exercises
    - Physio: Cannot create (read-only access)
    - Patient: Cannot create (no access)
    
    Business Logic:
    1. Authorization check - admin role required
    2. Request data validation (Pydantic schema)
    3. Exercise database record create
    4. Created exercise return
    
    Video URL Recommendations:
    - Use CDN URLs (AWS S3, Azure Blob, Cloudinary)
    - Support multiple formats (mp4, webm, etc.)
    - Compression for fast loading
    
    Usage Example:
    curl -X POST http://localhost:8000/api/v1/exercises \\
      -H "Authorization: Bearer eyJhbGc..." \\
      -H "Content-Type: application/json" \\
      -d '{
        "title": "Shoulder Rotation",
        "description": "Rotate your shoulder in circular motion clockwise and counterclockwise.",
        "body_part": "Shoulder",
        "is_free": true,
        "video_url": "https://cdn.example.com/exercise-shoulder-rotation.mp4"
      }'
    """

    logger.info(f"Create exercise request - {exercise_in.title}")

    try:

        # request.state se clinic_id extract karte hain
        clinic_id = request.state.clinic_id
        logger.debug(f"Creating exercise in clinic: {clinic_id}")

        # Service layer ko call karte hain
        # New exercise database record create hota hai
        exercise_in.category_ids = await _checked_category_ids(db, exercise_in.category_ids)
        exercise = await exercise_service.create_exercise(db, clinic_id, exercise_in)

        logger.info(f"Exercise created successfully: {exercise.id}")
        return ResponseEnvelope(data=(await _with_photos(db, clinic_id, [exercise]))[0])

    except HTTPException:
        # Already handled exceptions ko re-raise karte hain
        raise
    except Exception as e:
        logger.error(f"Create exercise error: {str(e)}")
        raise


@router.get("/categories", tags=["Exercises"])
async def list_categories(
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: CapabilityScope = Depends(require_capability("exercises.view")),
):
    """
    Category groups for the library filter panel (EL-D-005), in panel order,
    each with its values and how many exercises the clinic can see (its own
    and global) carry each value. Counts do not change with the filters.
    Each group also has "tagged" (visible exercises with at least one of its
    values) and "total" (all visible exercises).
    """
    groups = await exercise_category_service.list_with_counts(db, request.state.clinic_id)
    return ResponseEnvelope(data=groups)


@router.get("/body-parts", tags=["Exercises"])
async def list_body_parts(
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: CapabilityScope = Depends(require_capability("exercises.view")),
):
    """
    Body parts of every exercise the clinic can see, head to toe, with how
    many exercises each has. The library builds its filter from this, so the
    list is complete however many exercises there are (not only one page).
    Exercises without a body part are counted under "Other".
    """
    from app.repositories.exercise import ExerciseRepository

    rows = await ExerciseRepository(db).list_body_parts(request.state.clinic_id)
    return ResponseEnvelope(data=[{"body_part": name, "count": count} for name, count in rows])


@router.get(
    "/by-condition",
    response_model=ResponseEnvelope[List[ExerciseRead]],
    tags=["Exercises"],
)
async def get_exercises_by_condition(
    request: Request,
    condition: str = Query(..., description="Condition name to filter by"),
    db: AsyncSession = Depends(get_db),
    _: CapabilityScope = Depends(require_capability("exercises.view")),
):
    """
    Endpoint to filter exercises by condition name.
    Maps known conditions to exercise titles, or searches title/description.
    """
    logger.info(f"Get exercises by condition: {condition}")
    try:
        clinic_id = request.state.clinic_id
        cond_clean = condition.strip().lower()

        condition_map = {
            "forward head posture": [
                "chin tucks",
                "cervical flexion isometrics (front press)",
                "cervical  extension isometrics  (back press)",
                " lateral flexion  isometric  – right side",
                "neck side-bend isometric (right)",  # same row, renamed (EL-D-017)
                "neck side stretch",
            ],
            "rounded shoulders": ["wall slides", "scapular squeezes", "wall push ups"],
            "pelvic tilt": ["bridging", "glute squeeze"],
            "scoliosis": ["cat cow stretch", "scapular squeezes"],
            "hip weakness": ["bridging", "glute squeeze"],
            "shoulder mobility": ["pendulum exercise", "wall slides"],
            "neck pain": ["chin tucks", "neck side stretch"],
        }

        from sqlalchemy import or_
        from sqlalchemy.future import select
        from app.models.exercise import Exercise

        query = select(Exercise).where(
            or_(
                Exercise.clinic_id == uuid.UUID(clinic_id), Exercise.clinic_id.is_(None)
            ),
            Exercise.rx_mode != "HIDDEN",  # EL-D-017
        )

        if cond_clean in condition_map:
            titles = condition_map[cond_clean]
            title_filters = [Exercise.title.ilike(f"%{t}%") for t in titles]
            query = query.where(or_(*title_filters))
        else:
            query = query.where(
                or_(
                    Exercise.title.ilike(f"%{condition}%"),
                    Exercise.description.ilike(f"%{condition}%"),
                )
            )

        result = await db.execute(query)
        exercises = result.scalars().all()
        return ResponseEnvelope(data=await _with_photos(db, clinic_id, exercises))
    except Exception as e:
        logger.error(f"Error fetching exercises by condition: {str(e)}")
        raise


@router.get("/{id}", response_model=ResponseEnvelope[ExerciseRead], tags=["Exercises"])
async def get_exercise(
    request: Request,
    id: str,
    db: AsyncSession = Depends(get_db),
    _: CapabilityScope = Depends(require_capability("exercises.view")),
):
    """
    Endpoint ka purpose: Specific exercise ke details fetch karna
    Yeh endpoint exercise details retrieve karta hai by ID.
    
    HTTP Method: GET
    URL: /api/v1/exercises/{id}
    Status Code: 200 OK (found)
    
    Path Parameters:
    - id (str): Exercise UUID
    
    Request Headers:
    Authorization: Bearer {jwt_token}
    
    Response (ResponseEnvelope[ExerciseRead]):
    {
        "status": "success",
        "data": {
            "id": "exercise-uuid",
            "clinic_id": "clinic-uuid or null",
            "title": "Shoulder Rotation",
            "description": "Detailed description",
            "body_part": "Shoulder",
            "is_free": true,
            "video_url": "https://cdn.example.com/exercise.mp4",
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:00:00Z"
        }
    }
    
    Error Responses:
    - 401 UNAUTHORIZED: Missing or invalid JWT token
    - 404 NOT_FOUND: Exercise not found or not accessible to user's clinic
    - 400 BAD REQUEST: Invalid exercise ID format
    - 500 INTERNAL_SERVER_ERROR: Database error
    
    Security:
    - JWT token required: All requests authenticated
    - Clinic + Global access: User's clinic exercises + global exercises visible
    - No role restriction: All authenticated users can view
    
    Accessible Exercises:
    - Clinic-specific exercises: clinic_id matches user's clinic
    - Global exercises: clinic_id = null (shared across all clinics)
    - Other clinics' exercises: Not accessible (404)
    
    Business Logic:
    1. Exercise fetch by ID
    2. Clinic verification (clinic-specific ya global)
    3. Exercise found = return data, Not found = 404
    
    Usage Example:
    curl -X GET http://localhost:8000/api/v1/exercises/12345678-1234-5678-1234-567812345678 \\
      -H "Authorization: Bearer eyJhbGc..."
    
    Use Cases:
    - Get exercise details for patient view
    - Fetch video URL for streaming
    - Load exercise instructions
    - Retrieve exercise metadata for prescriptions
    """

    logger.info(f"Get exercise request - id: {id}")

    try:
        # request.state se clinic_id extract karte hain
        clinic_id = request.state.clinic_id
        logger.debug(f"Fetching exercise {id} for clinic {clinic_id}")

        # Service layer ko call karte hain
        # Exercise fetch hota hai by ID aur clinic check
        # Clinic-specific + global exercises accessible
        exercise = await exercise_service.get_exercise_by_id(db, clinic_id, id)

        # Exercise not found - 404 error return
        if not exercise:
            logger.warning(f"Exercise not found: {id} for clinic {clinic_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Exercise not found or not in caller's clinic",
            )

        logger.info(f"Exercise found: {exercise.id}")
        return ResponseEnvelope(data=(await _with_photos(db, clinic_id, [exercise]))[0])

    except HTTPException:
        # Already handled exceptions ko re-raise karte hain
        raise
    except Exception as e:
        logger.error(f"Get exercise error: {str(e)}")
        raise


GLOBAL_READ_ONLY = "This exercise is part of the AV library and cannot be changed by a clinic."


@router.put("/{id}", response_model=ResponseEnvelope[ExerciseRead], tags=["Exercises"])
async def update_exercise(
    request: Request,
    id: str,
    exercise_in: ExerciseUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_capability("exercises.edit")),
):
    """Update an existing exercise."""

    clinic_id = request.state.clinic_id
    if exercise_in.category_ids is not None:
        exercise_in.category_ids = await _checked_category_ids(db, exercise_in.category_ids)
    try:
        exercise = await exercise_service.update_exercise(db, clinic_id, id, exercise_in)
    except exercise_service.GlobalExerciseReadOnly:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=GLOBAL_READ_ONLY)
    if not exercise:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Exercise not found or not in caller's clinic",
        )
    return ResponseEnvelope(data=(await _with_photos(db, clinic_id, [exercise]))[0])


@router.delete("/{id}", response_model=ResponseEnvelope[dict], tags=["Exercises"])
async def delete_exercise(
    request: Request,
    id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_capability("exercises.delete")),
):
    """Delete an exercise."""

    clinic_id = request.state.clinic_id
    try:
        deleted = await exercise_service.delete_exercise(db, clinic_id, id)
    except exercise_service.GlobalExerciseReadOnly:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=GLOBAL_READ_ONLY)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Exercise not found or not in caller's clinic",
        )
    return ResponseEnvelope(data={"message": "Exercise deleted successfully."})


# --------------------------------------------------------------------------
# Clinic photos of an exercise (front and side), EL-D-004
# --------------------------------------------------------------------------


async def _checked_category_ids(db: AsyncSession, ids):
    try:
        return await exercise_category_service.check_ids(db, ids)
    except exercise_category_service.CategoryError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))


async def _with_photos(db: AsyncSession, clinic_id, exercises) -> List[ExerciseRead]:
    """ExerciseRead rows with their categories, library pictures and the
    caller's clinic photos attached."""
    rows = [ExerciseRead.model_validate(e) for e in exercises]
    if not rows:
        return rows
    categories = await exercise_category_service.categories_for(db, [r.id for r in rows])
    images = await exercise_images.images_for(db, [r.id for r in rows])
    for r in rows:
        r.images = ExerciseImages(**images.get(r.id, {}))
    for r in rows:
        r.categories = [
            ExerciseCategoryRef.model_validate(c) for c in categories.get(r.id, [])
        ]
    if not clinic_id:
        return rows
    photos = await exercise_photos.photos_for(
        db, uuid.UUID(str(clinic_id)), [r.id for r in rows]
    )
    for r in rows:
        r.photos = [
            ExercisePhotoInfo.model_validate(p) for p in photos.get(r.id, [])
        ]
    return rows


async def _visible_exercise(db: AsyncSession, clinic_id, exercise_id: uuid.UUID):
    exercise = await exercise_service.get_exercise_by_id(db, str(clinic_id), str(exercise_id))
    if not exercise:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Exercise not found or not in caller's clinic",
        )
    return exercise


def _user_id(request: Request):
    raw = getattr(request.state, "user_id", None)
    try:
        return uuid.UUID(str(raw)) if raw else None
    except ValueError:
        return None


def _angle_or_422(angle: str) -> str:
    try:
        return exercise_photos.check_angle(angle)
    except exercise_photos.PhotoError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))


@router.put(
    "/{id}/photos/{angle}",
    response_model=ResponseEnvelope[ExercisePhotoInfo],
    tags=["Exercises"],
)
async def upload_exercise_photo(
    request: Request,
    id: uuid.UUID,
    angle: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_capability("exercises.edit")),
):
    """Add or replace this clinic's photo of an exercise from one angle.
    Works for global exercises too; only this clinic sees the photo."""
    angle = _angle_or_422(angle)
    clinic_id = uuid.UUID(str(request.state.clinic_id))
    await _visible_exercise(db, clinic_id, id)
    raw = await file.read(exercise_photos.MAX_UPLOAD_BYTES + 1)
    try:
        row = await exercise_photos.save_photo(
            db, clinic_id, id, angle, raw, _user_id(request)
        )
    except exercise_photos.PhotoError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except exercise_photos.PhotoStorageUnavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Photo storage is not available right now. Please try again later.",
        )
    return ResponseEnvelope(data=ExercisePhotoInfo.model_validate(row))


@router.get("/{id}/photos/{angle}", tags=["Exercises"])
async def get_exercise_photo(
    request: Request,
    id: uuid.UUID,
    angle: str,
    db: AsyncSession = Depends(get_db),
    _: CapabilityScope = Depends(require_capability("exercises.view")),
):
    """The photo itself (JPEG), for the caller's clinic only."""
    angle = _angle_or_422(angle)
    clinic_id = uuid.UUID(str(request.state.clinic_id))
    row = await exercise_photos.get_photo(db, clinic_id, id, angle)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")
    data = await exercise_photos.load_photo_bytes(row)
    if data is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Photo storage is not available right now. Please try again later.",
        )
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.delete(
    "/{id}/photos/{angle}", response_model=ResponseEnvelope[dict], tags=["Exercises"]
)
async def delete_exercise_photo(
    request: Request,
    id: uuid.UUID,
    angle: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_capability("exercises.edit")),
):
    angle = _angle_or_422(angle)
    clinic_id = uuid.UUID(str(request.state.clinic_id))
    if not await exercise_photos.delete_photo(db, clinic_id, id, angle):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")
    return ResponseEnvelope(data={"message": "Photo removed."})
