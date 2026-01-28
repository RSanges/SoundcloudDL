import os
from datetime import timedelta

# Get the directory where config.py is located
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

class Config:
    # Flask
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
    
    # Database - use absolute path
    _db_path = os.path.join(BASE_DIR, 'data', 'app.db')
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', f'sqlite:///{_db_path}')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # Session
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)
    
    # Rate Limiting
    RATE_LIMIT_PER_HOUR = 10  # Max downloads per user per hour
    RATE_LIMIT_GLOBAL_PER_MINUTE = 10  # Max concurrent downloads server-wide
    
    # Download settings
    TEMP_DOWNLOAD_DIR = os.environ.get('TEMP_DIR', 'data/temp')
    MAX_TRACKS_PER_DOWNLOAD = 200  # Prevent huge downloads
    DOWNLOAD_DELAY_SECONDS = 5  # Delay between each track to avoid SoundCloud ban
    
    # yt-dlp settings
    YTDLP_FORMAT = 'bestaudio/best'
    YTDLP_AUDIO_FORMAT = 'mp3'
    YTDLP_AUDIO_QUALITY = '320'
