// =============================================
// SoundCloud Sync SaaS - Frontend JavaScript
// =============================================

// State
let playlists = [];
let tracks = [];
let selectedPlaylists = new Set();
let selectedTracks = new Set();

// DOM Elements
const usernameInput = document.getElementById('usernameInput');
const loadPlaylistsBtn = document.getElementById('loadPlaylistsBtn');
const playlistsSection = document.getElementById('playlistsSection');
const playlistsList = document.getElementById('playlistsList');
const loadTracksBtn = document.getElementById('loadTracksBtn');
const tracksSection = document.getElementById('tracksSection');
const tracksList = document.getElementById('tracksList');
const trackStats = document.getElementById('trackStats');
const downloadAllBtn = document.getElementById('downloadAllBtn');
const downloadNewBtn = document.getElementById('downloadNewBtn');
const progressModal = document.getElementById('progressModal');
const progressFill = document.getElementById('progressFill');
const progressText = document.getElementById('progressText');
const toast = document.getElementById('toast');
const toastMessage = document.getElementById('toastMessage');

// =============================================
// Event Listeners
// =============================================

if (loadPlaylistsBtn) {
    loadPlaylistsBtn.addEventListener('click', loadPlaylists);
    usernameInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') loadPlaylists();
    });
}

if (loadTracksBtn) {
    loadTracksBtn.addEventListener('click', loadTracks);
}

if (document.getElementById('selectAllPlaylists')) {
    document.getElementById('selectAllPlaylists').addEventListener('click', () => {
        const allSelected = selectedPlaylists.size === playlists.length;
        if (allSelected) {
            selectedPlaylists.clear();
        } else {
            playlists.forEach((_, i) => selectedPlaylists.add(i));
        }
        renderPlaylists();
        updateLoadTracksButton();
    });
}

if (document.getElementById('selectAllTracks')) {
    document.getElementById('selectAllTracks').addEventListener('click', () => {
        const allSelected = selectedTracks.size === tracks.length;
        if (allSelected) {
            selectedTracks.clear();
        } else {
            tracks.forEach((_, i) => selectedTracks.add(i));
        }
        renderTracks();
    });
}

if (document.getElementById('selectNewTracks')) {
    document.getElementById('selectNewTracks').addEventListener('click', () => {
        selectedTracks.clear();
        tracks.forEach((track, i) => {
            if (!track.downloaded) selectedTracks.add(i);
        });
        renderTracks();
    });
}

if (downloadAllBtn) {
    downloadAllBtn.addEventListener('click', () => downloadSelected('all'));
}

if (downloadNewBtn) {
    downloadNewBtn.addEventListener('click', () => downloadSelected('new'));
}

// =============================================
// API Functions
// =============================================

async function loadPlaylists() {
    const username = usernameInput.value.trim();
    if (!username) {
        showToast('Entrez un nom d\'utilisateur SoundCloud', 'error');
        return;
    }

    loadPlaylistsBtn.disabled = true;
    loadPlaylistsBtn.innerHTML = '<span class="btn-icon">⏳</span> Chargement...';

    try {
        const response = await fetch(`/api/playlists/${encodeURIComponent(username)}`);
        playlists = await response.json();

        if (playlists.length === 0) {
            showToast('Aucune playlist trouvée pour cet utilisateur', 'error');
            return;
        }

        // Save username
        await fetch('/api/profile', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ soundcloud_username: username })
        });

        selectedPlaylists.clear();
        renderPlaylists();
        playlistsSection.style.display = 'block';
        tracksSection.style.display = 'none';

        showToast(`${playlists.length} playlist(s) trouvée(s)`, 'success');

    } catch (error) {
        showToast('Erreur lors du chargement', 'error');
    } finally {
        loadPlaylistsBtn.disabled = false;
        loadPlaylistsBtn.innerHTML = '<svg viewBox="0 0 24 24" class="btn-icon"><path d="M10 6L8.59 7.41 13.17 12l-4.58 4.59L10 18l6-6z"/></svg> Charger';
    }
}

async function loadTracks() {
    if (selectedPlaylists.size === 0) {
        showToast('Sélectionnez au moins une playlist', 'error');
        return;
    }

    loadTracksBtn.disabled = true;
    loadTracksBtn.textContent = 'Chargement...';

    const selectedUrls = Array.from(selectedPlaylists).map(i => playlists[i].url);

    try {
        const response = await fetch('/api/tracks', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ playlists: selectedUrls })
        });

        const data = await response.json();
        tracks = data.tracks;

        // Pre-select all tracks
        selectedTracks.clear();
        tracks.forEach((_, i) => selectedTracks.add(i));

        renderTracks();
        renderStats(data.stats);
        tracksSection.style.display = 'block';

    } catch (error) {
        showToast('Erreur lors du chargement des morceaux', 'error');
    } finally {
        loadTracksBtn.disabled = false;
        loadTracksBtn.textContent = 'Voir les morceaux';
    }
}

async function downloadSelected(mode) {
    let tracksToDownload = [];
    let trackInfos = [];

    if (mode === 'new') {
        tracks.forEach((track, i) => {
            if (!track.downloaded && selectedTracks.has(i)) {
                tracksToDownload.push(track.url);
                trackInfos.push(track);
            }
        });
    } else {
        selectedTracks.forEach(i => {
            tracksToDownload.push(tracks[i].url);
            trackInfos.push(tracks[i]);
        });
    }

    if (tracksToDownload.length === 0) {
        showToast('Aucun morceau à télécharger', 'error');
        return;
    }

    // Show progress
    progressModal.classList.remove('hidden');
    progressFill.style.width = '0%';
    progressText.textContent = `Préparation de ${tracksToDownload.length} morceau(x)...`;

    // Show cancel button
    const cancelBtn = document.getElementById('cancelDownloadBtn');
    if (cancelBtn) {
        cancelBtn.style.display = 'inline-block';
        cancelBtn.disabled = false;
    }

    // Disable buttons
    downloadAllBtn.disabled = true;
    downloadNewBtn.disabled = true;

    let currentJobId = null;
    let eventSource = null;
    let cancelled = false;

    // Setup cancel button handler
    const cancelHandler = async () => {
        if (currentJobId && !cancelled) {
            cancelled = true;
            try {
                await fetch(`/api/download/cancel/${currentJobId}`, { method: 'POST' });
            } catch (e) {
                console.error('Cancel failed:', e);
            }
            if (eventSource) {
                eventSource.close();
            }
            showToast('Téléchargement annulé', 'info');
            progressModal.classList.add('hidden');
            downloadAllBtn.disabled = false;
            downloadNewBtn.disabled = false;
        }
    };

    if (cancelBtn) {
        cancelBtn.onclick = cancelHandler;
    }

    try {
        // Start the download job
        const response = await fetch('/api/download', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                tracks: tracksToDownload,
                track_infos: trackInfos,
                mode: mode
            })
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Erreur de téléchargement');
        }

        const { job_id, total } = await response.json();
        currentJobId = job_id;

        // Listen to progress via SSE with reconnection support
        await new Promise((resolve, reject) => {
            if (cancelled) {
                reject(new Error('Annulé'));
                return;
            }

            let retryCount = 0;
            const maxRetries = 10;
            let lastProgress = 0;

            const connectSSE = () => {
                if (cancelled) return;

                eventSource = new EventSource(`/api/download/progress/${job_id}`);

                eventSource.onmessage = (event) => {
                    const data = JSON.parse(event.data);
                    retryCount = 0; // Reset retry count on successful message

                    if (data.error) {
                        eventSource.close();
                        reject(new Error(data.error));
                        return;
                    }

                    // Update progress bar
                    lastProgress = data.progress;
                    const percent = Math.round((data.progress / data.total) * 100);
                    progressFill.style.width = `${percent}%`;
                    progressText.textContent = data.message || `Téléchargement ${data.progress}/${data.total}...`;

                    if (data.status === 'completed') {
                        eventSource.close();
                        resolve(job_id);
                    } else if (data.status === 'failed' || data.status === 'cancelled') {
                        eventSource.close();
                        reject(new Error(data.error || 'Échec du téléchargement'));
                    }
                };

                eventSource.onerror = () => {
                    eventSource.close();
                    if (cancelled) return;

                    retryCount++;
                    if (retryCount <= maxRetries) {
                        console.log(`SSE connection lost, retrying (${retryCount}/${maxRetries})...`);
                        progressText.textContent = `Reconnexion... (${retryCount}/${maxRetries})`;
                        setTimeout(connectSSE, 2000); // Wait 2s before retry
                    } else {
                        reject(new Error('Connexion perdue après plusieurs tentatives'));
                    }
                };
            };

            connectSSE();
        });

        if (cancelled) return;

        // Download the file
        progressFill.style.width = '100%';
        progressText.textContent = 'Téléchargement du fichier...';

        // Hide cancel button during file download
        if (cancelBtn) cancelBtn.style.display = 'none';

        const fileResponse = await fetch(`/api/download/file/${job_id}`);
        if (!fileResponse.ok) {
            throw new Error('Erreur lors du téléchargement du fichier');
        }

        const blob = await fileResponse.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'soundcloud_download.zip';
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(url);
        a.remove();

        progressText.textContent = 'Terminé !';

        // Mark tracks as downloaded in UI
        trackInfos.forEach(info => {
            const track = tracks.find(t => t.id === info.id);
            if (track) track.downloaded = true;
        });

        renderTracks();
        showToast(`${tracksToDownload.length} morceau(x) téléchargé(s)`, 'success');

    } catch (error) {
        if (!cancelled) {
            showToast(error.message, 'error');
        }
    } finally {
        setTimeout(() => {
            progressModal.classList.add('hidden');
        }, 1000);
        downloadAllBtn.disabled = false;
        downloadNewBtn.disabled = false;
        if (cancelBtn) {
            cancelBtn.onclick = null;
        }
    }
}

// =============================================
// Render Functions
// =============================================

function renderPlaylists() {
    playlistsList.innerHTML = playlists.map((playlist, index) => {
        const isSelected = selectedPlaylists.has(index);
        return `
            <div class="playlist-item ${isSelected ? 'selected' : ''}" onclick="togglePlaylist(${index})">
                <input type="checkbox" ${isSelected ? 'checked' : ''} onclick="event.stopPropagation(); togglePlaylist(${index})">
                <div class="playlist-info">
                    <div class="playlist-name">${escapeHtml(playlist.title)}</div>
                    <div class="playlist-count">${playlist.track_count || '?'} morceaux</div>
                </div>
            </div>
        `;
    }).join('');

    updateLoadTracksButton();
}

function renderTracks() {
    tracksList.innerHTML = tracks.map((track, index) => {
        const isSelected = selectedTracks.has(index);

        return `
            <div class="track-item ${track.downloaded ? 'downloaded' : ''}" onclick="toggleTrack(${index})">
                <input type="checkbox" ${isSelected ? 'checked' : ''} onclick="event.stopPropagation(); toggleTrack(${index})">
                <div class="track-info">
                    <div class="track-title">${escapeHtml(track.title)}</div>
                    <div class="track-artist">${escapeHtml(track.uploader)}</div>
                </div>
                ${track.downloaded ? '<span class="track-badge">Déjà DL</span>' : '<span class="track-badge new">Nouveau</span>'}
            </div>
        `;
    }).join('');
}

function renderStats(stats) {
    trackStats.innerHTML = `
        <div class="stat-item">
            <span class="stat-value">${stats.total_count}</span>
            <span class="stat-label">Total</span>
        </div>
        <div class="stat-item">
            <span class="stat-value">${stats.total_size}</span>
            <span class="stat-label">Taille estimée</span>
        </div>
        <div class="stat-item">
            <span class="stat-value">${stats.new_count}</span>
            <span class="stat-label">Nouveaux</span>
        </div>
        <div class="stat-item">
            <span class="stat-value">${stats.new_size}</span>
            <span class="stat-label">Taille nouveaux</span>
        </div>
    `;
}

function updateLoadTracksButton() {
    if (loadTracksBtn) {
        loadTracksBtn.style.display = selectedPlaylists.size > 0 ? 'block' : 'none';
    }
}

// =============================================
// Helper Functions
// =============================================

function togglePlaylist(index) {
    if (selectedPlaylists.has(index)) {
        selectedPlaylists.delete(index);
    } else {
        selectedPlaylists.add(index);
    }
    renderPlaylists();
}

function toggleTrack(index) {
    if (selectedTracks.has(index)) {
        selectedTracks.delete(index);
    } else {
        selectedTracks.add(index);
    }
    renderTracks();
}

function formatDuration(seconds) {
    if (!seconds) return '--:--';
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    return `${mins}:${secs.toString().padStart(2, '0')}`;
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

let toastTimeout;
function showToast(message, type = 'info') {
    toastMessage.textContent = message;
    toast.className = `toast ${type}`;
    toast.classList.add('show');

    clearTimeout(toastTimeout);
    toastTimeout = setTimeout(() => {
        toast.classList.remove('show');
    }, 3000);
}

// Expose functions to global scope for onclick handlers
window.togglePlaylist = togglePlaylist;
window.toggleTrack = toggleTrack;
