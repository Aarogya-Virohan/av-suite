import logging
import uuid
import os
import asyncio
from typing import List, Optional, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.prescription import Prescription
from app.models.clinic import Clinic
from app.services.usage_events import record_usage
from app.schemas.prescription import PrescriptionCreate, PrescriptionPatch
from app.repositories.prescription import PrescriptionRepository
from app.services.patient_number import format_patient_id
from app.services.pdf_fonts import pdf_language
from app.services.pdf_text import label
from app.utils.whatsapp import build_whatsapp_link
from app import i18n
from app.services import exercise_images, exercise_media, exercise_photos, exercise_translations
from app.services.clinic_brand import display_doctor_name
from app.services.document_numbers import RX, next_clinical_number
from app.services.download_names import document_disposition, document_filename
from app.services.prescription_pdf import (
    RxDoc,
    RxItem,
    _shrink_to_data_uri as shrink_to_data_uri,
    render_prescription_pdf,
    rx_reference,
)

logger = logging.getLogger(__name__)


async def create_prescription(
    db: AsyncSession,
    clinic_id: uuid.UUID,
    physio_id: uuid.UUID,
    prescription_in: PrescriptionCreate,
) -> Prescription:
    """
    Creates a new exercise prescription for a patient within a clinic context.
    """
    try:
        logger.info(
            f"Creating prescription for patient: {prescription_in.patient_id} in clinic: {clinic_id}"
        )

        repo = PrescriptionRepository(db)
        db_prescription = await repo.create_prescription(
            clinic_id, physio_id, prescription_in
        )
        await db.flush()
        clinic = await db.get(Clinic, clinic_id)
        if clinic is not None:
            # D-043: <clinic code>-RX-<6 digits>, server side only.
            db_prescription.number = await next_clinical_number(db, clinic_id, clinic.code, RX)
            await db.flush()
            await record_usage(db, clinic, physio_id, "exercise-prescription", "prescription_created")

        # Return prescription with relationships loaded
        return await get_prescription_by_id(db, clinic_id, db_prescription.id)
    except Exception as e:
        logger.error(f"Error creating prescription: {str(e)}")
        await db.rollback()
        raise


async def get_prescription_by_id(
    db: AsyncSession, clinic_id: uuid.UUID, prescription_id: uuid.UUID
) -> Optional[Prescription]:
    """
    Retrieves a specific prescription by ID, ensuring clinic scoping.
    """
    try:
        logger.info(f"Fetching prescription: {prescription_id} in clinic: {clinic_id}")
        repo = PrescriptionRepository(db)
        return await repo.get_prescription_by_id(clinic_id, prescription_id)
    except Exception as e:
        logger.error(f"Error fetching prescription {prescription_id}: {str(e)}")
        raise


async def get_prescriptions(
    db: AsyncSession,
    clinic_id: uuid.UUID,
    physio_id: Optional[uuid.UUID] = None,
    patient_id: Optional[uuid.UUID] = None,
    search: Optional[str] = None,
    page: int = 1,
    page_size: int = 10,
) -> Tuple[List[Prescription], int]:
    """
    Lists paginated prescriptions for a clinic, optionally filtered by patient.
    """
    try:
        logger.info(f"Listing prescriptions for clinic: {clinic_id}, page: {page}")

        repo = PrescriptionRepository(db)
        return await repo.get_prescriptions(
            clinic_id, physio_id, patient_id, search, page, page_size
        )
    except Exception as e:
        logger.error(f"Error listing prescriptions: {str(e)}")
        raise


async def delete_prescription(
    db: AsyncSession,
    clinic_id: uuid.UUID,
    prescription_id: uuid.UUID,
) -> bool:
    """Delete a prescription scoped to clinic; returns False when not found."""

    try:
        repo = PrescriptionRepository(db)
        prescription = await repo.get_prescription_by_id(clinic_id, prescription_id)
        if not prescription:
            return False

        await repo.delete_prescription(prescription)
        return True
    except Exception as e:
        logger.error(f"Error deleting prescription {prescription_id}: {str(e)}")
        await db.rollback()
        raise


async def patch_prescription(
    db: AsyncSession,
    clinic_id: uuid.UUID,
    prescription_id: uuid.UUID,
    patch: PrescriptionPatch,
) -> Optional[Prescription]:
    """
    Updates prescription notes, status, and optionally replaces prescription items.
    """
    try:
        logger.info(f"Patching prescription: {prescription_id} in clinic: {clinic_id}")
        rx = await get_prescription_by_id(db, clinic_id, prescription_id)
        if not rx:
            return None

        if patch.physio_notes is not None:
            rx.physio_notes = patch.physio_notes
        if patch.status is not None:
            rx.status = patch.status

        if patch.items is not None:
            repo = PrescriptionRepository(db)
            await repo.update_prescription_items(prescription_id, patch)

        if rx.pdf_key and (patch.physio_notes is not None or patch.items is not None):
            # Notes and exercises are printed: the stored file is the old one now.
            rx.pdf_key = PDF_OUTDATED

        await db.commit()
        # Fetch again to ensure all relationships are fresh and loaded. The
        # loaded rx still held the old items in the session, so the response
        # showed them after a PATCH (found 20 Nov, EL side test): expire it.
        db.expire(rx)
        return await get_prescription_by_id(db, clinic_id, prescription_id)
    except Exception as e:
        logger.error(f"Error updating prescription {prescription_id}: {str(e)}")
        await db.rollback()
        raise


PDF_LOCAL_DIR = os.path.join("static", "prescriptions")
PDF_STORAGE_PREFIX = "prescriptions"
# pdf_key after a printed change (BT-B11): a PDF was made before, but it has to be
# made again on the next download. None still means "never made" (download = 404).
PDF_OUTDATED = ""


def _storage_key(rx: Prescription) -> str:
    return f"{PDF_STORAGE_PREFIX}/{rx.clinic_id}/{rx.id}.pdf"


def _storage_client():
    """The shared Supabase client, or None when storage is not configured
    (local runs, tests). Imported lazily, as in api/v1/documents.py."""
    try:
        from app.core.storage import storage_client

        return storage_client
    except Exception as exc:  # bad or missing Supabase settings
        logger.warning("Document storage not available: %s", type(exc).__name__)
        return None


def _sex_label(patient) -> str | None:
    value = getattr(patient.gender, "value", patient.gender)
    return str(value).capitalize() if value else None


def patient_language(patient) -> str:
    """The language of the patient's PDF and WhatsApp text: their preferred language when it
    is offered here, else English (Onkar, 21 Dec 2026). No menu: the staff do not choose."""
    return pdf_language(getattr(patient, "preferred_language", None) if patient else None)[0]


def _rx_doc(rx: Prescription) -> RxDoc:
    patient = rx.patient
    physio = rx.physio
    physio_name = (
        f"{physio.first_name or ''} {physio.last_name or ''}".strip() or physio.email
        if physio
        else ""
    )
    items = []
    for item in rx.items:
        ex = item.exercise
        items.append(
            RxItem(
                title=(ex.title if ex and ex.title else "Exercise"),
                body_part=(ex.body_part if ex and ex.body_part else "General"),
                instructions=(ex.description if ex and ex.description else ""),
                sets=item.sets,
                reps=item.reps,
                hold=item.hold,
                frequency=item.frequency,
                note=item.note,
                # Only picture links are fetched; demo videos are never
                # downloaded into the PDF (EL-D-003).
                image_url=(exercise_media.image_url(ex.video_url) if ex else None),
                exercise_id=(str(ex.id) if ex else None),
                rx_mode=(ex.rx_mode if ex and ex.rx_mode else "PATIENT"),
                side=item.side,
                part_as_written=bool(ex and ex.clinic_id and ex.body_part),
            )
        )
    return RxDoc(
        lang=patient_language(patient),
        rx_id=str(rx.id),
        clinic_name=(rx.clinic.name if rx.clinic else ""),
        clinic_logo=(rx.clinic.branding_logo_url if rx.clinic else None),
        address_line=(rx.clinic.address_line if rx.clinic else None),
        city=(rx.clinic.city if rx.clinic else None),
        state=(rx.clinic.state if rx.clinic else None),
        pincode=(rx.clinic.pincode if rx.clinic else None),
        phone=(rx.clinic.phone if rx.clinic else None),
        email=(rx.clinic.email if rx.clinic else None),
        website=(rx.clinic.website if rx.clinic else None),
        logo_bg_mode=((rx.clinic.logo_bg_mode if rx.clinic else None) or "as_is"),
        document_number=rx.number,
        patient_age=(patient.age if patient else None),
        patient_sex=(_sex_label(patient) if patient else None),
        physio_name=physio_name,
        patient_name=(
            f"{patient.first_name} {patient.last_name}".strip() if patient else "Patient"
        ),
        patient_phone=(patient.phone if patient else None),
        patient_dob=(patient.date_of_birth if patient else None),
        patient_id=format_patient_id(
            rx.clinic.code if rx.clinic else None, patient.display_number if patient else None
        ),
        prescribed_on=rx.created_at,
        physio_notes=rx.physio_notes,
        items=items,
    )


async def _attach_translations(db: AsyncSession, rx: Prescription, doc: RxDoc) -> None:
    """Names and instructions in the patient's language, where a translation fits (EL-D-023).
    English needs none, so nothing is looked up."""
    if doc.lang == i18n.DEFAULT_LANGUAGE:
        return
    exercises = [item.exercise for item in rx.items]
    found = await exercise_translations.translations_for(db, [ex for ex in exercises if ex], doc.lang)
    for ex, it in zip(exercises, doc.items):  # _rx_doc keeps the order
        translation = found.get(ex.id) if ex else None
        if translation:
            it.translated_title, it.translated_instructions = translation


async def _attach_library_images(db: AsyncSession, rx: Prescription, doc: RxDoc) -> None:
    """The library picture that matches the patient's gender (EL-7).
    In-clinic rows print no picture, so none is looked up (EL-D-020)."""
    home = doc.home_items
    ids = {uuid.UUID(it.exercise_id) for it in home if it.exercise_id}
    by_exercise = await exercise_images.images_for(db, list(ids))
    gender = rx.patient.gender if rx.patient else None
    for it in home:
        images = by_exercise.get(uuid.UUID(it.exercise_id)) if it.exercise_id else None
        urls = exercise_images.candidates(images, gender, it.image_url)
        it.image_url = urls[0] if urls else None
        it.alt_image_urls = urls[1:]


async def _attach_clinic_photos(db: AsyncSession, clinic_id: uuid.UUID, doc: RxDoc) -> None:
    """The clinic's own exercise photos (front, side) for the PDF, EL-D-004.
    A photo that cannot be loaded is left out; the library picture is used.
    In-clinic rows print no photo, so none is loaded (EL-D-020)."""
    home = doc.home_items
    ids = {uuid.UUID(it.exercise_id) for it in home if it.exercise_id}
    if not ids:
        return
    by_exercise = await exercise_photos.photos_for(db, clinic_id, list(ids))
    cache: dict[uuid.UUID, str] = {}
    for it in home:
        rows = by_exercise.get(uuid.UUID(it.exercise_id)) if it.exercise_id else None
        srcs = []
        angles = []
        for row in rows or []:
            if row.id not in cache:
                raw = await exercise_photos.load_photo_bytes(row)
                try:
                    cache[row.id] = (
                        await asyncio.to_thread(shrink_to_data_uri, raw) if raw else ""
                    )
                except Exception as exc:
                    logger.warning("Clinic photo skipped in PDF: %s", type(exc).__name__)
                    cache[row.id] = ""
            if cache[row.id]:
                srcs.append(cache[row.id])
                angles.append(row.angle)
        it.photo_srcs = srcs
        it.photo_angles = angles


def _rx_patient_name(rx: Prescription) -> str:
    return f"{rx.patient.first_name} {rx.patient.last_name}".strip() if rx.patient else ""


def prescription_pdf_filename(rx: Prescription) -> str:
    """N2: "<Patient Name> (<CODE>-RX-000007).pdf". A row printed before D-043
    numbering has no number and keeps its old reference in the brackets."""
    return document_filename(_rx_patient_name(rx), rx.number or rx_reference(str(rx.id)))


def prescription_content_disposition(rx: Prescription) -> str:
    return document_disposition(_rx_patient_name(rx), rx.number or rx_reference(str(rx.id)))


async def generate_prescription_pdf(
    db: AsyncSession, clinic_id: uuid.UUID, prescription_id: uuid.UUID, user_id: uuid.UUID | None = None
) -> str:
    """
    Render the prescription PDF and store it. Returns the authenticated
    download path.

    Stored in the Supabase bucket under prescriptions/<clinic_id>/<rx_id>.pdf
    so it survives redeploys (Railway's disk is wiped on every deploy). When
    storage is unavailable the file goes to the local disk instead, as before,
    and the download endpoint regenerates it if it is gone later.
    """
    rx = await get_prescription_by_id(db, clinic_id, prescription_id)
    if not rx:
        raise ValueError("Prescription not found")

    if not rx.number and rx.clinic is not None:
        # A row made outside create_prescription (an older build, a script)
        # gets its number the first time it is printed.
        rx.number = await next_clinical_number(db, rx.clinic_id, rx.clinic.code, RX)
        await db.flush()
    doc = _rx_doc(rx)
    doc.display_doctor_name = await display_doctor_name(db, rx.clinic)
    await _attach_translations(db, rx, doc)
    await _attach_library_images(db, rx, doc)
    await _attach_clinic_photos(db, rx.clinic_id, doc)
    pdf_bytes = await render_prescription_pdf(doc)
    pdf_key = await _store_pdf(rx, pdf_bytes)

    repo = PrescriptionRepository(db)
    await repo.update_pdf_key(rx, pdf_key)
    await db.flush()
    clinic = await db.get(Clinic, clinic_id)
    if clinic is not None:
        await record_usage(db, clinic, user_id, "exercise-prescription", "prescription_pdf")
    logger.info(
        "Prescription PDF generated: %s (%d bytes, key %s)", rx.id, len(pdf_bytes), pdf_key
    )
    return f"/api/v1/prescriptions/{rx.id}/pdf/download"


async def _store_pdf(rx: Prescription, pdf_bytes: bytes) -> str:
    client = _storage_client()
    if client is not None:
        from app.core.storage import StorageUnavailableError

        key = _storage_key(rx)
        try:
            await asyncio.to_thread(client.upload_file, key, pdf_bytes, "application/pdf")
            return key
        except StorageUnavailableError:
            logger.warning("Prescription PDF upload failed, keeping it on local disk")

    os.makedirs(PDF_LOCAL_DIR, exist_ok=True)
    filename = f"prescription_{rx.id}.pdf"
    path = os.path.join(PDF_LOCAL_DIR, filename)
    await asyncio.to_thread(_write_file, path, pdf_bytes)
    return filename


def _write_file(path: str, data: bytes) -> None:
    with open(path, "wb") as fh:
        fh.write(data)


def _read_file(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


async def load_prescription_pdf(
    db: AsyncSession, clinic_id: uuid.UUID, rx: Prescription
) -> bytes:
    """
    Bytes of the stored PDF. A key with a "/" lives in the bucket, a bare
    filename on the local disk (older prescriptions). If the file is gone
    (redeploy, storage outage) or outdated (PDF_OUTDATED) it is generated again
    rather than failing.
    """
    key = rx.pdf_key
    if key and "/" in key:
        client = _storage_client()
        if client is not None:
            from app.core.storage import StorageUnavailableError

            try:
                return await asyncio.to_thread(client.download_file, key)
            except StorageUnavailableError:
                logger.warning("Prescription PDF download from storage failed, regenerating")
    elif key:
        path = os.path.join(PDF_LOCAL_DIR, os.path.basename(key))
        if os.path.exists(path):
            return await asyncio.to_thread(_read_file, path)

    await generate_prescription_pdf(db, clinic_id, rx.id)
    fresh = await get_prescription_by_id(db, clinic_id, rx.id)
    if fresh and fresh.pdf_key and "/" not in fresh.pdf_key:
        return await asyncio.to_thread(
            _read_file, os.path.join(PDF_LOCAL_DIR, fresh.pdf_key)
        )
    if fresh and fresh.pdf_key:
        client = _storage_client()
        if client is not None:
            return await asyncio.to_thread(client.download_file, fresh.pdf_key)
    raise ValueError("PDF could not be generated")


def _build_prescription_message(
    patient_name: str, clinic_name: str, patient_id: str = "", lang: str | None = None
) -> str:
    """
    WhatsApp text that goes with the prescription, in the patient's language (whatsapp
    area). It carries no link: the download path needs a login, and a public link would
    put health data on an open URL. The physiotherapist attaches the PDF in WhatsApp
    (decided by Onkar, 20 October 2026).
    """

    def wa(key: str, **values: object) -> str:
        return label(key, lang, area="whatsapp", **values)

    id_line = f"{wa('wa.patientId', id=patient_id)}\n\n" if patient_id else ""
    return (
        f"{wa('wa.rx.hello', name=patient_name)}\n\n"
        f"{id_line}"
        f"{wa('wa.rx.body', clinic=clinic_name)}"
    )


async def generate_prescription_pdf_response(
    db: AsyncSession, clinic_id: uuid.UUID, prescription_id: uuid.UUID, user_id: uuid.UUID | None = None
) -> dict[str, object]:
    """Generate the PDF and return its download path, file name and WhatsApp link."""

    if user_id is None:
        pdf_url = await generate_prescription_pdf(db, clinic_id, prescription_id)
    else:
        pdf_url = await generate_prescription_pdf(db, clinic_id, prescription_id, user_id=user_id)
    rx = await get_prescription_by_id(db, clinic_id, prescription_id)
    if not rx or not rx.patient:
        raise ValueError("Prescription not found")

    lang = patient_language(rx.patient)
    patient_name = (
        f"{rx.patient.first_name} {rx.patient.last_name}".strip()
        or label("wa.fallback.patient", lang, area="whatsapp")
    )
    clinic_name = rx.clinic.name if rx.clinic else label("wa.fallback.clinic", lang, area="whatsapp")
    patient_id = format_patient_id(
        rx.clinic.code if rx.clinic else None, rx.patient.display_number
    )
    whatsapp_link = build_whatsapp_link(
        rx.patient.phone or "", _build_prescription_message(patient_name, clinic_name, patient_id, lang)
    )

    return {
        "pdf_url": pdf_url,
        "whatsapp_link": whatsapp_link,
        "filename": prescription_pdf_filename(rx),
    }
