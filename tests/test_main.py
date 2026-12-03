from app.models import User


def test_home_endpoint(client):
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {
        "message": "Welcome to BinLock API",
        "status": "running",
    }


def test_household_registration(client, db_session, monkeypatch):
    from app.routers import auth

    monkeypatch.setattr(
        auth,
        "create_verification_email",
        lambda recipient, link: None,
    )

    monkeypatch.setattr(
        auth,
        "send_email",
        lambda message: None,
    )

    payload = {
        "customer_type": "household",
        "full_name": "Test Resident",
        "email": "resident@example.com",
        "password": "TestPassword123!",
        "address": "12 Test Street, Lagos",
        "number_of_occupants": 4,
    }

    response = client.post("/auth/register", json=payload)

    assert response.status_code == 201
    assert response.json()["email"] == payload["email"]
    assert response.json()["is_verified"] is False

    saved_user = (
        db_session.query(User)
        .filter(User.email == payload["email"])
        .first()
    )

    assert saved_user is not None
    assert saved_user.is_active is False
    assert saved_user.is_verified is False
    assert saved_user.full_name == "Test Resident"
    assert saved_user.number_of_occupants == 4
    assert saved_user.customer_type == "household"
    assert saved_user.hashed_password != payload["password"]
    assert saved_user.verification_token_hash is not None


def test_duplicate_registration_returns_409(client, monkeypatch):
    from app.routers import auth

    monkeypatch.setattr(
        auth,
        "create_verification_email",
        lambda recipient, link: None,
    )

    monkeypatch.setattr(
        auth,
        "send_email",
        lambda message: None,
    )

    payload = {
        "customer_type": "household",
        "full_name": "Test Resident",
        "email": "duplicate@example.com",
        "password": "TestPassword123!",
        "address": "12 Test Street, Lagos",
        "number_of_occupants": 4,
    }

    first_response = client.post("/auth/register", json=payload)
    second_response = client.post("/auth/register", json=payload)

    assert first_response.status_code == 201
    assert second_response.status_code == 409


def test_household_registration_rejects_missing_details(client):
    payload = {
        "customer_type": "household",
        "email": "incomplete@example.com",
        "password": "TestPassword123!",
        "address": "12 Test Street, Lagos",
    }

    response = client.post("/auth/register", json=payload)

    assert response.status_code == 422


def test_organisation_registration(client, db_session, monkeypatch):
    from app.routers import auth
    from app.models import Organisation

    monkeypatch.setattr(
        auth,
        "create_verification_email",
        lambda recipient, link: None,
    )

    monkeypatch.setattr(
        auth,
        "send_email",
        lambda message: None,
    )

    payload = {
        "customer_type": "organisation",
        "email": "office@example.com",
        "password": "TestPassword123!",
        "address": "25 Business Avenue, Lagos",
        "organisation_name": "Test Solutions Ltd",
        "contact_person": "Test Manager",
        "phone": "08012345678",
    }

    response = client.post("/auth/register", json=payload)

    assert response.status_code == 201
    assert response.json()["email"] == payload["email"]

    saved_organisation = (
        db_session.query(Organisation)
        .filter(
            Organisation.organisation_name
            == payload["organisation_name"]
        )
        .first()
    )

    assert saved_organisation is not None
    assert saved_organisation.status == "pending"


def test_login_rejects_invalid_credentials(client):
    payload = {
        "email": "unknown@example.com",
        "password": "WrongPassword123!",
    }

    response = client.post("/auth/login", json=payload)

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password."


def test_unverified_user_cannot_login(client, monkeypatch):
    from app.routers import auth

    monkeypatch.setattr(
        auth,
        "create_verification_email",
        lambda recipient, link: None,
    )

    monkeypatch.setattr(
        auth,
        "send_email",
        lambda message: None,
    )

    registration_payload = {
        "customer_type": "household",
        "full_name": "Unverified Resident",
        "email": "unverified@example.com",
        "password": "TestPassword123!",
        "address": "15 Test Street, Lagos",
        "number_of_occupants": 3,
    }

    registration_response = client.post(
        "/auth/register",
        json=registration_payload,
    )

    assert registration_response.status_code == 201

    login_response = client.post(
        "/auth/login",
        json={
            "email": registration_payload["email"],
            "password": registration_payload["password"],
        },
    )

    assert login_response.status_code == 403
    assert login_response.json()["detail"] == (
        "Please verify your email before logging in."
    )


def test_verified_user_can_login(client, db_session, monkeypatch):
    from app.routers import auth
    from app.models import User
    from app.security import hash_password

    user = User(
        full_name="Verified Resident",
        email="verified@example.com",
        hashed_password=hash_password("TestPassword123!"),
        address="20 Test Street, Lagos",
        number_of_occupants=2,
        customer_type="household",
        is_verified=True,
        is_active=True,
    )

    db_session.add(user)
    db_session.commit()

    response = client.post(
        "/auth/login",
        json={
            "email": "verified@example.com",
            "password": "TestPassword123!",
        },
    )

    assert response.status_code == 200
    assert "access_token" in response.json()
    assert response.json()["token_type"] == "bearer"


def test_authenticated_user_can_view_profile(client, db_session):
    from app.models import User
    from app.security import hash_password, create_access_token

    user = User(
        full_name="Profile Test Resident",
        email="profile@example.com",
        hashed_password=hash_password("TestPassword123!"),
        address="30 Test Street, Lagos",
        number_of_occupants=3,
        customer_type="household",
        is_verified=True,
        is_active=True,
    )

    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    token = create_access_token(user.id)

    response = client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == user.email
    assert response.json()["full_name"] == user.full_name


def test_user_cannot_view_profile_without_token(client):
    response = client.get("/auth/me")

    assert response.status_code == 401


def test_regular_user_cannot_access_admin_check(client, db_session):
    from app.models import User
    from app.security import hash_password, create_access_token

    user = User(
        full_name="Regular Resident",
        email="regular@example.com",
        hashed_password=hash_password("TestPassword123!"),
        address="40 Test Street, Lagos",
        number_of_occupants=2,
        customer_type="household",
        role="user",
        is_verified=True,
        is_active=True,
    )

    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    token = create_access_token(user.id)

    response = client.get(
        "/auth/admin-check",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403

def test_admin_can_access_admin_check(client, db_session):
    from app.models import User
    from app.security import hash_password, create_access_token

    admin = User(
        full_name="BinLock Admin",
        email="admin@example.com",
        hashed_password=hash_password("AdminPassword123!"),
        address="10 Admin Street, Lagos",
        number_of_occupants=1,
        customer_type="household",
        role="admin",
        is_verified=True,
        is_active=True,
    )

    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)

    token = create_access_token(admin.id)

    response = client.get(
        "/auth/admin-check",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Administrator access granted."
    assert response.json()["role"] == "admin"

def test_invalid_token_cannot_access_profile(client):
    response = client.get(
        "/auth/me",
        headers={"Authorization": "Bearer invalid.token.value"},
    )

    assert response.status_code == 401

def test_regular_user_cannot_approve_organisation(client, db_session):
    from app.models import User, Organisation
    from app.security import hash_password, create_access_token

    user = User(
        full_name="Regular Resident",
        email="resident@example.com",
        hashed_password=hash_password("TestPassword123!"),
        address="40 Test Street, Lagos",
        number_of_occupants=2,
        customer_type="household",
        role="user",
        is_verified=True,
        is_active=True,
    )

    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    organisation = Organisation(
    owner_user_id=user.id,
    organisation_name="Test Organisation",
    contact_person="Test Contact",
    email="organisation@example.com",
    phone="08012345678",
    address="20 Business Street, Lagos",
    status="pending",
)


    db_session.add(organisation)
    db_session.commit()
    db_session.refresh(organisation)

    token = create_access_token(user.id)

    response = client.patch(
        f"/organisations/{organisation.id}/status",
        json={"status": "approved"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403
    assert organisation.status == "pending"

def test_admin_can_approve_organisation(client, db_session):
    from app.models import User, Organisation
    from app.security import hash_password, create_access_token

    admin = User(
        full_name="BinLock Admin",
        email="admin@example.com",
        hashed_password=hash_password("AdminPassword123!"),
        address="10 Admin Street, Lagos",
        number_of_occupants=1,
        customer_type="household",
        role="admin",
        is_verified=True,
        is_active=True,
    )

    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)

    organisation = Organisation(
        owner_user_id=admin.id,
        organisation_name="Test Organisation",
        contact_person="Test Contact",
        email="organisation@example.com",
        phone="08012345678",
        address="20 Business Street, Lagos",
        status="pending",
    )

    db_session.add(organisation)
    db_session.commit()
    db_session.refresh(organisation)

    token = create_access_token(admin.id)

    response = client.patch(
        f"/organisations/{organisation.id}/status",
        json={"status": "approved"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"

    db_session.refresh(organisation)
    assert organisation.status == "approved"

def test_admin_can_create_organisation_tier(client, db_session):
    from app.models import User
    from app.security import hash_password, create_access_token

    admin = User(
        full_name="BinLock Admin",
        email="admin@example.com",
        hashed_password=hash_password("AdminPassword123!"),
        address="10 Admin Street, Lagos",
        number_of_occupants=1,
        customer_type="household",
        role="admin",
        is_verified=True,
        is_active=True,
    )

    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)

    token = create_access_token(admin.id)

    response = client.post(
        "/organisations/tiers",
        json={
            "tier_name": "standard",
            "weekly_price": 5000,
            "monthly_price": 15000,
            "max_monthly_waste_kg": 100,
            "features": ["Scheduled collection", "Dedicated support"],
            "is_active": True,
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201
    assert response.json()["tier_name"] == "standard"
    assert response.json()["weekly_price"] == 5000
    assert response.json()["monthly_price"] == 15000
    assert response.json()["is_active"] is True

def test_duplicate_organisation_tier_returns_409(client, db_session):
    from app.models import User
    from app.security import hash_password, create_access_token

    admin = User(
        full_name="BinLock Admin",
        email="admin@example.com",
        hashed_password=hash_password("AdminPassword123!"),
        address="10 Admin Street, Lagos",
        number_of_occupants=1,
        customer_type="household",
        role="admin",
        is_verified=True,
        is_active=True,
    )

    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)

    token = create_access_token(admin.id)
    headers = {"Authorization": f"Bearer {token}"}

    tier_data = {
        "tier_name": "basic",
        "weekly_price": 3000,
        "monthly_price": 10000,
        "features": ["Scheduled collection"],
        "is_active": True,
    }

    first_response = client.post(
        "/organisations/tiers",
        json=tier_data,
        headers=headers,
    )

    second_response = client.post(
        "/organisations/tiers",
        json=tier_data,
        headers=headers,
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409
    assert second_response.json()["detail"] == (
        "This organisation service tier already exists."
    )

def test_users_only_see_active_organisation_tiers(client, db_session):
    from app.models import User, OrganisationServiceTier
    from app.security import hash_password, create_access_token

    user = User(
        full_name="Test Resident",
        email="resident@example.com",
        hashed_password=hash_password("TestPassword123!"),
        address="40 Test Street, Lagos",
        number_of_occupants=2,
        customer_type="household",
        role="user",
        is_verified=True,
        is_active=True,
    )

    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    active_tier = OrganisationServiceTier(
        tier_name="basic",
        weekly_price=3000,
        monthly_price=10000,
        features=["Scheduled collection"],
        is_active=True,
    )

    inactive_tier = OrganisationServiceTier(
        tier_name="premium",
        weekly_price=8000,
        monthly_price=25000,
        features=["Priority collection"],
        is_active=False,
    )

    db_session.add_all([active_tier, inactive_tier])
    db_session.commit()

    token = create_access_token(user.id)

    response = client.get(
        "/organisations/tiers",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200

    tier_names = [
        tier["tier_name"] for tier in response.json()
    ]

    assert "basic" in tier_names
    assert "premium" not in tier_names

def test_admin_can_view_all_organisation_tiers(client, db_session):
    from app.models import User, OrganisationServiceTier
    from app.security import hash_password, create_access_token

    admin = User(
        full_name="Test Admin",
        email="admin@example.com",
        hashed_password=hash_password("AdminPassword123!"),
        address="10 Admin Street, Lagos",
        number_of_occupants=1,
        customer_type="household",
        role="admin",
        is_verified=True,
        is_active=True,
    )

    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)

    db_session.add_all([
        OrganisationServiceTier(
            tier_name="basic",
            weekly_price=3000,
            monthly_price=10000,
            features=["Scheduled collection"],
            is_active=True,
        ),
        OrganisationServiceTier(
            tier_name="premium",
            weekly_price=8000,
            monthly_price=25000,
            features=["Priority collection"],
            is_active=False,
        ),
    ])

    db_session.commit()

    token = create_access_token(admin.id)

    response = client.get(
        "/organisations/tiers/admin/all",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200

    tier_names = [
        tier["tier_name"] for tier in response.json()
    ]

    assert "basic" in tier_names
    assert "premium" in tier_names

def test_admin_can_update_organisation_tier(client, db_session):
    from app.models import User, OrganisationServiceTier
    from app.security import hash_password, create_access_token

    admin = User(
        full_name="Test Admin",
        email="tieradmin@example.com",
        hashed_password=hash_password("AdminPassword123!"),
        address="10 Admin Street, Lagos",
        number_of_occupants=1,
        customer_type="household",
        role="admin",
        is_verified=True,
        is_active=True,
    )

    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)

    tier = OrganisationServiceTier(
        tier_name="basic",
        weekly_price=3000,
        monthly_price=10000,
        features=["Scheduled collection"],
        is_active=True,
    )

    db_session.add(tier)
    db_session.commit()
    db_session.refresh(tier)

    token = create_access_token(admin.id)

    response = client.patch(
        f"/organisations/tiers/{tier.id}",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "weekly_price": 4000,
            "monthly_price": 12000,
            "is_active": False,
        },
    )

    assert response.status_code == 200
    assert response.json()["weekly_price"] == 4000
    assert response.json()["monthly_price"] == 12000
    assert response.json()["is_active"] is False

def test_regular_user_cannot_update_organisation_tier(
    client, db_session
):
    from app.models import User, OrganisationServiceTier
    from app.security import hash_password, create_access_token

    user = User(
        full_name="Test Resident",
        email="resident_update@example.com",
        hashed_password=hash_password("TestPassword123!"),
        address="40 Test Street, Lagos",
        number_of_occupants=2,
        customer_type="household",
        role="user",
        is_verified=True,
        is_active=True,
    )

    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    tier = OrganisationServiceTier(
        tier_name="basic",
        weekly_price=3000,
        monthly_price=10000,
        features=["Scheduled collection"],
        is_active=True,
    )

    db_session.add(tier)
    db_session.commit()
    db_session.refresh(tier)

    token = create_access_token(user.id)

    response = client.patch(
        f"/organisations/tiers/{tier.id}",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "weekly_price": 1,
            "is_active": False,
        },
    )

    assert response.status_code == 403

    db_session.refresh(tier)

    assert tier.weekly_price == 3000
    assert tier.is_active is True

def test_admin_can_update_organisation_status(client, db_session):
    from app.models import User, Organisation
    from app.security import hash_password, create_access_token

    admin = User(
        full_name="Test Admin",
        email="statusadmin@example.com",
        hashed_password=hash_password("AdminPassword123!"),
        address="10 Admin Street, Lagos",
        number_of_occupants=1,
        customer_type="household",
        role="admin",
        is_verified=True,
        is_active=True,
    )

    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)

    organisation = Organisation(
        organisation_name="Test Business",
        contact_person="Test Contact",
        email="business@example.com",
        phone="08012345678",
        address="20 Business Street, Lagos",
        status="pending",
        owner_user_id=admin.id,
    )

    db_session.add(organisation)
    db_session.commit()
    db_session.refresh(organisation)

    token = create_access_token(admin.id)

    response = client.patch(
        f"/organisations/{organisation.id}/status",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "approved"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"

    db_session.refresh(organisation)
    assert organisation.status == "approved"

def test_regular_user_cannot_update_organisation_status(
    client, db_session
):
    from app.models import User, Organisation
    from app.security import hash_password, create_access_token

    user = User(
        full_name="Test Resident",
        email="resident_status@example.com",
        hashed_password=hash_password("TestPassword123!"),
        address="40 Test Street, Lagos",
        number_of_occupants=2,
        customer_type="household",
        role="user",
        is_verified=True,
        is_active=True,
    )

    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    organisation = Organisation(
        organisation_name="Protected Business",
        contact_person="Test Contact",
        email="protected@example.com",
        phone="08012345678",
        address="20 Business Street, Lagos",
        status="pending",
        owner_user_id=user.id,
    )

    db_session.add(organisation)
    db_session.commit()
    db_session.refresh(organisation)

    token = create_access_token(user.id)

    response = client.patch(
        f"/organisations/{organisation.id}/status",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "approved"},
    )

    assert response.status_code == 403

    db_session.refresh(organisation)
    assert organisation.status == "pending"

def test_regular_user_cannot_view_all_organisations(
    client, db_session
):
    from app.models import User
    from app.security import hash_password, create_access_token

    user = User(
        full_name="Test Resident",
        email="resident_list@example.com",
        hashed_password=hash_password("TestPassword123!"),
        address="40 Test Street, Lagos",
        number_of_occupants=2,
        customer_type="household",
        role="user",
        is_verified=True,
        is_active=True,
    )

    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    token = create_access_token(user.id)

    response = client.get(
        "/organisations/",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403

def test_admin_can_view_all_organisations(client, db_session):
    from app.models import User, Organisation
    from app.security import hash_password, create_access_token

    admin = User(
        full_name="Test Admin",
        email="admin_orglist@example.com",
        hashed_password=hash_password("AdminPassword123!"),
        address="10 Admin Street, Lagos",
        number_of_occupants=1,
        customer_type="household",
        role="admin",
        is_verified=True,
        is_active=True,
    )

    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)

    organisation = Organisation(
        organisation_name="Test Company",
        contact_person="Test Contact",
        email="company@example.com",
        phone="08012345678",
        address="20 Business Street, Lagos",
        status="pending",
        owner_user_id=admin.id,
    )

    db_session.add(organisation)
    db_session.commit()

    token = create_access_token(admin.id)

    response = client.get(
        "/organisations/",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert any(
        item["organisation_name"] == "Test Company"
        for item in response.json()
    )

def test_organisation_owner_can_view_own_organisation(
    client, db_session
):
    from app.models import User, Organisation
    from app.security import hash_password, create_access_token

    owner = User(
        full_name="Business Owner",
        email="owner@example.com",
        hashed_password=hash_password("OwnerPassword123!"),
        address="15 Business Street, Lagos",
        number_of_occupants=1,
        customer_type="organisation",
        role="user",
        is_verified=True,
        is_active=True,
    )

    db_session.add(owner)
    db_session.commit()
    db_session.refresh(owner)

    organisation = Organisation(
        organisation_name="Owner Test Company",
        contact_person="Business Owner",
        email="ownercompany@example.com",
        phone="08012345678",
        address="15 Business Street, Lagos",
        status="approved",
        owner_user_id=owner.id,
    )

    db_session.add(organisation)
    db_session.commit()

    token = create_access_token(owner.id)

    response = client.get(
        "/organisations/my-organisation",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert (
        response.json()["organisation_name"]
        == "Owner Test Company"
    )

def test_user_without_organisation_gets_404(
    client, db_session
):
    from app.models import User
    from app.security import hash_password, create_access_token

    user = User(
        full_name="Household Resident",
        email="noorganisation@example.com",
        hashed_password=hash_password("TestPassword123!"),
        address="40 Test Street, Lagos",
        number_of_occupants=2,
        customer_type="household",
        role="user",
        is_verified=True,
        is_active=True,
    )

    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    token = create_access_token(user.id)

    response = client.get(
        "/organisations/my-organisation",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404

def test_user_cannot_view_another_organisations_details(
    client, db_session
):
    from app.models import User, Organisation
    from app.security import hash_password, create_access_token

    user = User(
        full_name="First Business Owner",
        email="firstowner@example.com",
        hashed_password=hash_password("TestPassword123!"),
        address="10 First Street, Lagos",
        number_of_occupants=1,
        customer_type="organisation",
        role="user",
        is_verified=True,
        is_active=True,
    )

    other_owner = User(
        full_name="Second Business Owner",
        email="secondowner@example.com",
        hashed_password=hash_password("TestPassword123!"),
        address="20 Second Street, Lagos",
        number_of_occupants=1,
        customer_type="organisation",
        role="user",
        is_verified=True,
        is_active=True,
    )

    db_session.add_all([user, other_owner])
    db_session.commit()
    db_session.refresh(user)
    db_session.refresh(other_owner)

    organisation = Organisation(
        organisation_name="Second Owner Company",
        contact_person="Second Business Owner",
        email="secondcompany@example.com",
        phone="08012345678",
        address="20 Second Street, Lagos",
        status="approved",
        owner_user_id=other_owner.id,
    )

    db_session.add(organisation)
    db_session.commit()

    token = create_access_token(user.id)

    response = client.get(
        "/organisations/my-organisation",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404