import yt_dlp
import os
import re
import tempfile
import zipfile
import shutil
import time
from typing import List, Dict, Optional
from config import Config

class SoundCloudScraper:
    """Scrape SoundCloud profile for playlists and tracks"""
    
    @staticmethod
    def get_playlists(username: str) -> List[Dict]:
        """Get all public playlists from a user profile, including liked tracks"""
        url = f"https://soundcloud.com/{username}/sets"
        
        # First get the list of playlists
        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'extract_flat': True,  # Just get playlist URLs first
            'ignoreerrors': True,
        }
        
        playlists = []
        
        # Add liked tracks as the first "playlist"
        likes_url = f"https://soundcloud.com/{username}/likes"
        likes_count = SoundCloudScraper._get_playlist_track_count(likes_url)
        
        playlists.append({
            'id': f'{username}_likes',
            'title': '❤️ Titres likés',
            'url': likes_url,
            'track_count': likes_count
        })
        
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                result = ydl.extract_info(url, download=False)
                
                if result and 'entries' in result:
                    # Now get details for each playlist
                    for entry in result['entries']:
                        if entry:
                            playlist_url = entry.get('url') or entry.get('webpage_url')
                            
                            # Get track count by fetching playlist details
                            track_count = SoundCloudScraper._get_playlist_track_count(playlist_url)
                            
                            playlists.append({
                                'id': entry.get('id'),
                                'title': entry.get('title', 'Unknown'),
                                'url': playlist_url,
                                'track_count': track_count
                            })
        except Exception as e:
            print(f"Error fetching playlists for {username}: {e}")
        
        return playlists
    
    @staticmethod
    def _get_playlist_track_count(playlist_url: str) -> int:
        """Get track count for a single playlist"""
        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'extract_flat': 'in_playlist',  # Just count entries
            'ignoreerrors': True,
        }
        
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                result = ydl.extract_info(playlist_url, download=False)
                if result and 'entries' in result:
                    return len([e for e in result['entries'] if e])
        except:
            pass
        
        return 0
    
    @staticmethod
    def get_playlist_tracks(playlist_url: str) -> List[Dict]:
        """Get all tracks from a playlist with metadata"""
        # First try flat extraction for speed
        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'extract_flat': 'in_playlist',
            'ignoreerrors': True,
        }
        
        tracks = []
        
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                result = ydl.extract_info(playlist_url, download=False)
                
                if result:
                    entries = result.get('entries', [result])
                    
                    for entry in entries:
                        if entry:
                            # Get available metadata
                            title = entry.get('title')
                            uploader = entry.get('uploader')
                            duration = entry.get('duration')
                            track_id = entry.get('id')
                            track_url = entry.get('url') or entry.get('webpage_url')
                            
                            # Build URL from ID if missing
                            if not track_url and track_id:
                                track_url = f"https://soundcloud.com/{track_id}"
                            
                            # If no title or title is just an ID (digits only), parse from URL
                            if (not title or (isinstance(title, str) and title.replace('-', '').isdigit())) and track_url:
                                parsed_title, parsed_uploader = SoundCloudScraper._parse_track_info_from_url(track_url)
                                if parsed_title:
                                    title = parsed_title
                                if parsed_uploader and not uploader:
                                    uploader = parsed_uploader
                            
                            # Fallback values
                            title = title or f'Track {track_id or "Unknown"}'
                            uploader = uploader or 'Unknown'
                            duration = duration or 180  # default 3 min
                            
                            # Estimate size (~2.5MB per minute at 320kbps)
                            estimated_size = int((duration / 60) * 2.5 * 1024 * 1024)
                            
                            tracks.append({
                                'id': track_id,
                                'title': title,
                                'url': track_url,
                                'duration': duration,
                                'uploader': uploader,
                                'estimated_size': estimated_size
                            })
        except Exception as e:
            print(f"Error fetching tracks from {playlist_url}: {e}")
        
        return tracks
    
    @staticmethod
    def _parse_track_info_from_url(url: str) -> tuple:
        """Extract artist and track name from SoundCloud URL"""
        # URL format: https://soundcloud.com/artist-name/track-name
        try:
            # Remove query params and trailing slashes
            clean_url = url.split('?')[0].rstrip('/')
            parts = clean_url.split('/')
            
            if len(parts) >= 2:
                # Last part is track name, second to last is artist
                track_slug = parts[-1]
                artist_slug = parts[-2]
                
                # Convert slug to readable name (replace - with space, capitalize)
                def slug_to_name(slug):
                    return ' '.join(word.capitalize() for word in slug.replace('-', ' ').replace('_', ' ').split())
                
                track_name = slug_to_name(track_slug)
                artist_name = slug_to_name(artist_slug)
                
                return track_name, artist_name
        except:
            pass
        
        return None, None


class Downloader:
    """Download tracks and create ZIP archives"""
    
    def __init__(self, progress_callback=None):
        self.progress_callback = progress_callback
        self.temp_dir = None
    
    def update_progress(self, current: int, total: int, message: str = ""):
        """Send progress update if callback is set"""
        if self.progress_callback:
            self.progress_callback({
                'current': current,
                'total': total,
                'message': message,
                'percent': int((current / total) * 100) if total > 0 else 0
            })
    
    def download_tracks(self, tracks: List[Dict], playlist_name: str = "downloads") -> str:
        """Download tracks and return path to ZIP file"""
        self.temp_dir = tempfile.mkdtemp()
        download_dir = os.path.join(self.temp_dir, self._sanitize_filename(playlist_name))
        os.makedirs(download_dir, exist_ok=True)
        
        total = len(tracks)
        downloaded_files = []
        failed_count = 0
        
        ydl_opts = {
            'format': Config.YTDLP_FORMAT,
            'outtmpl': os.path.join(download_dir, '%(title)s.%(ext)s'),
            'quiet': True,
            'no_warnings': True,
            'ignoreerrors': False,  # Handle errors ourselves
            'postprocessors': [
                {
                    'key': 'FFmpegExtractAudio',
                    'preferredcodec': Config.YTDLP_AUDIO_FORMAT,
                    'preferredquality': Config.YTDLP_AUDIO_QUALITY,
                },
                {'key': 'EmbedThumbnail'},
                {'key': 'FFmpegMetadata'},
            ],
        }
        
        for i, track in enumerate(tracks):
            track_title = track.get('title', 'Unknown')[:30]
            self.update_progress(i + 1, total, f"Téléchargement: {track_title}...")
            
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    ydl.download([track['url']])
                downloaded_files.append(track)
            except Exception as e:
                failed_count += 1
                print(f"Error downloading {track_title}: {str(e)[:100]}")
                # Continue with next track
            
            # Delay between downloads to avoid rate limiting
            if i < total - 1:
                time.sleep(Config.DOWNLOAD_DELAY_SECONDS)
        
        if failed_count > 0:
            print(f"Download completed: {len(downloaded_files)}/{total} OK, {failed_count} failed")
        
        # Create ZIP
        self.update_progress(total, total, "Création du ZIP...")
        zip_path = os.path.join(self.temp_dir, f"{self._sanitize_filename(playlist_name)}.zip")
        
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            for root, dirs, files in os.walk(download_dir):
                for file in files:
                    file_path = os.path.join(root, file)
                    arcname = os.path.relpath(file_path, self.temp_dir)
                    zf.write(file_path, arcname)
        
        return zip_path
    
    def cleanup(self):
        """Remove temporary files"""
        if self.temp_dir and os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    @staticmethod
    def _sanitize_filename(name: str) -> str:
        """Remove invalid characters from filename"""
        return re.sub(r'[<>:"/\\|?*]', '_', name)[:100]


def estimate_download_size(tracks: List[Dict]) -> int:
    """Estimate total download size in bytes"""
    return sum(track.get('estimated_size', 2.5 * 1024 * 1024) for track in tracks)


def format_size(size_bytes: int) -> str:
    """Format bytes to human readable string"""
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"
