# SoundCloud Sync SaaS

Application web pour télécharger vos playlists SoundCloud.

## Fonctionnalités

- 🔐 Authentification email/password
- 📋 Import automatique des playlists depuis votre profil SoundCloud
- 👀 Prévisualisation des morceaux avant téléchargement
- ☑️ Sélection par morceau
- 📦 Téléchargement en ZIP
- 🔄 Bouton "Mettre à jour" pour ne télécharger que les nouveaux morceaux
- 📊 Estimation de la taille avant téléchargement
- ⏱️ Rate limiting pour éviter le ban SoundCloud

## Installation locale

```bash
# Installer les dépendances
pip install -r requirements.txt

# Lancer l'application
python app.py
```

Ouvrir http://localhost:5000

## Déploiement sur Railway

1. Créer un compte sur [railway.app](https://railway.app)
2. Connecter votre repo GitHub
3. Railway détectera automatiquement le Dockerfile
4. Ajouter les variables d'environnement :
   - `SECRET_KEY` : une clé secrète aléatoire

## Variables d'environnement

| Variable | Description | Défaut |
|----------|-------------|--------|
| `SECRET_KEY` | Clé secrète Flask | `dev-secret-key...` |
| `DATABASE_URL` | URL de la base de données | `sqlite:///data/app.db` |

## Structure

```
├── app.py              # Application Flask
├── models.py           # Modèles SQLAlchemy
├── auth.py             # Authentification
├── downloader.py       # Téléchargement SoundCloud
├── rate_limiter.py     # Rate limiting
├── config.py           # Configuration
├── static/             # CSS + JS
└── templates/          # Templates HTML
```
