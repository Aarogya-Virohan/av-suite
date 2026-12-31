"""
Module: router.py
Purpose: API V1 endpoints ko consolidate aur organize karna.
"""

from fastapi import APIRouter
from app.api.v1 import (
    auth,
    platform_auth,
    platform_api,
    platform_clinic_admin,
    platform_two_step,
    platform_store,
    platform_payments,
    two_step_login,
    exercises,
    exercise_templates,
    condition_lists,
    patients,
    prescriptions,
    leads,
    appointments,
    billing,
    booking,
    documents,
    treatments,
    assessments,
    audit,
    recycle_bin,
    settings,
    analytics,
    users,
    marketplace,
    marketplace_store,
    me,
    psychosocial,
    screener,
    i18n,
    posture,
<<<<<<< HEAD
    aether,
=======
    subscription_invoices,
>>>>>>> origin/dev
    subscriptions,
    # memory,
)
import logging

logger = logging.getLogger(__name__)

api_router = APIRouter()
api_router.include_router(platform_api.router, prefix="/platform", tags=["Platform API"])
api_router.include_router(platform_clinic_admin.router, prefix="/platform", tags=["Platform API"])
api_router.include_router(platform_auth.router, prefix="/platform", tags=["Platform authentication"])
api_router.include_router(platform_two_step.router, prefix="/platform", tags=["Platform API"])
api_router.include_router(platform_store.router, prefix="/platform/store", tags=["Platform API"])
<<<<<<< HEAD
api_router.include_router(aether.router, prefix="/aether", tags=["AI Assistant"])
api_router.include_router(aether.platform_router, prefix="/platform", tags=["Platform API"])
=======
api_router.include_router(platform_payments.router, prefix="/platform/payments", tags=["Platform API"])
>>>>>>> origin/dev

# --- Existing routers (unchanged) ---
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(two_step_login.router, prefix="/two-step", tags=["Two-step sign-in"])
api_router.include_router(exercises.router, prefix="/exercises", tags=["Exercises"])
api_router.include_router(
    exercise_templates.router, prefix="/exercise-templates", tags=["Exercise templates"]
)
api_router.include_router(condition_lists.router, prefix="/condition-lists", tags=["Ready lists"])
api_router.include_router(patients.router, prefix="/patients", tags=["Patients"])
api_router.include_router(posture.router, prefix="/posture", tags=["posture"])
api_router.include_router(
    prescriptions.router, prefix="/prescriptions", tags=["Prescriptions"]
)

# --- New CRM routers: paths start empty (""), so they need an explicit prefix ---
api_router.include_router(leads.router, prefix="/leads", tags=["Leads"])
api_router.include_router(
    appointments.router, prefix="/appointments", tags=["Appointments"]
)
api_router.include_router(treatments.router, prefix="/treatments", tags=["Treatments"])
api_router.include_router(
    assessments.router, prefix="/assessments", tags=["Assessments"]
)
api_router.include_router(users.router, prefix="/users", tags=["Users"])

# --- New CRM routers: paths already include their own full resource path, NO extra prefix ---
api_router.include_router(billing.router, tags=["Billing"])
api_router.include_router(booking.router, tags=["Booking"])
api_router.include_router(documents.router, tags=["Documents"])
api_router.include_router(audit.router, tags=["Audit"])
api_router.include_router(recycle_bin.router, tags=["Recycle Bin"])
api_router.include_router(settings.router, tags=["Settings"])
api_router.include_router(analytics.router, tags=["Analytics"])
api_router.include_router(
    marketplace.router, prefix="/marketplace", tags=["Marketplace"]
)
api_router.include_router(
    marketplace_store.router, prefix="/marketplace/public/store", tags=["Marketplace store (public)"]
)
api_router.include_router(i18n.router, tags=["Patient texts (public)"])
api_router.include_router(me.router, tags=["Platform Context"])
api_router.include_router(psychosocial.router, tags=["Psychosocial Screening"])
api_router.include_router(screener.router, tags=["Psychosocial Screening (public)"])
api_router.include_router(subscriptions.router, prefix="/subscriptions", tags=["Subscriptions"])
api_router.include_router(subscription_invoices.router, prefix="/subscriptions", tags=["Subscriptions"])
# api_router.include_router(memory.router, prefix="/memory", tags=["Memory"])

logger.info("All API v1 routers registered (existing + CRM)")
