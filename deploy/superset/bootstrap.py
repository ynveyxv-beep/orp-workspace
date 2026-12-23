import os
import secrets
from superset.app import create_app
from superset.extensions import appbuilder

app=create_app()
with app.app_context():
    sm=appbuilder.sm
    editor=sm.find_user(username=app.config['ORP_EDITOR_USERNAME'])
    role=sm.find_role('Alpha')
    if editor is None:
        editor=sm.add_user(username=app.config['ORP_EDITOR_USERNAME'],first_name='ORP',last_name='Editor',
                           email='orp-editor@example.invalid',role=role,password=secrets.token_urlsafe(48))
    if editor is None:raise RuntimeError('Could not provision the dedicated ORP editor')
    editor.active=True
    editor.roles=[role]
    sm.get_session.commit()
    admins=[u for u in sm.get_all_users() if u.is_active and any(r.name=='Admin' for r in u.roles)]
    if not admins:
        created=sm.add_user(username='admin',first_name='ORP',last_name='Admin',email='admin@example.invalid',
                            role=sm.find_role('Admin'),password=os.environ['ORP_ADMIN_PASSWORD'])
        if created is None:raise RuntimeError('Could not provision the initial administrator')
    print('ORP editor is active; existing human accounts and passwords retained')
