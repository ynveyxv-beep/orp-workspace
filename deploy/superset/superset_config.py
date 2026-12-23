"""Configuration for the loopback-only server behind the authenticated ORP proxy."""
import os
import sys
sys.path.insert(0,'/opt/orp-auth')
SECRET_KEY=os.environ['SUPERSET_SECRET_KEY']
SQLALCHEMY_DATABASE_URI='sqlite:////app/superset_home/superset.db'
ORP_EDITOR_TOKEN=os.environ['ORP_EDITOR_TOKEN']
ORP_EDITOR_USERNAME=os.environ.get('ORP_EDITOR_USERNAME','orp_editor')
ENABLE_PROXY_FIX=True
SESSION_COOKIE_SECURE=True
SESSION_COOKIE_SAMESITE='Lax'
TALISMAN_ENABLED=False
FEATURE_FLAGS={'EMBEDDED_SUPERSET':True}
from orp_editor_auth import install_editor_loader
FLASK_APP_MUTATOR=install_editor_loader
