from fastapi import APIRouter, Depends, HTTPException, Request, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Annotated, List, Optional, Sequence
import uuid
import logging
from app.core.dependencies import get_current_user
from app.enums.permission import CapabilityScope
from app.models.user import User

from app.core.database import get_db
from app.core.dependencies import require_capability
from app.schemas.prescription import (
    PrescriptionCreate,
    PrescriptionRead,
    PrescriptionPatch,
)
from app.schemas.exercise import ExerciseCategoryRef
from app.schemas.envelope import ResponseEnvelope, MetaPagination
from app.schemas.common import PaginationParams
from app.dependencies.pagination import get_pagination_params
from app.models.prescription import Prescription
from app.services import exercise_category_service, prescription_service, rx_rules, rx_scope
from app.services.audit import log_event_safely
from fastapi.responses import Response

logger = logging.getLogger(__name__)

router = APIRouter()
CurrentUserDep = Annotated[User, Depends(get_current_user)]


async def _read(db: AsyncSession, prescriptions: Sequence[Prescription]) -> List[PrescriptionRead]:
    """PrescriptionRead rows; each exercise carries its categories, as in the library
    list, so a saved prescription shows the same region word (LIVE-E8)."""
    rows = [PrescriptionRead.model_validate(p) for p in prescriptions]
    exercises = [i.exercise for r in rows for i in r.items if i.exercise]
    found = await exercise_category_service.categories_for(db, list({e.id for e in exercises}))
    for e in exercises:
        e.categories = [ExerciseCategoryRef.model_validate(c) for c in found.get(e.id, [])]
    return rows


@router.post(
    "",
    response_model=ResponseEnvelope[PrescriptionRead],
    status_code=201,
    tags=["Prescriptions"],
)
async def create_prescription(
    request: Request,
    prescription_in: PrescriptionCreate,
    user: CurrentUserDep,
    db: AsyncSession = Depends(get_db),
    _scope: CapabilityScope = Depends(require_capability("prescriptions.create")),
):
    """
    Creates a new exercise prescription for a patient.
    Strictly scoped to the clinician's clinic_id and logged-in user_id.
    """
    logger.info(
        f"Received create prescription request for patient {prescription_in.patient_id}"
    )
    try:
        clinic_id = request.state.clinic_id
        physio_id = user.id
        # AUD-05: own clinic's patient, global or own-clinic exercises only.
        await rx_scope.check_patient(db, uuid.UUID(str(clinic_id)), prescription_in.patient_id)
        await rx_scope.check_exercises(
            db, uuid.UUID(str(clinic_id)), (i.exercise_id for i in prescription_in.items)
        )
        await rx_rules.check_items(db, prescription_in.items)

        prescription = await prescription_service.create_prescription(
            # user.id is already a UUID object; uuid.UUID() only accepts a string,
            # so this returned 500 for every new prescription.
            db, uuid.UUID(str(clinic_id)), uuid.UUID(str(physio_id)), prescription_in
        )
        # Ids and a count only. Never the physio notes or item notes.
        await log_event_safely(
            db, uuid.UUID(str(clinic_id)), user.id, "create", "prescription", prescription.id,
            {"patient_id": str(prescription_in.patient_id), "item_count": len(prescription_in.items)},
        )
        return ResponseEnvelope(data=(await _read(db, [prescription]))[0])
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating prescription: {str(e)}")
        raise


@router.get(
    "", response_model=ResponseEnvelope[List[PrescriptionRead]], tags=["Prescriptions"]
)
async def list_prescriptions(
    request: Request,
    user: CurrentUserDep,
    patient_id: Optional[uuid.UUID] = Query(None, description="Filter by patient ID"),
    search: Optional[str] = Query(
        None, description="Search by patient name, exercise title, or related fields"
    ),
    pagination: PaginationParams = Depends(get_pagination_params),
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("prescriptions.view")),
):
    """
    List prescriptions in a clinic, optionally filtered by patient.
    """
    logger.info(f"Listing prescriptions. Filter by patient: {patient_id}")
    try:
        clinic_id = request.state.clinic_id
        prescriptions, total = await prescription_service.get_prescriptions(
            db,
            uuid.UUID(clinic_id),
            None if scope == CapabilityScope.ALL else user.id,
            patient_id=patient_id,
            search=search,
            page=pagination.page,
            page_size=pagination.page_size,
        )
        meta = MetaPagination(
            total=total, page=pagination.page, page_size=pagination.page_size
        )
        return ResponseEnvelope(data=await _read(db, prescriptions), meta=meta)
    except Exception as e:
        logger.error(f"Error listing prescriptions: {str(e)}")
        raise


@router.get("/note-suggestions", tags=["Prescriptions"])
async def note_suggestions(
    request: Request,
    user: CurrentUserDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("prescriptions.view")),
):
    """
    Quick-pick phrases for exercise notes and patient guidance, taken from
    what this clinic already wrote (OWN scope: only the user's own).
    """
    from app.services.prescription_suggestions import get_note_suggestions

    data = await get_note_suggestions(
        db,
        uuid.UUID(request.state.clinic_id),
        None if scope == CapabilityScope.ALL else user.id,
    )
    return ResponseEnvelope(data=data)


@router.get(
    "/{id}", response_model=ResponseEnvelope[PrescriptionRead], tags=["Prescriptions"]
)
async def get_prescription(
    request: Request,
    id: uuid.UUID,
    user: CurrentUserDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("prescriptions.view")),
):
    """
    Fetches a specific prescription by ID.
    """
    logger.info(f"Fetching prescription: {id}")
    try:
        clinic_id = request.state.clinic_id
        prescription = await prescription_service.get_prescription_by_id(
            db, uuid.UUID(clinic_id), id
        )
        if not prescription:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This prescription could not be found.",
            )
        if scope == CapabilityScope.OWN and prescription.physio_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only access your own prescriptions.",
            )
        return ResponseEnvelope(data=(await _read(db, [prescription]))[0])
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting prescription {id}: {str(e)}")
        raise


@router.patch(
    "/{id}", response_model=ResponseEnvelope[PrescriptionRead], tags=["Prescriptions"]
)
async def update_prescription(
    request: Request,
    id: uuid.UUID,
    patch_in: PrescriptionPatch,
    user: CurrentUserDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("prescriptions.edit")),
):
    """
    Patches/updates prescription details.
    """
    logger.info(f"Patching prescription: {id}")
    try:
        clinic_id = request.state.clinic_id
        existing = await prescription_service.get_prescription_by_id(
            db, uuid.UUID(clinic_id), id
        )
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This prescription could not be found.",
            )
        if scope == CapabilityScope.OWN and existing.physio_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only edit your own prescriptions.",
            )
        old_status = existing.status
        if patch_in.items is not None:
            # AUD-05: same exercise scope on edit.
            await rx_scope.check_exercises(
                db, uuid.UUID(str(clinic_id)), (i.exercise_id for i in patch_in.items)
            )
            await rx_rules.check_items(db, patch_in.items)
        prescription = await prescription_service.patch_prescription(
            db, uuid.UUID(clinic_id), id, patch_in
        )
        if not prescription:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This prescription could not be found.",
            )
        details: dict = {
            "patient_id": str(prescription.patient_id),
            "fields": sorted(patch_in.model_dump(exclude_unset=True)),
        }
        if patch_in.status is not None:
            details["status"] = [old_status, prescription.status]
        if patch_in.items is not None:
            details["item_count"] = len(patch_in.items)
        await log_event_safely(
            db, uuid.UUID(str(clinic_id)), user.id, "update", "prescription", prescription.id, details,
        )
        return ResponseEnvelope(data=(await _read(db, [prescription]))[0])
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating prescription {id}: {str(e)}")
        raise


@router.delete("/{id}", response_model=ResponseEnvelope[dict], tags=["Prescriptions"])
async def delete_prescription(
    request: Request,
    id: uuid.UUID,
    user: CurrentUserDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("prescriptions.delete")),
):
    """Deletes a prescription by ID in clinic scope."""

    clinic_id = request.state.clinic_id
    prescription = await prescription_service.get_prescription_by_id(
        db, uuid.UUID(clinic_id), id
    )
    if not prescription:
        raise HTTPException(
            status_code=404, detail="This prescription could not be found."
        )
    if scope == CapabilityScope.OWN and prescription.physio_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete your own prescriptions.",
        )
    patient_id = str(prescription.patient_id)
    deleted = await prescription_service.delete_prescription(
        db, uuid.UUID(clinic_id), id
    )
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This prescription could not be found.",
        )
    await log_event_safely(
        db, uuid.UUID(str(clinic_id)), user.id, "delete", "prescription", id,
        {"patient_id": patient_id},
    )
    return ResponseEnvelope(data={"message": "Prescription deleted successfully."})


@router.post("/{id}/pdf", response_model=ResponseEnvelope[dict], tags=["Prescriptions"])
async def generate_pdf(
    request: Request,
    id: uuid.UUID,
    user: CurrentUserDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("prescriptions.view")),
):
    """
    Generates a PDF for the prescription and returns the static file URL.
    """
    logger.info(f"Generating PDF for prescription: {id}")
    try:
        clinic_id = request.state.clinic_id
        prescription = await prescription_service.get_prescription_by_id(
            db, uuid.UUID(clinic_id), id
        )
        if not prescription:
            raise HTTPException(status_code=404, detail="This prescription could not be found.")
        if scope == CapabilityScope.OWN and prescription.physio_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only generate your own prescription PDF.",
            )
        response = await prescription_service.generate_prescription_pdf_response(
            db, uuid.UUID(clinic_id), id, user_id=user.id
        )
        await log_event_safely(
            db, uuid.UUID(str(clinic_id)), user.id, "generate_pdf", "prescription", id,
            {"patient_id": str(prescription.patient_id)},
        )
        return ResponseEnvelope(data=response)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        logger.error(f"Error generating PDF for prescription {id}: {str(e)}")
        raise


@router.get("/{id}/pdf/download", tags=["Prescriptions"])
async def download_pdf(
    request: Request,
    id: uuid.UUID,
    user: CurrentUserDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("prescriptions.view")),
):
    """
    Securely streams the prescription PDF, scoped to the requester's clinic.
    Replaces the old public /static/... access (no auth, no tenant check).
    """
    clinic_id = request.state.clinic_id
    rx = await prescription_service.get_prescription_by_id(db, uuid.UUID(clinic_id), id)
    if not rx or rx.pdf_key is None:
        raise HTTPException(status_code=404, detail="This PDF could not be found.")
    if scope == CapabilityScope.OWN and rx.physio_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only download your own prescription PDF.",
        )
    try:
        pdf_bytes = await prescription_service.load_prescription_pdf(
            db, uuid.UUID(clinic_id), rx
        )
    except ValueError:
        raise HTTPException(status_code=404, detail="This PDF could not be found.")
    await log_event_safely(
        db, uuid.UUID(str(clinic_id)), user.id, "download", "prescription", rx.id
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": prescription_service.prescription_content_disposition(rx),
            "Cache-Control": "private, no-store",
        },
    )
