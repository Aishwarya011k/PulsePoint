"""Tests for Render-specific backend configuration helpers."""

from datetime import UTC, datetime, timedelta

from app.config import normalize_database_url, parse_cors_origins
from app.database import Base
from app.embedded_prober import select_due_targets, transition_incident
from app.models import Check, Incident, IncidentStatus, Target, User

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
Session = sessionmaker(bind=engine)
Base.metadata.create_all(bind=engine)


def test_database_url_normalization():
    assert normalize_database_url("postgres://u:p@host/db") == "postgresql://u:p@host/db"
    assert normalize_database_url("postgresql://u:p@host/db") == "postgresql://u:p@host/db"
    assert normalize_database_url("sqlite:///pulse.db") == "sqlite:///pulse.db"


def test_cors_origin_parsing():
    assert parse_cors_origins("https://one.example, https://two.example") == [
        "https://one.example",
        "https://two.example",
    ]
    assert parse_cors_origins("  ") == ["http://localhost:3000", "http://localhost:30080"]


def test_due_target_selection():
    session = Session()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    user = User(email="due@example.com", hashed_password="x")
    session.add(user)
    session.flush()
    never_checked = Target(user_id=user.id, name="Never", url="https://never.example", check_interval_seconds=60)
    due = Target(user_id=user.id, name="Due", url="https://due.example", check_interval_seconds=60)
    current = Target(user_id=user.id, name="Current", url="https://current.example", check_interval_seconds=300)
    session.add_all([never_checked, due, current])
    session.flush()
    now = datetime.now(UTC)
    session.add(Check(target_id=due.id, status_code=200, response_time_ms=1, success=True, checked_at=now - timedelta(seconds=61)))
    session.add(Check(target_id=current.id, status_code=200, response_time_ms=1, success=True, checked_at=now - timedelta(seconds=10)))
    session.commit()

    due_ids = {target.id for target in select_due_targets(session, now)}
    assert never_checked.id in due_ids
    assert due.id in due_ids
    assert current.id not in due_ids
    session.close()


def test_incident_transition_success_to_failure_failure_to_success_and_repeated_failure():
    session = Session()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    user = User(email="incident@example.com", hashed_password="x")
    session.add(user)
    session.flush()
    target = Target(user_id=user.id, name="Incident", url="https://incident.example")
    session.add(target)
    session.commit()
    now = datetime.now(UTC)

    opened = transition_incident(session, target.id, True, False, now)
    session.commit()
    assert opened["incident_opened"] is True
    open_incidents = session.query(Incident).filter(
        Incident.target_id == target.id,
        Incident.status == IncidentStatus.OPEN,
    ).all()
    assert len(open_incidents) == 1

    repeated = transition_incident(session, target.id, False, False, now + timedelta(seconds=30))
    session.commit()
    assert repeated["incident_opened"] is False
    assert session.query(Incident).filter(
        Incident.target_id == target.id,
        Incident.status == IncidentStatus.OPEN,
    ).count() == 1

    resolved = transition_incident(session, target.id, False, True, now + timedelta(seconds=60))
    session.commit()
    assert resolved["incident_resolved"] is True
    assert session.query(Incident).filter(
        Incident.target_id == target.id,
        Incident.status == IncidentStatus.RESOLVED,
    ).count() == 1
    session.close()

