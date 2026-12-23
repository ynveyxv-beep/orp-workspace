"""Accept only the dedicated account from the loopback calculator proxy."""
import hmac

def install_editor_loader(app):
    from superset.extensions import appbuilder

    @app.login_manager.request_loader
    def trusted_editor(request):
        expected=app.config.get('ORP_EDITOR_TOKEN','')
        supplied=request.headers.get('X-ORP-Editor-Token','')
        if not expected or not supplied.isascii() or not hmac.compare_digest(supplied,expected):
            return None
        user=appbuilder.sm.find_user(username=app.config['ORP_EDITOR_USERNAME'])
        if user and user.is_active and not any(role.name=='Admin' for role in user.roles):
            return user
        return None
