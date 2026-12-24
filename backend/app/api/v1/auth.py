"""
Module: auth.py
Purpose: Authentication API endpoints define karna
Yeh module user registration aur login endpoints provide karta hai.
REST API endpoints jo authentication flow handle karte hain.

API Endpoints:
- POST /api/v1/auth/register - New user registration aur clinic creation
- POST /api/v1/auth/login - User login with email/password

Response Format:
All responses ResponseEnvelope mein wrapped hote hain consistency ke liye.
"""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.dependencies import (
    AuthenticatedContextDep,
    PermissionContextDep,
    SessionDep,
)
from app.core.security import create_access_token
from app.core.rbac import CAPABILITY_REGISTRY
from app.schemas.auth import (
    RegisterRequest,
    LoginRequest,
    ChangePasswordRequest,
    WorkspaceSwitchRequest,
    TokenResponse,
    LoginCodeRequest,
    PasswordResetAvailable,
    PasswordResetConfirm,
    PasswordResetMessage,
    PasswordResetRequest,
    AuthMeResponse,
    UserInfoResponse,
    ClinicInfoResponse,
)
from app.schemas.envelope import ResponseEnvelope
from app.services import auth_service
from app.services.clinic_status import ensure_clinic_active
from app.services.login_guard import (
    client_ip,
    enforce_login_limit,
    enforce_password_change_limit,
    record_failed_password_change,
)
from app.services.credentials import (
    NO_STORE,
    add_audit,
    check_not_same_password,
    check_password_policy,
    end_old_sign_in,
)
from app.core.security import get_password_hash_async, verify_password_async
from app.models.user import User
from app.models.membership import Membership
from app.models.clinic import Clinic
from app.services import password_reset, two_step
from app.services.mail import mail_available
from app.services.two_step import record_failed_two_step
from uuid import UUID
import logging
from app.core.config import settings

logger = logging.getLogger(__name__)

# APIRouter instance jo auth endpoints organize karta hai
# Prefix: /api/v1/auth (main router mein define hota hai)
router = APIRouter()


@router.get(
    "/me",
    response_model=None,
    tags=["Authentication"],
)
async def get_me(
    perm_ctx: PermissionContextDep,
) -> dict:
    """
    Get the currently authenticated user's details, clinic branding, and full effective capabilities.
    Accessible to any active authenticated user.
    """
    capabilities = {
        key: perm_ctx.effective_scope(key).value for key in CAPABILITY_REGISTRY
    }

    active_role = perm_ctx.membership.role

    user_info = UserInfoResponse(
        id=perm_ctx.user.id,
        clinic_id=perm_ctx.clinic.id,
        email=perm_ctx.user.email,
        name_prefix=perm_ctx.user.name_prefix,
        first_name=perm_ctx.user.first_name,
        last_name=perm_ctx.user.last_name,
        role=str(active_role),
        is_active=perm_ctx.user.is_active,
        must_change_password=bool(perm_ctx.user.must_change_password),
    )

    clinic_info = {
        "id": perm_ctx.clinic.id,
        "name": perm_ctx.clinic.name,
        "slug": perm_ctx.clinic.slug,
        "code": perm_ctx.clinic.code,
        "branding_logo_url": perm_ctx.clinic.branding_logo_url,
        "branding_color": perm_ctx.clinic.branding_color,
        "address_line": perm_ctx.clinic.address_line,
        "city": perm_ctx.clinic.city,
        "state": perm_ctx.clinic.state,
        "pincode": perm_ctx.clinic.pincode,
        "phone": perm_ctx.clinic.phone,
        "email": perm_ctx.clinic.email,
        "registration_number": perm_ctx.clinic.registration_number,
        "gstin": perm_ctx.clinic.gstin,
        "authorised_person": perm_ctx.clinic.authorised_person,
    }

    return {"data": {"user": user_info, "clinic": clinic_info, "capabilities": capabilities}}


@router.post(
    "/register",
    response_model=ResponseEnvelope[TokenResponse],
    status_code=201,
    include_in_schema=False,
    tags=["Authentication"],
)
async def register(request: RegisterRequest, db: AsyncSession = Depends(get_db)):
    """
    Endpoint ka purpose: New user aur clinic ko register karna signup flow mein
    Yeh endpoint signup process handle karta hai jo:
    1. New clinic create karta hai
    2. Admin user create karta hai clinic owner ke taur par
    3. JWT token generate karta hai authentication ke liye
    
    HTTP Method: POST
    URL: /api/v1/auth/register
    Status Code: 201 CREATED (successful registration)
    
    Request Body (RegisterRequest):
    {
        "email": "admin@clinic.com",           # Admin user ka email (unique)
        "password": "SecurePassword123!",      # Strong password required
        "clinic_name": "City Medical Clinic"   # New clinic ka name
    }
    
    Response (ResponseEnvelope[TokenResponse]):
    {
        "status": "success",
        "data": {
            "access_token": "eyJhbGc...",      # JWT bearer token
            "token_type": "bearer"
        }
    }
    
    Error Responses:
    - 409 CONFLICT: Email already registered (duplicate email)
    - 400 BAD REQUEST: Invalid input format or validation failure
    - 500 INTERNAL_SERVER_ERROR: Database or server error
    
    Security Considerations:
    - Password hashing: Plain password kabhi stored nahi hota
    - Clinic isolation: New clinic automatic create hota hai
    - Admin role: First user always admin role se create hota hai
    - HTTPS required: Production mein plain HTTP allow nahi
    
    Usage Pattern:
    1. Frontend signup form fill karta hai
    2. POST request send karta hai email, password, clinic_name ke saath
    3. Backend clinic create karta hai aur admin user add karta hai
    4. JWT token return hota hai mobile/client ko
    5. Token localStorage/sessionStorage mein save hota hai
    6. Future requests ke headers mein token include hota hai
    
    Example cURL:
    curl -X POST http://localhost:8000/api/v1/auth/register \\
      -H "Content-Type: application/json" \\
      -d '{
        "email": "admin@clinic.com",
        "password": "SecurePassword123!",
        "clinic_name": "City Medical Clinic"
      }'
    """
    if not settings.SELF_SIGNUP_ENABLED:
        # AUD-04: signup is closed for launch; answer like an unknown route so
        # the endpoint cannot be probed for email enumeration.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")


    logger.info(f"Registration request received for email: {request.email}")

    try:
        # Service layer ko call karte hain registration logic ke liye
        # Service database operations handle karta hai
        token_response = await auth_service.register_user(db, request)

        # ResponseEnvelope mein wrap karte hain consistent format ke liye
        # All API responses same structure follow karte hain
        logger.info(f"User registered successfully: {request.email}")
        return ResponseEnvelope(data=token_response)

    except Exception as e:
        # Exceptions service layer se propagate hote hain
        # FastAPI automatically error responses generate karta hai
        logger.error(f"Registration failed: {str(e)}")
        raise


@router.post(
    "/login", response_model=ResponseEnvelope[TokenResponse], tags=["Authentication"]
)
async def login(
    request: LoginRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Endpoint ka purpose: Existing user ko authenticate karna login flow mein
    Yeh endpoint login process handle karta hai jo:
    1. Email se user database mein search karta hai
    2. Password verification karta hai (bcrypt comparison)
    3. JWT token generate karta hai successful auth par
    
    HTTP Method: POST
    URL: /api/v1/auth/login
    Status Code: 200 OK (successful login)
    
    Request Body (LoginRequest):
    {
        "email": "admin@clinic.com",          # Registered user email
        "password": "SecurePassword123!"      # Correct password
    }
    
    Response (ResponseEnvelope[TokenResponse]):
    {
        "status": "success",
        "data": {
            "access_token": "eyJhbGc...",    # JWT bearer token
            "token_type": "bearer"
        }
    }
    
    Error Responses:
    - 401 UNAUTHORIZED: Incorrect email or password (generic message)
    - 400 BAD REQUEST: Invalid input format
    - 500 INTERNAL_SERVER_ERROR: Database or server error
    
    Security Considerations:
    - Generic error message: "Incorrect email or password" (no user enumeration)
    - Password verification: Constant-time comparison (timing attack prevention)
    - Failed attempts logging: Security auditing ke liye
    - HTTPS required: Production mein plain HTTP allow nahi
    
    Token Usage:
    - Token response milne ke baad
    - Authorization header mein include karte hain: "Authorization: Bearer {token}"
    - Token 24 hours valid hota hai (default expiration)
    - Token refresh endpoint use karte hain expiration par (future feature)
    
    Usage Pattern:
    1. Frontend login form fill karta hai
    2. POST request send karta hai email aur password ke saath
    3. Backend email/password verify karta hai
    4. JWT token generate aur return karta hai
    5. Token client store karta hai (localStorage, sessionStorage)
    6. Protected endpoints ke liye token use karte hain
    
    Example cURL:
    curl -X POST http://localhost:8000/api/v1/auth/login \\
      -H "Content-Type: application/json" \\
      -d '{
        "email": "admin@clinic.com",
        "password": "SecurePassword123!"
      }'
    
    Example with Authorization:
    curl -X GET http://localhost:8000/api/v1/patients \\
      -H "Authorization: Bearer eyJhbGc..."
    """

    # Shared limiter first: before any password work (429 with a clear message).
    ip = client_ip(http_request)
    # The resolved IP is logged (not stored) so a deploy can be checked in the logs.
    logger.info(f"Login request received for email: {request.email}, client ip: {ip}")
    await enforce_login_limit(request.email, ip)

    try:
        # Service layer ko call karte hain authentication logic ke liye
        # Service password verification aur token generation handle karta hai
        token_response = await auth_service.login_user(db, request)

        # ResponseEnvelope mein wrap karte hain consistent format ke liye
        logger.info(f"User logged in successfully: {request.email}")
        return ResponseEnvelope(data=token_response)

    except Exception as e:
        # Exceptions service layer se propagate hote hain
        # FastAPI automatically error responses generate karta hai
        # Status only: a 400 detail can hold a sign-in challenge (AUTH-b).
        logger.error(f"Login failed: {type(e).__name__} {getattr(e, 'status_code', '')}")
        raise


@router.post("/login/code", response_model=ResponseEnvelope[TokenResponse], tags=["Authentication"])
async def login_code(
    payload: LoginCodeRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db),
):
    """AUTH-b: second step of sign-in for someone with two-step on.

    Takes the challenge from /auth/login and either the 6-digit code or one
    recovery code. A code is accepted once (users.mfa_last_step, under a row
    lock). Someone in several workspaces gets WORKSPACE_SELECTION_REQUIRED with
    a new challenge that needs no code, and posts it again with clinic_id.
    This path is public in clinic_gate: the challenge is its only credential.
    """
    claims = two_step.read_challenge(payload.challenge_token)
    remember_token, remember_until = None, None
    user_id = UUID(str(claims["sub"]))
    await two_step.enforce_limit(user_id, client_ip(http_request))

    user = await db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if not two_step.challenge_still_valid(claims, user):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "SIGN_IN_AGAIN", "message": two_step.START_AGAIN_MESSAGE},
        )

    if claims["stage"] == two_step.STAGE_CODE:
        if not two_step.key_available():
            raise HTTPException(
                status_code=503,
                detail={"code": "TWO_STEP_UNAVAILABLE", "message": two_step.UNAVAILABLE_MESSAGE},
            )
        used = None
        if payload.code:
            step = two_step.accept_code(user, payload.code)
            if step is not None:
                user.mfa_last_step = step
                used = "code"
        elif payload.recovery_code:
            if await two_step.use_recovery_code(db, user, payload.recovery_code):
                used = "recovery_code"
        if used is None:
            await record_failed_two_step(user.id, await two_step.member_clinic_ids(db, user.id))
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "TWO_STEP_CODE_INCORRECT", "message": two_step.WRONG_CODE_MESSAGE},
            )
        if used == "code" and payload.remember:
            remember_token, remember_until = two_step.make_remember_token(user)
            await two_step.audit_everywhere(
                db, user.id, "two_step_computer_remembered", actor_id=user.id,
                details={"until": remember_until.isoformat()},
            )
        if used == "recovery_code":
            await two_step.audit_everywhere(
                db, user.id, "two_step_recovery_code_used", actor_id=user.id,
                details={"codes_left": await two_step.recovery_codes_left(db, user.id)},
            )
        # Kept even if the next step asks for a workspace (that answer is an error).
        await db.commit()

    verified = two_step.make_challenge(user, two_step.STAGE_VERIFIED, step=user.mfa_last_step)
    remembered = (
        {"remember_token": remember_token, "remember_until": remember_until.isoformat()} if remember_token else None
    )
    token_response = await auth_service.issue_login_token(
        db, user, payload.clinic_id, verified_challenge=verified, extra_detail=remembered
    )
    if remember_token:
        token_response.remember_token = remember_token
        token_response.remember_until = remember_until
    return ResponseEnvelope(data=token_response)


@router.post("/switch-workspace", response_model=ResponseEnvelope[TokenResponse])
async def switch_workspace(
    payload: WorkspaceSwitchRequest,
    auth_context: AuthenticatedContextDep,
    db: SessionDep,
) -> ResponseEnvelope[TokenResponse]:
    membership = await db.scalar(
        select(Membership).where(
            Membership.user_id == auth_context.user.id,
            Membership.clinic_id == payload.clinic_id,
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of the requested workspace",
        )

    await ensure_clinic_active(db, membership.clinic_id)

    token = create_access_token(
        subject=auth_context.user.id,
        clinic_id=str(membership.clinic_id),
        role=membership.role.value,
        token_version=auth_context.user.token_version,
    )
    clinic = await db.get(Clinic, membership.clinic_id)
    return ResponseEnvelope(
        data=TokenResponse(
            access_token=token,
            must_change_password=bool(auth_context.user.must_change_password),
            two_step_setup_required=bool(
                clinic is not None and two_step.setup_required(auth_context.user, clinic, membership.role)
            ),
        )
    )


@router.post(
    "/change-password",
    response_model=ResponseEnvelope[TokenResponse],
    tags=["Authentication"],
)
async def change_password(
    payload: ChangePasswordRequest,
    http_request: Request,
    auth_context: AuthenticatedContextDep,
    db: SessionDep,
) -> ResponseEnvelope[TokenResponse]:
    """D-045: the signed-in person replaces their own password.

    Needs the current password (the temporary one at first sign-in). The new
    password must be at least 10 characters, not the email and not the old
    password (422 PASSWORD_POLICY). On success must_change_password is cleared,
    token_version is raised (every other session of this account ends) and
    fresh tokens for this session come back.
    """
    # Policy errors first and without counting: fixing a rejected password is not an attack.
    check_password_policy(new_password=payload.new_password, email=auth_context.user.email)

    ip = client_ip(http_request)
    await enforce_password_change_limit(auth_context.user.id, ip)

    # Lock the row so two calls at once cannot both pass the current-password
    # check. NO KEY UPDATE (key_share=True): the failed-attempt audit below is
    # written from a second session whose foreign key to users must not wait on us.
    user = await db.scalar(
        select(User)
        .where(User.id == auth_context.user.id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User is None")

    if not await verify_password_async(payload.current_password, user.password_hash):
        await record_failed_password_change(user.id, auth_context.clinic.id)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "CURRENT_PASSWORD_INCORRECT",
                "message": "The current password is not correct.",
            },
        )

    check_not_same_password(
        new_password=payload.new_password, current_password=payload.current_password
    )

    forced = bool(user.must_change_password)
    user.password_hash = await get_password_hash_async(payload.new_password)
    user.must_change_password = False
    user.token_version = int(user.token_version or 0) + 1
    await end_old_sign_in(db, user.id)
    add_audit(
        db,
        clinic_id=auth_context.clinic.id,
        user_id=user.id,
        action="password_change",
        entity_id=user.id,
        details={"forced_first_change": forced},
    )
    await db.commit()

    token = create_access_token(
        subject=user.id,
        clinic_id=str(auth_context.clinic.id),
        role=auth_context.membership.role.value,
        token_version=user.token_version,
    )
    return ResponseEnvelope(
        data=TokenResponse(
            access_token=token,
            must_change_password=False,
            two_step_setup_required=two_step.setup_required(
                user, auth_context.clinic, auth_context.membership.role
            ),
        )
    )


@router.get(
    "/password-reset/available",
    response_model=ResponseEnvelope[PasswordResetAvailable],
    tags=["Authentication"],
)
async def password_reset_available(response: Response) -> ResponseEnvelope[PasswordResetAvailable]:
    """MAIL-a: whether the sign-in page may offer "Forgot password?"."""
    response.headers.update(NO_STORE)
    return ResponseEnvelope(data=PasswordResetAvailable(available=mail_available()))


@router.post(
    "/password-reset/request",
    response_model=ResponseEnvelope[PasswordResetMessage],
    tags=["Authentication"],
)
async def password_reset_request(
    payload: PasswordResetRequest,
    http_request: Request,
    response: Response,
    background: BackgroundTasks,
) -> ResponseEnvelope[PasswordResetMessage]:
    """MAIL-a: ask for a link by email. The answer is the same for every email.

    No database session here: the account is looked up only after the response.
    """
    password_reset.ensure_mail_on()
    await password_reset.enforce_request_limit(payload.email, client_ip(http_request))
    background.add_task(password_reset.send_reset_link, str(payload.email))
    response.headers.update(NO_STORE)
    return ResponseEnvelope(data=PasswordResetMessage(message=password_reset.REQUEST_MESSAGE))


@router.post(
    "/password-reset/confirm",
    response_model=ResponseEnvelope[PasswordResetMessage],
    tags=["Authentication"],
)
async def password_reset_confirm(
    payload: PasswordResetConfirm,
    http_request: Request,
    response: Response,
    db: SessionDep,
) -> ResponseEnvelope[PasswordResetMessage]:
    """MAIL-a: choose a new password with the link. Gives no sign-in token, so
    two-step sign-in is still asked at the next sign-in."""
    password_reset.ensure_mail_on()
    await password_reset.enforce_confirm_limit(client_ip(http_request))
    await password_reset.confirm_reset(db, token=payload.token, new_password=payload.new_password)
    response.headers.update(NO_STORE)
    return ResponseEnvelope(data=PasswordResetMessage(message=password_reset.CONFIRM_MESSAGE))
