from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timezone


def utc_now():
    """Return current UTC time (Python 3.12+ compatible)"""
    return datetime.now(timezone.utc)

db = SQLAlchemy()

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    soundcloud_username = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, default=utc_now)
    
    # Relationships
    download_history = db.relationship('DownloadHistory', backref='user', lazy='dynamic')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class DownloadHistory(db.Model):
    __tablename__ = 'download_history'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    track_id = db.Column(db.String(100), nullable=False, index=True)  # SoundCloud track ID
    track_url = db.Column(db.String(500), nullable=False)
    track_title = db.Column(db.String(300), nullable=True)
    playlist_name = db.Column(db.String(200), nullable=True)
    downloaded_at = db.Column(db.DateTime, default=utc_now)
    
    __table_args__ = (
        db.UniqueConstraint('user_id', 'track_id', name='unique_user_track'),
    )


class DownloadQueue(db.Model):
    """Queue for managing concurrent downloads"""
    __tablename__ = 'download_queue'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    status = db.Column(db.String(20), default='pending')  # pending, processing, completed, failed
    track_count = db.Column(db.Integer, default=0)
    tracks_completed = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=utc_now)
    started_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    error_message = db.Column(db.Text, nullable=True)
