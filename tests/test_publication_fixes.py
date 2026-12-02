import os
from unittest.mock import AsyncMock, Mock

import pytest

os.environ["GROQ_API_KEY"] = "offline-test-key"
os.environ["JWT_SECRET_KEY"] = "offline-test-secret-not-for-deployment"
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["SCHEDULER_ENABLED"] = "false"

from fastapi.testclient import TestClient

import main
from domain.models import Listing, SearchRequest, ScrapingJob
from pipeline import emailNotify, matcher
from services import auth_service
from storage import repo


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test.db")
    monkeypatch.setattr(main.cfg, "DB_PATH", db_path)
    monkeypatch.setattr(repo.cfg, "DB_PATH", db_path)
    with TestClient(main.app) as test_client:
        yield test_client


def test_profile_update_and_deletion_use_password_in_body(client):
    response = client.post("/api/v1/auth/register", json={"email": "user@example.com", "password": "old-password"})
    assert response.status_code == 200, response.text
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}

    response = client.patch("/api/v1/users/me", headers=headers, json={
        "current_password": "wrong", "new_email": "new@example.com",
    })
    assert response.status_code == 403
    response = client.patch("/api/v1/users/me", headers=headers, json={
        "current_password": "old-password", "new_email": "new@example.com", "new_password": "new-password",
    })
    assert response.status_code == 200, response.text
    assert response.json()["email"] == "new@example.com"
    assert client.post("/api/v1/auth/login", json={"email": "new@example.com", "password": "new-password"}).status_code == 200
    response = client.request("DELETE", "/api/v1/users/me", headers=headers, json={"current_password": "new-password"})
    assert response.status_code == 200, response.text


def test_duplicate_registration_is_a_client_error(client):
    payload = {"email": "user@example.com", "password": "password"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 200
    assert client.post("/api/v1/auth/register", json=payload).status_code == 400


def test_admin_setup_rejects_empty_token(client, monkeypatch):
    monkeypatch.setattr(auth_service.cfg, "ADMIN_SETUP_TOKEN", "")
    response = client.post(
        "/api/v1/auth/admin/setup?setup_token=",
        json={"email": "admin@example.com", "password": "password"},
    )
    assert response.status_code == 403


def test_scoring_errors_are_explicit():
    listing = Listing(ad_id="1", title="Example", source="test", href="https://example.com/1",
                      image_url="", brand="Porsche", model="911")
    search = SearchRequest(name="Example", user_id=1)

    def broken_llm(system, prompt):
        return "not JSON"

    with pytest.raises(RuntimeError, match="LLM scoring failed"):
        matcher.evaluate_listing(listing, search, llm=broken_llm)
    with pytest.raises(ValueError, match="LLM client"):
        matcher.evaluate_listing(listing, search, llm=None)


@pytest.mark.asyncio
async def test_smtp_uses_configured_port_and_starttls(monkeypatch):
    smtp = AsyncMock()
    context = AsyncMock()
    context.__aenter__.return_value = smtp
    factory = Mock(return_value=context)
    monkeypatch.setattr(emailNotify.aiosmtplib, "SMTP", factory)
    monkeypatch.setattr(emailNotify.cfg, "SMTP_PORT", 587)
    monkeypatch.setattr(emailNotify.cfg, "SMTP_USE_TLS", True)
    await emailNotify.send_email("user@example.com", "subject", "body")
    assert factory.call_args.kwargs["port"] == 587
    assert factory.call_args.kwargs["start_tls"] is True
    assert factory.call_args.kwargs["use_tls"] is False
    smtp.send_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_worker_claim_fields_are_loaded(tmp_path, monkeypatch):
    db_path = str(tmp_path / "jobs.db")
    monkeypatch.setattr(repo.cfg, "DB_PATH", db_path)
    async with repo.DB(repo.cfg) as db:
        await db.init_schema("storage/schema.sql")
        await db.execute("INSERT INTO users (id, email, hashed_pwd) VALUES (1, ?, ?)", ("user@example.com", "hash"))
        await db.execute("INSERT INTO search_requests (id, name, user_id) VALUES (?, ?, ?)", ("s1", "test", 1))
    await repo.ScrapingJobRepo.save(ScrapingJob(job_id="j1", search_request_id="s1", source="test", status="running"))
    await repo.ScrapingJobRepo.update("j1", {"claimed_by": "worker-1", "retry_count": 2})
    job = (await repo.ScrapingJobRepo.find_by_status("running"))[0]
    assert job.claimed_by == "worker-1"
    assert job.retry_count == 2
    assert (await repo.ScrapingJobRepo.find_by_status_first("running")).retry_count == 2
