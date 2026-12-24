"""
Module: auth_service.py
Purpose: User authentication business logic operations
Yeh module user registration, login, aur token generation logic handle karta hai.
Authentication system ke core operations yahan centralized hain.

Key Components:
- register_user: New user aur clinic create karta hai
- login_user: Email/password verification aur token generation
- TokenResponse: Authentication ka successful response

Security Considerations:
- Password hashing: Plain passwords kabhi stored nahi hote
- JWT tokens: Stateless authentication taaki scalability ho
- Error messages: Generic error messages security leak prevent karte hain
- Clinic isolation: Multi-tenant separation ensure karta hai
"""

from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.future import select
from fastapi import HTTPException, status
from app.models.clinic import Clinic
from app.models.marketplace_store import LoginInvite
from app.models.membership import Membership
from app.models.user import User
from app.services import two_step
from app.enums.organization import OrganizationRole
from app.models.organization import OrganizationMembership
from app.enums.user import UserRole
from app.schemas.auth import RegisterRequest, LoginRequest, TokenResponse
from app.core.security import (
    create_access_token,
    get_password_hash_async,
    verify_password_async,
)
from app.services.login_guard import record_failed_login
from app.services.product_entitlements import ensure_crm_entitlement
from app.services.clinic_status import ensure_clinic_active
from app.services.usage_events import record_usage
from app.exceptions import BaseAppException
import logging
import uuid

logger = logging.getLogger(__name__)


async def register_user(db: AsyncSession, request: RegisterRequest) -> TokenResponse:
    """
    Function ka purpose: New user aur clinic ko register karna
    Yeh function signup flow handle karta hai - new clinic create karta hai,
    admin user add karta hai, aur authentication token return karta hai.

    Input:
    - db (AsyncSession): Database session connection
    - request (RegisterRequest): User registration details
      - email: User email (unique identifier)
      - password: Plain password (hash mein convert hoga)
      - clinic_name: Naye clinic ka name

    Output: TokenResponse
    - access_token: JWT token authentication ke liye

    Error:
    - HTTPException 409: Email already registered hai (duplicate email)
    - HTTPException 500: Database transaction failure

    Business Logic Flow:
    1. Email uniqueness check - duplicate registration prevent karte hain
    2. Clinic creation - naya clinic record create karte hain
    3. Admin user creation - clinic owner user banate hain
    4. Token generation - authentication token issue karte hain

    Security Notes:
    - Password immediately hash ho jata hai (plain text kabhi save nahi hota)
    - Clinic automatically create hota hai (admin user = clinic owner)
    - First user hamesha admin role se create hota hai
    - Token 24 hours validity se create hota hai (default)

    Transaction Handling:
    - flush() use karte hain clinic ID get karne ke liye
    - commit() transaction finalize karte hain
    - Agar koi error aaye to transaction automatically rollback hota hai

    Usage:
    request = RegisterRequest(
        email="user@hospital.com",
        password="SecurePassword123!",
        clinic_name="City Medical Clinic"
    )
    token_response = await register_user(db, request)
    return token_response
    """

    try:
        logger.info(f"Attempting registration for email: {request.email}")

        # Email uniqueness validation
        # Duplicate email check karte hain database mein
        # Yeh prevent karta hai multiple accounts same email se
        result = await db.execute(select(User).where(User.email == request.email))
        if result.scalars().first():
            logger.warning(
                f"Registration failed: Email already exists - {request.email}"
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
            )

        # Create new clinic
        # Clinic naya user ke liye naya clinic create karta hai
        # Multi-tenant architecture: Har clinic isolated data rakhta hai
        new_clinic = Clinic(name=request.clinic_name)
        db.add(new_clinic)

        # flush() call karte hain clinic ID get karne ke liye
        # Flush: Database mein temporary add karta hai ID generation ke liye
        # Commit nahi karte, sirf ID generate karne ke liye
        await db.flush()
        logger.info(f"New clinic created with ID: {new_clinic.id}")

        # Create admin user
        # First user always admin role se create hota hai
        # User clinic owner = admin user
        # Password immediately hash ho jata hai security ke liye
        new_user = User(
            clinic_id=new_clinic.id,
            email=request.email,
            password_hash=await get_password_hash_async(
                request.password
            ),  # Hash karte hain, plain nahi store
            role=UserRole.ADMIN,  # First user = admin
            first_name=request.first_name,
            last_name=request.last_name,
        )
        db.add(new_user)
        await db.flush()

        membership = Membership(
            user_id=new_user.id, clinic_id=new_clinic.id, role=UserRole.ADMIN
        )
        organization_membership = OrganizationMembership(
            user_id=new_user.id,
            organization_id=new_clinic.organization_id,
            role=OrganizationRole.ORG_OWNER,
        )
        db.add_all([membership, organization_membership])
        await db.flush()
        await ensure_crm_entitlement(db, new_clinic.id)

        # commit() transaction finalize karte hain
        # Database mein permanent add hota hai clinic aur user
        await db.commit()

        # refresh() user ko latest database values se load karte hain
        # ID aur other auto-generated fields ensure karte hain
        await db.refresh(new_user)
        logger.info(f"User registered successfully: {new_user.id}")

        # Generate JWT token
        # Token user authentication ke liye issue karte hain
        # Subject: User ID, Clinic ID, aur Role token mein include hote hain
        access_token = create_access_token(
            subject=new_user.id,
            clinic_id=str(new_clinic.id),
            role=UserRole.ADMIN.value,
        )

        logger.info(f"Access token generated for new user: {new_user.id}")
        return TokenResponse(access_token=access_token)

    except HTTPException:
        # Already processed exceptions ko re-raise karte hain
        raise
    except Exception as e:
        # Unexpected errors ko log karte hain
        logger.error(f"Registration error: {str(e)}")
        await db.rollback()  # Transaction rollback karte hain
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registration failed",
        )


async def issue_login_token(
    db: AsyncSession,
    user: User,
    clinic_id,
    *,
    verified_challenge: str | None = None,
    extra_detail: dict | None = None,
) -> TokenResponse:
    """Workspace choice and access token, after the password (and the code when
    two-step is on). verified_challenge goes with the workspace list so someone
    in several workspaces does not type the code again."""
    memberships = (
        await db.scalars(
            select(Membership)
            .where(Membership.user_id == user.id)
            .order_by(Membership.created_at, Membership.clinic_id)
        )
    ).all()
    if not memberships:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This account has no workspace memberships",
        )

    active_membership = None
    if clinic_id is not None:
        active_membership = next(
            (m for m in memberships if m.clinic_id == clinic_id), None
        )
        if active_membership is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not a member of the requested workspace",
            )
    elif len(memberships) == 1:
        active_membership = memberships[0]
    else:
        workspaces = []
        for membership in memberships:
            clinic = await db.get(Clinic, membership.clinic_id)
            if clinic:
                workspaces.append({"clinic_id": str(clinic.id), "name": clinic.name, "role": membership.role.value})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "WORKSPACE_SELECTION_REQUIRED",
                "message": "Select a workspace to continue.",
                "workspaces": workspaces,
                **({"challenge_token": verified_challenge} if verified_challenge else {}),
                **(extra_detail or {}),
            },
        )

    await ensure_clinic_active(db, active_membership.clinic_id)

    access_token = create_access_token(
        subject=user.id,
        clinic_id=str(active_membership.clinic_id),
        role=active_membership.role.value,
        token_version=user.token_version,
    )

    clinic = await db.get(Clinic, active_membership.clinic_id)
    if clinic is not None:
        await record_usage(db, clinic, user.id, "platform", "login")
    logger.info(f"Successful login for user: {user.id}")
    return TokenResponse(
        access_token=access_token,
        must_change_password=bool(user.must_change_password),
        two_step_setup_required=bool(
            clinic is not None and two_step.setup_required(user, clinic, active_membership.role)
        ),
    )



async def login_user(db: AsyncSession, request: LoginRequest) -> TokenResponse:
    """
    Function ka purpose: Existing user ko authenticate karna aur token issue karna
    Yeh function login flow handle karta hai - email/password verify karta hai,
    credentials match hone par JWT token return karta hai.

    Input:
    - db (AsyncSession): Database session connection
    - request (LoginRequest): Login credentials
      - email: User email address
      - password: Plain password (comparison ke liye)

    Output: TokenResponse
    - access_token: JWT token authentication ke liye

    Error:
    - HTTPException 401: Incorrect email or password (combined message)

    Authentication Flow:
    1. Email se user database mein search karte hain
    2. Password verification (bcrypt constant-time comparison)
    3. Token generation successful credentials par

    Security Notes:
    - Generic error message (email OR password) - specific info leak prevent karte hain
    - Password hashing: Plain password bytes convert karke compare karte hain
    - Constant-time comparison: Timing attacks prevent karte hain
    - Failed login attempt log hota hai security auditing ke liye

    Token Generation:
    - Subject: User ID (who is logging in)
    - Clinic ID: User's clinic association (multi-tenant)
    - Role: User's access level (authorization)

    Usage:
    request = LoginRequest(
        email="user@hospital.com",
        password="SecurePassword123!"
    )
    token_response = await login_user(db, request)
    return token_response
    """

    try:
        logger.info(f"Login attempt for email: {request.email}")

        # Email se user fetch karte hain
        # Database query execute karte hain email match par
        # D-045: the login ID is the person's email, lower-cased when an owner is
        # created, so a phone that capitalises the first letter must still match.
        # An exact-case match wins if two old accounts differ only by case.
        typed_email = str(request.email).strip()
        result = await db.execute(
            select(User)
            .where(func.lower(User.email) == typed_email.lower())
            .order_by((User.email == typed_email).desc(), User.created_at, User.id)
        )
        user = result.scalars().first()

        # Password verification aur user existence check
        # Dono checks combined error message se (no info leakage)
        # verify_password: Bcrypt constant-time comparison
        # Off the event loop: bcrypt takes ~0.3 s of CPU (report E2).
        if not user or not await verify_password_async(request.password, user.password_hash):
            logger.warning(f"Failed login attempt for email: {request.email}")
            if user is not None:
                clinic_ids = list(
                    (
                        await db.scalars(
                            select(Membership.clinic_id)
                            .where(Membership.user_id == user.id)
                            .order_by(Membership.created_at, Membership.clinic_id)
                        )
                    ).all()
                )
                await record_failed_login(user.id, request.email, clinic_ids)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect email or password",  # Generic message - no specificity
            )

        # AUTH-b: a switched-off account stops here, before any second step.
        if not user.is_active:
            logger.warning(f"Login attempt for inactive account: {user.id}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect email or password",
            )

        # MAIL-b: a mailed temporary password works for 72 hours. Only a person
        # who still has to choose their own password can have such a limit; no
        # row = no limit (a password given by an admin or by AV support).
        if user.must_change_password:
            expires_at = await db.scalar(
                select(LoginInvite.expires_at).where(LoginInvite.user_id == user.id)
            )
            if expires_at is not None and expires_at < datetime.now(timezone.utc):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={
                        "code": "TEMP_PASSWORD_EXPIRED",
                        "message": 'This temporary password has expired. Use "Forgot password?" on the'
                        " CRM sign-in page, or contact AV support.",
                    },
                )

        # AUTH-b: two-step on -> no access token yet and no workspace list, only a
        # short challenge for the code step (POST /auth/login/code). 400 with a
        # code and a calm message, like WORKSPACE_SELECTION_REQUIRED, so an older
        # login page shows the message instead of breaking.
        # AUTH-b: this computer was remembered by this same person (30 days,
        # ended by a password change, a reset or a new phone): the code is
        # skipped. The password above was still checked.
        if user.mfa_enabled and two_step.remember_token_valid(request.remember_token, user):
            return await issue_login_token(db, user, request.clinic_id)

        if user.mfa_enabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "TWO_STEP_CODE_REQUIRED",
                    "message": "This account uses two-step sign-in. Please sign in from the AV Suite home page.",
                    "challenge_token": two_step.make_challenge(user, two_step.STAGE_CODE),
                },
            )

        return await issue_login_token(db, user, request.clinic_id)
    except HTTPException:
        # Already processed exceptions ko re-raise karte hain
        raise
    except BaseAppException:
        raise
    except Exception as e:
        # Unexpected errors ko log karte hain
        logger.error(f"Login error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Login failed"
        )
