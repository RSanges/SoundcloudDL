from functools import wraps
from flask import request, jsonify
from flask_login import current_user
from datetime import datetime, timedelta, timezone
from models import db, DownloadQueue
from config import Config


def utc_now():
    """Return current UTC time (Python 3.12+ compatible)"""
    return datetime.now(timezone.utc)

# In-memory rate limit tracking (for simple deployment)
# For production with multiple workers, use Redis
_rate_limits = {}

def check_rate_limit(user_id: int) -> tuple[bool, str]:
    """
    Check if user has exceeded rate limit.
    Returns (allowed, message)
    """
    now = utc_now()
    hour_ago = now - timedelta(hours=1)
    
    # Count user's downloads in last hour
    user_downloads = DownloadQueue.query.filter(
        DownloadQueue.user_id == user_id,
        DownloadQueue.created_at >= hour_ago
    ).count()
    
    if user_downloads >= Config.RATE_LIMIT_PER_HOUR:
        return False, f"Limite atteinte: {Config.RATE_LIMIT_PER_HOUR} téléchargements par heure"
    
    # Cleanup stale jobs (processing for more than 30 minutes)
    stale_threshold = now - timedelta(minutes=30)
    stale_jobs = DownloadQueue.query.filter(
        DownloadQueue.status == 'processing',
        DownloadQueue.created_at < stale_threshold
    ).all()
    for job in stale_jobs:
        job.status = 'failed'
        job.error_message = 'Timeout - job trop long'
    if stale_jobs:
        db.session.commit()
    
    # Check global concurrent downloads
    active_downloads = DownloadQueue.query.filter(
        DownloadQueue.status == 'processing'
    ).count()
    
    if active_downloads >= Config.RATE_LIMIT_GLOBAL_PER_MINUTE:
        return False, "Serveur occupé, veuillez réessayer dans quelques minutes"
    
    return True, ""


def rate_limit_required(f):
    """Decorator to enforce rate limiting on download endpoints"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if current_user.is_authenticated:
            allowed, message = check_rate_limit(current_user.id)
            if not allowed:
                return jsonify({'error': message}), 429
        return f(*args, **kwargs)
    return decorated_function


def create_download_job(user_id: int, track_count: int) -> DownloadQueue:
    """Create a new download job in the queue and set it to processing"""
    job = DownloadQueue(
        user_id=user_id,
        status='processing',
        track_count=track_count,
        tracks_completed=0,
        started_at=utc_now()
    )
    db.session.add(job)
    db.session.commit()
    return job


def update_job_progress(job_id: int, tracks_completed: int):
    """Update job progress"""
    job = DownloadQueue.query.get(job_id)
    if job:
        job.tracks_completed = tracks_completed
        db.session.commit()


def complete_job(job_id: int, success: bool = True, error: str = None):
    """Mark job as completed or failed"""
    job = DownloadQueue.query.get(job_id)
    if job:
        job.status = 'completed' if success else 'failed'
        job.completed_at = utc_now()
        job.error_message = error
        db.session.commit()
