"""Celery application — queues: scraping, reasoning, dispatch, monitor."""
from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery = Celery(
    "cognireach",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.tasks"],
)
celery.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_routes={
        "app.workers.tasks.scrape_and_enrich": {"queue": "scraping"},
        "app.workers.tasks.ingest_linkedin_search_task": {"queue": "scraping"},
        "app.workers.tasks.run_gap_analysis": {"queue": "reasoning"},
        "app.workers.tasks.dispatch_pitch": {"queue": "dispatch"},
        "app.workers.tasks.dispatch_due_pitches": {"queue": "dispatch"},
        "app.workers.tasks.reschedule_approved_pitches": {"queue": "dispatch"},
        "app.workers.tasks.poll_inbound_replies": {"queue": "monitor"},
        "app.workers.tasks.deliver_webhook": {"queue": "monitor"},
        "app.workers.tasks.run_prospect_discovery": {"queue": "scraping"},
        "app.workers.tasks.draft_prospect_invites": {"queue": "reasoning"},
        "app.workers.tasks.enrich_company_task": {"queue": "scraping"},
        "app.workers.tasks.growth_analyze_task": {"queue": "reasoning"},
        "app.workers.tasks.run_intent_orchestration": {"queue": "reasoning"},
        "app.workers.tasks.run_universal_execution": {"queue": "reasoning"},
        "app.workers.tasks.universal_reply_monitor": {"queue": "monitor"},
    },
    beat_schedule={
        "dispatch-due-pitches": {
            "task": "app.workers.tasks.dispatch_due_pitches",
            "schedule": 30.0,   # every 30s pick up scheduled sends
        },
        "poll-inbound-replies": {
            "task": "app.workers.tasks.poll_inbound_replies",
            "schedule": 60.0,   # reply detection cadence (webhooks handle real-time)
        },
        "reschedule-approved": {
            "task": "app.workers.tasks.reschedule_approved_pitches",
            "schedule": crontab(minute="*/5"),
        },
        "universal-reply-monitor": {
            "task": "app.workers.tasks.universal_reply_monitor",
            "schedule": 120.0,   # positive replies → auto-book calendar slots
        },
        "check-meeting-attendance": {
            "task": "app.workers.tasks.check_meeting_attendance",
            "schedule": crontab(minute="*/15"),  # auto-mark attended after end time
        },
    },
    timezone="UTC",
)
