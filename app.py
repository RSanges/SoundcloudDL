from flask import Flask, render_template, jsonify, request, send_file, Response
from flask_login import LoginManager, login_required, current_user
import os
import json
from config import Config
from models import db, User, DownloadHistory
from auth import auth
from downloader import SoundCloudScraper, Downloader, estimate_download_size, format_size
from rate_limiter import rate_limit_required, create_download_job, complete_job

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
    """Download selected tracks as ZIP"""
    data = request.get_json()
    track_urls = data.get('tracks', [])
    track_infos = data.get('track_infos', [])  # Full track info for history
    mode = data.get('mode', 'all')  # 'all' or 'new'
    
    if not track_urls:
        return jsonify({'error': 'Aucun morceau sélectionné'}), 400
    
    if len(track_urls) > Config.MAX_TRACKS_PER_DOWNLOAD:
        return jsonify({'error': f'Maximum {Config.MAX_TRACKS_PER_DOWNLOAD} morceaux par téléchargement'}), 400
    
    # Create download job
    job = create_download_job(current_user.id, len(track_urls))
    
    try:
        # Prepare tracks list
        tracks = [{'url': url, 'title': info.get('title', 'Unknown'), 'id': info.get('id')} 
                  for url, info in zip(track_urls, track_infos)]
        
        # Download
        downloader = Downloader()
        zip_path = downloader.download_tracks(tracks, f"soundcloud_{current_user.id}")
        
        # Record in history
        for info in track_infos:
            if info.get('id'):
                existing = DownloadHistory.query.filter_by(
                    user_id=current_user.id,
                    track_id=info['id']
                ).first()
                
                if not existing:
                    history = DownloadHistory(
                        user_id=current_user.id,
                        track_id=info['id'],
                        track_url=info.get('url', ''),
                        track_title=info.get('title', '')
                    )
                    db.session.add(history)
        
        db.session.commit()
        complete_job(job.id, success=True)
        
        # Send file
        response = send_file(
            zip_path,
            mimetype='application/zip',
            as_attachment=True,
            download_name='soundcloud_download.zip'
        )
        
        # Cleanup after sending (using after_this_request)
        @response.call_on_close
        def cleanup():
            downloader.cleanup()
        
        return response
        
    except Exception as e:
        complete_job(job.id, success=False, error=str(e))
        return jsonify({'error': f'Erreur: {str(e)}'}), 500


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
