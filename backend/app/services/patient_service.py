"""
Module: patient_service.py
Purpose: Patient database operations aur business logic
Yeh module patient CRUD operations handle karta hai (create, read, list).
Clinic-specific patient data ko query aur manage karta hai.

Key Components:
- get_patients: Clinic ke sare patients with pagination
- create_patient: New patient create karna
- get_patient_by_id: Single patient by ID fetch karna

Features:
- Multi-tenant isolation: Clinic-level data filtering
- Pagination support: Large datasets handle karne ke liye
- Clinic validation: Data security aur isolation ensure karta hai
"""

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, text
from app.models.patient import Patient
from app.models.clinic import Clinic
from app.models.membership import Membership
from app.services.usage_events import record_usage
from app.utils.phone import looks_like_phone_query, phone_match
from app.services.patient_number import allocate_patient_display_number
from app.schemas.patient import PatientCreate, PatientUpdate
from app.schemas.common import PaginationParams
from datetime import date, datetime, timezone
from typing import Optional, List, Tuple
from app.core.list_sort import SortKey, SortSpec, check_range, india_day_end, india_day_start
from app.enums.permission import CapabilityScope
from app.models.appointment import Appointment
from app.models.treatment import TreatmentSession
from sqlalchemy import String, cast, exists, or_, false
from fastapi import HTTPException
import logging
import uuid

logger = logging.getLogger(__name__)


def apply_patient_scope(query, scope: CapabilityScope, user_id: str):
    if scope == CapabilityScope.NONE:
        return query.where(false())
    if scope == CapabilityScope.OWN:
        if not user_id:
            return query.where(false())
        u_id = uuid.UUID(str(user_id))
        has_appointment = exists().where(
            Appointment.patient_id == Patient.id,
            Appointment.clinic_id == Patient.clinic_id,
            Appointment.deleted_at.is_(None),
            Appointment.therapist_id == u_id,
        )
        has_treatment = exists().where(
            TreatmentSession.patient_id == Patient.id,
            TreatmentSession.clinic_id == Patient.clinic_id,
            TreatmentSession.therapist_id == u_id,
        )
        return query.where(or_(has_appointment, has_treatment))
    return query


# Allowlisted sort keys for GET /patients. display_number stays the default
# (the order the search path already used); the plain list had no order at all.
PATIENT_SORT = SortSpec(
    keys={
        "display_number": SortKey([Patient.display_number], "asc"),
        "name": SortKey([func.lower(Patient.full_name)], "asc"),
        "created": SortKey([Patient.created_at], "desc"),
        "modified": SortKey([Patient.updated_at], "desc"),
        "status": SortKey([cast(Patient.status, String)], "asc"),
        # The age people see: from the date of birth when there is one, else the saved age.
        "age": SortKey([func.coalesce(
            text("date_part('year', age((now() AT TIME ZONE 'Asia/Kolkata')::date, patients.date_of_birth))::int"),
            Patient.age,
        )], "asc", nullable=True),
    },
    default="display_number",
    tie_break=Patient.id,
)


def apply_patient_filters(query, *, status=None, therapist_id=None, start_date: Optional[date] = None, end_date: Optional[date] = None):
    """Status, 'seen by therapist' and created-date (India days) filters for the patient list."""

    check_range(start_date, end_date)
    if status:
        query = query.where(Patient.status == status)
    if therapist_id is not None:
        t_id = uuid.UUID(str(therapist_id))
        query = query.where(or_(
            exists().where(
                Appointment.patient_id == Patient.id,
                Appointment.clinic_id == Patient.clinic_id,
                Appointment.deleted_at.is_(None),
                Appointment.therapist_id == t_id,
            ),
            exists().where(
                TreatmentSession.patient_id == Patient.id,
                TreatmentSession.clinic_id == Patient.clinic_id,
                TreatmentSession.therapist_id == t_id,
            ),
        ))
    if start_date is not None:
        query = query.where(Patient.created_at >= india_day_start(start_date))
    if end_date is not None:
        query = query.where(Patient.created_at < india_day_end(end_date))
    return query

async def check_linked_user(db: AsyncSession, clinic_id: uuid.UUID, user_id: Optional[uuid.UUID]) -> None:
    """A patient may only be linked to a user of the same clinic. An id of
    another clinic and an id that does not exist get the same answer."""

    if user_id is None:
        return
    member = await db.scalar(
        select(Membership.id).where(Membership.user_id == user_id, Membership.clinic_id == clinic_id)
    )
    if member is None:
        raise HTTPException(status_code=422, detail="This user does not belong to your clinic.")


def same_moment(a: datetime, b: datetime) -> bool:
    """Equal times; one without a time zone is read as UTC."""

    a, b = (d if d.tzinfo else d.replace(tzinfo=timezone.utc) for d in (a, b))
    return a == b


async def get_patients(
    db: AsyncSession,
    clinic_id: str,
    pagination: PaginationParams,
    scope: Optional[CapabilityScope] = None,
    user_id: str = None,
    status: Optional[str] = None,
    sort: Optional[str] = None,
    order: Optional[str] = None,
    therapist_id=None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Tuple[List[Patient], int]:
    """
    Function ka purpose: Clinic ke sare patients ko list karna pagination ke saath
    Yeh function patients ko clinic-wise filter karke paginated results return karta hai.
    
    Input:
    - db (AsyncSession): Database session
    - clinic_id (str): Clinic UUID (filtering ke liye)
    - pagination (PaginationParams): Page number aur page size
      - page: 1-based page number (1 = first page)
      - page_size: Results per page (typically 10-50)
    
    Output: Tuple[List[Patient], int]
    - List[Patient]: Current page ke patients
    - int: Total patients count (pagination metadata ke liye)
    
    Error:
    - SQLAlchemy exceptions (database connection issues)
    - Invalid UUID format to ValueError
    
    Business Logic:
    1. Clinic ID se patients filter karte hain (multi-tenant isolation)
    2. Total count calculate karte hain (pagination metadata)
    3. Offset/Limit apply karte hain (pagination)
    4. Results return karte hain
    
    Pagination Logic:
    - offset = (page - 1) * page_size
    - Example: page=2, page_size=10 → skip 10 records, take 10
    - Total count: Frontend pagination UI ke liye zaroori
    
    Database Optimization:
    - Single query mein count + data fetch karte hain (efficiency)
    - Subquery use karte hain count karne ke liye
    - Limit/Offset efficient hai PostgreSQL mein
    
    Security:
    - Clinic ID check: Only clinic ke patients visible
    - Input validation: Clinic ID UUID format check
    
    Usage:
    pagination = PaginationParams(page=1, page_size=10)
    patients, total = await get_patients(db, clinic_id, pagination)
    return {
        "data": patients,
        "total": total,
        "page": pagination.page,
        "page_size": pagination.page_size
    }
    """
    
    try:
        # Clinic-specific query - Multi-tenant isolation
        # Clinic ID se filter karte hain (security)
        # UUID format mein convert karte hain string se
        query = select(Patient).where(
            Patient.clinic_id == uuid.UUID(clinic_id), Patient.deleted_at.is_(None)
        )
        query = apply_patient_filters(
            query, status=status, therapist_id=therapist_id, start_date=start_date, end_date=end_date
        )
        if scope:
            query = apply_patient_scope(query, scope, user_id)
        order_clauses = PATIENT_SORT.order_by(sort, order)

        # Total count calculate karte hain pagination metadata ke liye
        # Subquery use karte hain counting ke liye
        count_query = select(func.count()).select_from(query.subquery())
        total_result = await db.execute(count_query)
        total = total_result.scalar() or 0  # 0 if no results
        
        logger.debug(f"Total patients in clinic {clinic_id}: {total}")

        # Pagination apply karte hain
        # offset: Skip karte hain (page-1) * page_size records
        # limit: Take karte hain page_size records
        # Total order (sort key, then id): pages never repeat or skip a patient.
        query = query.order_by(*order_clauses).offset(
            (pagination.page - 1) * pagination.page_size
        ).limit(pagination.page_size)
        
        # Query execute karte hain
        result = await db.execute(query)
        patients = result.scalars().all()
        
        logger.info(f"Retrieved {len(patients)} patients from clinic {clinic_id}, page {pagination.page}")
        return list(patients), total
        
    except ValueError as e:
        logger.error(f"Invalid clinic_id format: {clinic_id}")
        raise
    except Exception as e:
        logger.error(f"Get patients error: {str(e)}")
        raise


async def create_patient(
    db: AsyncSession,
    clinic_id: str,
    patient_in: PatientCreate,
    user_id: uuid.UUID | None = None,
) -> Patient:
    """
    Function ka purpose: New patient create karna clinic mein
    Yeh function patient registration handle karta hai.
    
    Input:
    - db (AsyncSession): Database session
    - clinic_id (str): Clinic UUID (patient associate karne ke liye)
    - patient_in (PatientCreate): Patient data from request
      - first_name: Required
      - last_name: Required
      - date_of_birth: Optional
      - phone: Optional
    
    Output: Patient
    - Created patient database record
    
    Error:
    - SQLAlchemy exceptions (constraint violations)
    - Invalid UUID format to ValueError
    - Validation errors from schema
    
    Business Logic:
    1. Patient object create karte hain clinic_id ke saath
    2. Database mein insert karte hain
    3. Created record return karte hain
    
    Database Operations:
    - add(): Patient ko session mein add karte hain
    - commit(): Database mein save karte hain
    - refresh(): Auto-generated fields load karte hain (id, timestamps)
    
    Security:
    - Clinic ID: Patient always clinic se associated
    - Schema validation: Pydantic schema se validation
    
    Usage:
    patient_data = PatientCreate(
        first_name="John",
        last_name="Doe",
        phone="9876543210"
    )
    new_patient = await create_patient(db, clinic_id, patient_data)
    return new_patient
    """
    
    try:
        logger.info(f"Creating patient in clinic {clinic_id}")
        
        # Patient object create karte hain
        # model_dump(): Pydantic schema se dict extract karte hain
        clinic_uuid = uuid.UUID(clinic_id)
        await check_linked_user(db, clinic_uuid, patient_in.user_id)
        display_number = await allocate_patient_display_number(db, clinic_uuid)
        patient = Patient(
            clinic_id=clinic_uuid,
            display_number=display_number,
            **patient_in.model_dump()  # Unpacking schema fields
        )
        
        # Database mein add karte hain
        db.add(patient)
        await db.flush()
        
        clinic = await db.get(Clinic, clinic_uuid)
        if clinic is not None:
            await record_usage(db, clinic, user_id, "platform", "patient_created")
        # Event and patient commit together.
        await db.commit()
        
        # Auto-generated fields load karte hain (id, created_at, updated_at)
        await db.refresh(patient)
        
        logger.info(f"Patient created successfully: {patient.id}")
        return patient
        
    except ValueError as e:
        logger.error(f"Invalid clinic_id format: {clinic_id}")
        await db.rollback()
        raise
    except Exception as e:
        logger.error(f"Create patient error: {str(e)}")
        await db.rollback()
        raise


async def get_patient_by_id(
    db: AsyncSession,
    clinic_id: str,
    patient_id: str,
    scope: Optional[CapabilityScope] = None,
    user_id: str = None
) -> Optional[Patient]:
    """
    Function ka purpose: Specific patient ko fetch karna clinic context mein
    Yeh function patient details retrieve karta hai ID se.
    Clinic-level security: Sirf authorized clinic ke patients access kar sakte hain.
    
    Input:
    - db (AsyncSession): Database session
    - clinic_id (str): Clinic UUID (security ke liye)
    - patient_id (str): Patient UUID
    
    Output: Optional[Patient]
    - Patient object agar found, None otherwise
    
    Error:
    - SQLAlchemy exceptions (database issues)
    - Invalid UUID format to ValueError
    
    Business Logic:
    1. Both clinic_id aur patient_id se filter karte hain (security)
    2. Patient record fetch karte hain
    3. NULL if not found
    
    Security:
    - Clinic isolation: Sirf clinic ke patients accessible
    - Patient ownership check: Patient clinic se linked
    - Prevents cross-clinic data access
    
    Database Query:
    - Multiple conditions: patient_id AND clinic_id (security)
    - Single result: first() use karte hain
    - Optional return: Not found ke liye None
    
    Usage:
    patient = await get_patient_by_id(db, clinic_id, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient
    """
    
    try:
        logger.debug(f"Fetching patient {patient_id} from clinic {clinic_id}")
        
        # Query construct karte hain multiple conditions ke saath
        # Patient ID aur Clinic ID both check karte hain (security)
        query = select(Patient).where(
            Patient.id == uuid.UUID(patient_id),
            Patient.clinic_id == uuid.UUID(clinic_id),
            Patient.deleted_at.is_(None),
        )
        if scope:
            query = apply_patient_scope(query, scope, user_id)
        
        # Query execute karte hain
        result = await db.execute(query)
        
        # first() use karte hain single result ke liye
        # None return hota hai if not found
        patient = result.scalars().first()
        
        if patient:
            logger.info(f"Patient found: {patient_id}")
        else:
            logger.warning(f"Patient not found: {patient_id} in clinic {clinic_id}")
            
        return patient
        
    except ValueError as e:
        logger.error(f"Invalid UUID format - clinic_id: {clinic_id}, patient_id: {patient_id}")
        raise
    except Exception as e:
        logger.error(f"Get patient by id error: {str(e)}")
        raise

async def update_patient(
    db: AsyncSession,
    clinic_id: str,
    patient_id: str,
    patient_in: PatientUpdate,
    scope: Optional[CapabilityScope] = None,
    user_id: str = None
) -> Patient:
    from app.repositories.patient import PatientRepository
    try:
        logger.info(f"Updating patient {patient_id} in clinic {clinic_id}")
        repo = PatientRepository(db)
        
        # Check using query to apply scope
        query = select(Patient).where(
            Patient.id == uuid.UUID(patient_id),
            Patient.clinic_id == uuid.UUID(clinic_id),
            Patient.deleted_at.is_(None),
        )
        if scope:
            query = apply_patient_scope(query, scope, user_id)
        if patient_in.expected_updated_at is not None:
            # Locked and read fresh, so two saves at the same moment cannot both pass.
            query = query.with_for_update().execution_options(populate_existing=True)
        result = await db.execute(query)
        patient = result.scalars().first()
        if not patient:
            raise HTTPException(status_code=404, detail="Patient not found")
            
        update_data = patient_in.model_dump(exclude_unset=True)
        if not update_data:
            return patient
        if patient_in.expected_updated_at is not None and not same_moment(
            patient_in.expected_updated_at, patient.updated_at
        ):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CHANGED_ELSEWHERE",
                    "message": "Someone else changed this in the meantime. Reload to see the new version.",
                },
            )
        if update_data.get("user_id") != patient.user_id:
            await check_linked_user(db, patient.clinic_id, update_data.get("user_id"))

        updated_patient = await repo.update_patient(patient, update_data)
        logger.info(f"Patient {patient_id} updated successfully")
        return updated_patient
        
    except Exception as e:
        logger.error(f"Update patient error: {str(e)}")
        raise

async def delete_patient(
    db: AsyncSession,
    clinic_id: str,
    patient_id: str,
    user_id: Optional[str] = None,
    scope: Optional[CapabilityScope] = None,
) -> None:
    from app.repositories.patient import PatientRepository
    try:
        logger.info(f"Soft deleting patient {patient_id} from clinic {clinic_id}")
        repo = PatientRepository(db)
        query = select(Patient).where(
            Patient.id == uuid.UUID(patient_id),
            Patient.clinic_id == uuid.UUID(clinic_id),
            Patient.deleted_at.is_(None),
        )
        if scope:
            query = apply_patient_scope(query, scope, user_id)
        patient = (await db.execute(query)).scalars().first()
        if not patient:
            raise HTTPException(status_code=404, detail="Patient not found")
            
        deleted_by = uuid.UUID(user_id) if user_id else None
        await repo.soft_delete_patient(patient, deleted_by=deleted_by)
        logger.info(f"Patient {patient_id} deleted successfully")
        
    except Exception as e:
        logger.error(f"Delete patient error: {str(e)}")
        raise

async def search_patients(
    db: AsyncSession,
    clinic_id: str,
    search: str,
    pagination: PaginationParams,
    scope: Optional[CapabilityScope] = None,
    user_id: str = None,
    status: Optional[str] = None,
    sort: Optional[str] = None,
    order: Optional[str] = None,
    therapist_id=None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Tuple[List[Patient], int]:
    from app.repositories.patient import PatientRepository
    try:
        logger.info(f"Searching patients in clinic {clinic_id} with query '{search}'")
        repo = PatientRepository(db)
        c_id = uuid.UUID(clinic_id)
        
        offset = (pagination.page - 1) * pagination.page_size
        limit = pagination.page_size
        
        term = search.strip()
        if looks_like_phone_query(term):
            # Digits, or a number typed with +, spaces, hyphens or brackets.
            # The phone is matched on its normalized form, so any way of
            # typing the same number finds the same patient.
            matches = [Patient.full_name.icontains(term, autoescape=True)]
            plain_digits = term.isascii() and term.isdecimal()
            if not plain_digits or len(term) >= 7:
                matches.append(phone_match(Patient.phone, term))
            if plain_digits:
                normalized_number = term.lstrip("0") or "0"
                if len(normalized_number) <= 19:
                    display_number = int(normalized_number)
                    if display_number <= 9223372036854775807:
                        matches.append(Patient.display_number == display_number)
            query = select(Patient).where(or_(*matches), Patient.clinic_id == c_id)
        else:
            # Patients have no email column (the old '@' branch read
            # Patient.email and crashed with a 500). Any other text, '@'
            # included, is a plain name search and finds nothing when no name
            # contains it.
            query = select(Patient).where(
                Patient.full_name.icontains(term, autoescape=True), Patient.clinic_id == c_id
            )

        query = query.where(Patient.deleted_at.is_(None))
        query = apply_patient_filters(
            query, status=status, therapist_id=therapist_id, start_date=start_date, end_date=end_date
        )
        if scope:
            query = apply_patient_scope(query, scope, user_id)
        order_clauses = PATIENT_SORT.order_by(sort, order)

        total = (
            await db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
        ) or 0
        # Stable total order, so pages never repeat or skip a patient.
        query = query.order_by(*order_clauses).offset(offset).limit(limit)
        result = await db.execute(query)
        patients = list(result.scalars().all())
        return patients, int(total)
        
    except Exception as e:
        logger.error(f"Search patients error: {str(e)}")
        raise

