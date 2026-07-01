"""
ASGI config for fleet project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.1/howto/deployment/asgi/
"""

import os

from channels.routing import ProtocolTypeRouter, URLRouter
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fleet.settings')

# Call this FIRST to initialize Django
django_asgi_application = get_asgi_application()

# Import your app-specific modules AFTER Django is initialized
from notifications.middleware import QueryStringJWTAuthMiddleware
from notifications.routing import websocket_urlpatterns

application = ProtocolTypeRouter(
    {
        'http': django_asgi_application,
        'websocket': QueryStringJWTAuthMiddleware(URLRouter(websocket_urlpatterns)),
    }
)
