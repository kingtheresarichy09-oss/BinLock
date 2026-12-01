import os
import hashlib
import secrets

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db

from app.models import (
    User,
    Organisation,
    PasswordResetToken,
)

from app.schemas import (
    UserRegister,
    UserResponse,
    UserLogin,
    PasswordResetRequest,
    PasswordResetConfirm,
    ProfileUpdate,
)

from app.security import (
    hash_password,
    verify_password,
    generate_verification_token,
    hash_verification_token,
    get_verification_expiry,
    create_access_token,
)

from app.email_service import (
    create_verification_email,
    create_password_reset_email,
)

from app.email_sender import send_email

from app.dependencies import (
    get_current_user,
    require_admin,
)


BASE_URL = os.getenv(
    "BINLOCK_BASE_URL",
    "http://127.0.0.1:8000",
).rstrip("/")

FRONTEND_URL = os.getenv(
    "FRONTEND_URL",
    "http://localhost:5173",
).rstrip("/")


def _utc_now():
    return datetime.now(timezone.utc)


def _token_hash(token: str) -> str:
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value



BASE_URL = os.getenv(
    "BINLOCK_BASE_URL",
    "http://127.0.0.1:8000"
).rstrip("/")


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED
)
def register_user(
    user_data: UserRegister,
    db: Session = Depends(get_db)
):
    existing_user = db.query(User).filter(
        User.email == user_data.email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists."
        )

    hashed_password = hash_password(user_data.password)

    verification_token = generate_verification_token()

    token_hash = hash_verification_token(verification_token)

    token_expiry = get_verification_expiry()

    verification_link = (
        f"{BASE_URL}/auth/verify-email?token={verification_token}"
    )

    email_message = create_verification_email(
        user_data.email,
        verification_link
    )

    account_name = (
        user_data.full_name
        if user_data.customer_type == "household"
        else user_data.contact_person
    )

    new_user = User(
        full_name=account_name,
        email=user_data.email,
        address=user_data.address,
        number_of_occupants=(
            user_data.number_of_occupants
            if user_data.customer_type == "household"
            else None
        ),
        customer_type=user_data.customer_type,
        hashed_password=hashed_password,
        role="user",
        is_active=False,
        is_verified=False,
        verification_token_hash=token_hash,
        verification_token_expires_at=token_expiry
    )

    db.add(new_user)
    db.flush()

    if user_data.customer_type == "organisation":
        new_organisation = Organisation(
            owner_user_id=new_user.id,
            organisation_name=user_data.organisation_name,
            registration_number=user_data.registration_number,
            industry=user_data.industry,
            contact_person=user_data.contact_person,
            email=user_data.email,
            phone=user_data.phone,
            address=user_data.address,
            estimated_monthly_waste_kg=(
                int(user_data.estimated_monthly_waste_kg)
                if user_data.estimated_monthly_waste_kg is not None
                else None
            ),
            service_requirements=user_data.service_requirements,
            status="pending"
        )

        db.add(new_organisation)

    db.commit()
    db.refresh(new_user)

    send_email(email_message)

    return new_user


@router.post("/resend-verification")
def resend_verification_email(
    email: str,
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(
        User.email == email
    ).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Account not found."
        )

    if user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email has already been verified."
        )

    verification_token = generate_verification_token()

    user.verification_token_hash = hash_verification_token(
        verification_token
    )

    user.verification_token_expires_at = get_verification_expiry()

    verification_link = (
        f"{BASE_URL}/auth/verify-email?token={verification_token}"
    )

    email_message = create_verification_email(
        user.email,
        verification_link
    )

    db.commit()
    send_email(email_message)

    return {
        "message": "A new verification email has been sent."
    }


@router.get("/verify-email")
def verify_email(
    token: str,
    db: Session = Depends(get_db)
):
    token_hash = hash_verification_token(token)

    user = db.query(User).filter(
        User.verification_token_hash == token_hash
    ).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid verification token."
        )

    if user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email has already been verified."
        )

    if (
        user.verification_token_expires_at is None
        or user.verification_token_expires_at < datetime.now(timezone.utc)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification token has expired."
        )

    user.is_verified = True
    user.is_active = True
    user.verification_token_hash = None
    user.verification_token_expires_at = None

    db.commit()

    return {
        "message": "Email verified successfully. Your BinLock account is now active."
    }


@router.post("/login")
def login_user(
    user_data: UserLogin,
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(
        User.email == user_data.email
    ).first()

    if not user or not verify_password(
        user_data.password,
        user.hashed_password
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"}
        )

    if not user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email before logging in."
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is inactive."
        )

    access_token = create_access_token(user.id)

    return {
        "access_token": access_token,
        "token_type": "bearer"
    }


@router.get("/me", response_model=UserResponse)
def get_my_profile(
    current_user: User = Depends(get_current_user)
):
    return current_user


@router.patch("/me", response_model=UserResponse)
def update_my_profile(
    profile_data: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    updates = profile_data.model_dump(exclude_unset=True)

    if not updates:
        raise HTTPException(
            status_code=400,
            detail="Provide at least one profile field to update.",
        )

    if "full_name" in updates and not updates["full_name"]:
        raise HTTPException(
            status_code=400,
            detail="Full name cannot be empty.",
        )

    if "address" in updates and not updates["address"]:
        raise HTTPException(
            status_code=400,
            detail="Address cannot be empty.",
        )

    if (
        current_user.customer_type != "household"
        and "number_of_occupants" in updates
    ):
        raise HTTPException(
            status_code=400,
            detail="Occupant count is only applicable to household accounts.",
        )

    for field, value in updates.items():
        setattr(current_user, field, value)

    db.commit()
    db.refresh(current_user)

    return current_user


@router.post("/forgot-password")
def request_password_reset(
    request_data: PasswordResetRequest,
    db: Session = Depends(get_db),
):
    generic_message = (
        "If an active account exists for that email, "
        "password-reset instructions have been sent."
    )

    user = db.query(User).filter(
        User.email == request_data.email
    ).first()

    if user and user.is_active and user.is_verified:

        now = _utc_now()

        outstanding_tokens = db.query(
            PasswordResetToken
        ).filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        ).all()

        for old_token in outstanding_tokens:
            old_token.used_at = now

        raw_token = secrets.token_urlsafe(32)

        reset_record = PasswordResetToken(
            user_id=user.id,
            token_hash=_token_hash(raw_token),
            expires_at=now + timedelta(minutes=30),
        )

        db.add(reset_record)
        db.commit()

        reset_link = (
            f"{FRONTEND_URL}/reset-password?token={raw_token}"
        )

        try:
            email_message = create_password_reset_email(
                user.email,
                reset_link,
            )

            send_email(email_message)

        except Exception:
            raise HTTPException(
                status_code=503,
                detail=(
                    "Password-reset email could not be sent. "
                    "Please try again later."
                ),
            )

    return {"message": generic_message}


@router.post("/reset-password")
def reset_password(
    reset_data: PasswordResetConfirm,
    db: Session = Depends(get_db),
):
    token_record = db.query(
        PasswordResetToken
    ).filter(
        PasswordResetToken.token_hash
        == _token_hash(reset_data.token),

        PasswordResetToken.used_at.is_(None),
    ).first()

    if (
        not token_record
        or _as_utc(token_record.expires_at) <= _utc_now()
    ):
        raise HTTPException(
            status_code=400,
            detail="Password-reset link is invalid or has expired.",
        )

    user = db.query(User).filter(
        User.id == token_record.user_id
    ).first()

    if not user:
        raise HTTPException(
            status_code=400,
            detail="Password-reset link is invalid or has expired.",
        )

    user.hashed_password = hash_password(
        reset_data.new_password
    )

    now = _utc_now()

    token_record.used_at = now

    other_tokens = db.query(
        PasswordResetToken
    ).filter(
        PasswordResetToken.user_id == user.id,
        PasswordResetToken.id != token_record.id,
        PasswordResetToken.used_at.is_(None),
    ).all()

    for other_token in other_tokens:
        other_token.used_at = now

    db.commit()

    return {
        "message": (
            "Your password has been reset successfully. "
            "You can now log in with your new password."
        )
    }


@router.get("/admin-check")
def admin_check(
    current_user: User = Depends(require_admin)
):
    return {
        "message": "Administrator access granted.",
        "admin": current_user.full_name,
        "role": current_user.role
    }
