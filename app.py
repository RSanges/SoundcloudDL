from flask import Flask, render_template, jsonify, request, send_file, Response
from flask_login import LoginManager, login_required, current_user
import os
import json
import uuid
import threading
import time

# Fix SSL certificate verification on macOS (Python from python.org doesn't bundle certs)
try:
    import certifi
    os.environ.setdefault('SSL_CERT_FILE', certifi.where())
    os.environ.setdefault('REQUESTS_CA_BUNDLE', certifi.where())
except ImportError:
    pass
from config import Config
from models import db, User, DownloadHistory
from auth import auth
from downloader import SoundCloudScraper, Downloader, estimate_download_size, format_size
from rate_limiter import rate_limit_required, create_download_job, complete_job

# In-memory storage for download progress and files
# Format: {job_id: {'progress': 0, 'total': 0, 'message': '', 'status': 'pending|processing|completed|failed', 'file_path': None, 'error': None}}
download_jobs = {}

app = Flask(__name__)
app.config.from_object(Config)

# Initialize extensions
db.init_app(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'auth.login'
login_manager.login_message = 'Veuillez vous connecter pour accéder à cette page.'

# Register blueprints
app.register_blueprint(auth)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Create tables
with app.app_context():
    os.makedirs('data', exist_ok=True)
    db.create_all()


# ============================================
# Main Routes
# ============================================

@app.route('/')
@login_required
def dashboard():
    return render_template('dashboard.html')


# ============================================
# API Routes
# ============================================

@app.route('/api/profile', methods=['GET'])
@login_required
def get_profile():
    """Get current user's profile"""
    return jsonify({
        'email': current_user.email,
        'soundcloud_username': current_user.soundcloud_username
    })


@app.route('/api/profile', methods=['PUT'])
@login_required
def update_profile():
    """Update SoundCloud username"""
    data = request.get_json()
    username = data.get('soundcloud_username', '').strip()
    
    if username:
        current_user.soundcloud_username = username
        db.session.commit()
    
    return jsonify({'success': True})


@app.route('/api/playlists/<username>')
@login_required
def get_playlists(username):
    """Get playlists for a SoundCloud user"""
    playlists = SoundCloudScraper.get_playlists(username)
    return jsonify(playlists)


@app.route('/api/tracks', methods=['POST'])
@login_required
def get_tracks():
    """Get tracks for selected playlists with download status"""
    data = request.get_json()
    playlist_urls = data.get('playlists', [])
    
    all_tracks = []
    downloaded_ids = set(
        h.track_id for h in DownloadHistory.query.filter_by(user_id=current_user.id).all()
    )
    
    for url in playlist_urls:
        tracks = SoundCloudScraper.get_playlist_tracks(url)
        for track in tracks:
            track['downloaded'] = track['id'] in downloaded_ids
            track['playlist_url'] = url
        all_tracks.extend(tracks)
    
    # Calculate total size
    total_size = estimate_download_size(all_tracks)
    new_tracks = [t for t in all_tracks if not t['downloaded']]
    new_size = estimate_download_size(new_tracks)
    
    return jsonify({
        'tracks': all_tracks,
        'stats': {
            'total_count': len(all_tracks),
            'total_size': format_size(total_size),
            'new_count': len(new_tracks),
            'new_size': format_size(new_size)
        }
    })


@app.route('/api/download', methods=['POST'])
@login_required
@rate_limit_required
def download_tracks():
    """Start download job and return job_id for progress tracking"""
    data = request.get_json()
    track_urls = data.get('tracks', [])
    track_infos = data.get('track_infos', [])  # Full track info for history
    mode = data.get('mode', 'all')  # 'all' or 'new'
    
    if not track_urls:
        return jsonify({'error': 'Aucun morceau sélectionné'}), 400
    
    if len(track_urls) > Config.MAX_TRACKS_PER_DOWNLOAD:
        return jsonify({'error': f'Maximum {Config.MAX_TRACKS_PER_DOWNLOAD} morceaux par téléchargement'}), 400
    
    # Create download job
    db_job = create_download_job(current_user.id, len(track_urls))
    job_id = str(uuid.uuid4())
    user_id = current_user.id
    
    # Initialize progress tracking
    download_jobs[job_id] = {
        'progress': 0,
        'total': len(track_urls),
        'message': 'Démarrage...',
        'status': 'processing',
        'file_path': None,
        'error': None,
        'db_job_id': db_job.id,
        'cancelled': False
    }
    
    # Prepare tracks list
    tracks = [{'url': url, 'title': info.get('title', 'Unknown'), 'id': info.get('id')} 
              for url, info in zip(track_urls, track_infos)]
    
    # Start download in background thread
    def download_task():
        try:
            def progress_callback(data):
                # Check if cancelled
                if download_jobs[job_id].get('cancelled'):
                    raise Exception('Téléchargement annulé')
                download_jobs[job_id].update({
                    'progress': data['current'],
                    'message': data['message'],
                })
            
            downloader = Downloader(progress_callback=progress_callback)
            zip_path = downloader.download_tracks(tracks, f"soundcloud_{user_id}")
            
            # Record in history (need app context)
            with app.app_context():
                for info in track_infos:
                    if info.get('id'):
                        existing = DownloadHistory.query.filter_by(
                            user_id=user_id,
                            track_id=info['id']
                        ).first()
                        
                        if not existing:
                            history = DownloadHistory(
                                user_id=user_id,
                                track_id=info['id'],
                                track_url=info.get('url', ''),
                                track_title=info.get('title', '')
                            )
                            db.session.add(history)
                
                db.session.commit()
                complete_job(db_job.id, success=True)
            
            download_jobs[job_id].update({
                'status': 'completed',
                'file_path': zip_path,
                'message': 'Terminé !',
                'progress': len(track_urls),
                'downloader': downloader  # Keep reference for cleanup
            })
            
        except Exception as e:
            with app.app_context():
                complete_job(db_job.id, success=False, error=str(e))
            download_jobs[job_id].update({
                'status': 'failed',
                'error': str(e),
                'message': f'Erreur: {str(e)}'
            })
    
    thread = threading.Thread(target=download_task)
    thread.daemon = True
    thread.start()
    
    return jsonify({'job_id': job_id, 'total': len(track_urls)})


@app.route('/api/download/progress/<job_id>')
@login_required
def download_progress(job_id):
    """SSE endpoint for real-time progress updates"""
    def generate():
        while True:
            if job_id not in download_jobs:
                yield f"data: {json.dumps({'error': 'Job not found'})}\n\n"
                break
            
            job = download_jobs[job_id]
            yield f"data: {json.dumps(job, default=str)}\n\n"
            
            if job['status'] in ('completed', 'failed', 'cancelled'):
                break
            
            time.sleep(0.5)
    
    return Response(generate(), mimetype='text/event-stream')


@app.route('/api/download/file/<job_id>')
@login_required
def download_file(job_id):
    """Download the completed ZIP file"""
    if job_id not in download_jobs:
        return jsonify({'error': 'Job not found'}), 404
    
    job = download_jobs[job_id]
    
    if job['status'] != 'completed':
        return jsonify({'error': 'Download not ready'}), 400
    
    if not job.get('file_path') or not os.path.exists(job['file_path']):
        return jsonify({'error': 'File not found'}), 404
    
    response = send_file(
        job['file_path'],
        mimetype='application/zip',
        as_attachment=True,
        download_name='soundcloud_download.zip'
    )
    
    # Cleanup after sending
    @response.call_on_close
    def cleanup():
        if 'downloader' in job:
            job['downloader'].cleanup()
        # Remove job from memory after a delay
        if job_id in download_jobs:
            del download_jobs[job_id]
    
    return response


@app.route('/api/download/cancel/<job_id>', methods=['POST'])
@login_required
def cancel_download(job_id):
    """Cancel a running download"""
    if job_id not in download_jobs:
        return jsonify({'error': 'Job not found'}), 404
    
    job = download_jobs[job_id]
    
    if job['status'] != 'processing':
        return jsonify({'error': 'Job is not running'}), 400
    
    # Mark as cancelled
    job['cancelled'] = True
    job['status'] = 'cancelled'
    job['message'] = 'Annulé par l\'utilisateur'
    job['error'] = 'Téléchargement annulé'
    
    # Cleanup if downloader exists
    if 'downloader' in job:
        job['downloader'].cleanup()
    
    # Remove job from memory after a short delay
    def cleanup_job():
        time.sleep(2)
        if job_id in download_jobs:
            del download_jobs[job_id]
    
    cleanup_thread = threading.Thread(target=cleanup_job)
    cleanup_thread.daemon = True
    cleanup_thread.start()
    
    return jsonify({'success': True, 'message': 'Téléchargement annulé'})


@app.route('/api/history')
@login_required
def get_history():
    """Get user's download history count"""
    count = DownloadHistory.query.filter_by(user_id=current_user.id).count()
    return jsonify({'downloaded_count': count})


if __name__ == '__main__':
    print("=" * 50)
    print("  SoundCloud Sync SaaS")
    print("  http://localhost:5000")
    print("=" * 50)
    app.run(host='0.0.0.0', port=5000, debug=True)
